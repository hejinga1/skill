from __future__ import annotations

import json
import asyncio
import os
import sys
import tempfile
from contextlib import AsyncExitStack
from datetime import timedelta
from importlib.resources import files as package_files
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .config import Config
from .hypermesh_executor import HyperMeshExecutor


EXPECTED_TOOLS = {
    "cad_io": {"import_step", "load_model", "organize_components", "save_model"},
    "geom_check": {"scan_free_edges", "classify_free_edges", "locate_gaps", "scan_geometry"},
    "geom_repair": {"apply_repair_plan", "create_solids"},
}
REQUIRED_ARGUMENTS = {
    "import_step": {"input_path", "output_path"}, "load_model": {"model_path"},
    "organize_components": {"model_path", "output_path"}, "save_model": {"model_path", "output_path"},
    "scan_free_edges": {"model_path"}, "classify_free_edges": {"model_path"},
    "locate_gaps": {"model_path"}, "scan_geometry": {"model_path"},
    "apply_repair_plan": {"model_path", "output_path", "plan"},
    "create_solids": {"model_path", "output_path", "surface_groups", "model_sha256"},
}
# Local single-user default. A platform backend always passes an explicit
# identity; this fallback exists only for the user's own CLI on their machine.
LOCAL_CALLER_ID = "local-client"


def server_arguments(config_path: str | None, caller_id: str, workspace_root: str) -> list[str]:
    """Exact argv for one spawned MCP server, including the injected identity."""
    arguments = ["-m", "{module}", "--config", config_path or "",
                 "--caller-id", caller_id, "--workspace-root", workspace_root]
    return arguments


def validate_tool_contract(service: str, tools: list) -> None:
    if {tool.name for tool in tools} != EXPECTED_TOOLS[service]:
        raise ToolError(service, {"message": "MCP tool name contract mismatch"})
    for tool in tools:
        schema = tool.inputSchema
        required = REQUIRED_ARGUMENTS[tool.name]
        if schema.get("type") != "object" or set(schema.get("required", [])) != required or not required <= schema.get("properties", {}).keys():
            raise ToolError(tool.name, {"message": "MCP input Schema contract mismatch"})


def tool_timeout(config: Config, service: str, tool: str) -> timedelta:
    # Classification, edit/save and post-classification use three native
    # sessions inside organize_components; a one-session RPC deadline is short.
    count = 3 if (service, tool) == ("cad_io", "organize_components") else 1
    return timedelta(seconds=count * (config.timeout_seconds + config.lock_timeout_seconds + 5)
                       + 30 * (config.native_retries + 1))


class ToolError(RuntimeError):
    def __init__(self, tool: str, data):
        super().__init__(f"{tool}: {data.get('message', data) if isinstance(data, dict) else data}")
        self.tool = tool
        self.data = data


class McpServices:
    def __init__(self, config: Config, config_path: str | None = None, cancel_file: str | None = None,
                 caller_id: str | None = None, workspace_root: str | Path | None = None):
        self.config = config
        self.config_path = config_path
        self.cancel_file = cancel_file
        # The platform injects both values; the local CLI falls back to a
        # per-caller workspace under the project runtime directory.
        self.caller_id = caller_id or os.environ.get("GEOM_CLEAN_CALLER_ID") or LOCAL_CALLER_ID
        root = Path(workspace_root).expanduser() if workspace_root else Path(os.environ.get(
            "GEOM_CLEAN_WORKSPACE", config.scratch_root() / "workspaces" / self.caller_id))
        self.workspace_root = root.resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.sessions = {}
        self.stack = AsyncExitStack()
        self._old_environment = {}
        self._old_tempdir = tempfile.tempdir
        self._runtime = None
        self._transport_failed = False

    def request_cancel(self):
        if self.cancel_file:
            with open(self.cancel_file, "w", encoding="ascii") as stream:
                stream.write("cancel")

    async def wait_native_idle(self):
        config = self.config.model_copy(update={"lock_timeout_seconds": 15})
        def wait():
            with HyperMeshExecutor(config).native_lock(config.scratch_root()):
                pass
        await asyncio.to_thread(wait)

    async def __aenter__(self):
        root = self.config.scratch_root()
        for key in ("TEMP", "TMP", "TMPDIR"):
            self._old_environment[key] = os.environ.get(key)
            os.environ[key] = str(root)
        tempfile.tempdir = None
        env = os.environ.copy()
        env["GEOM_CLEAN_ROOT"] = str(self.config.project_root)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent) + os.pathsep + env.get("PYTHONPATH", "")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["GEOM_CLEAN_CALLER_ID"] = self.caller_id
        env["GEOM_CLEAN_WORKSPACE"] = str(self.workspace_root)
        if self.cancel_file:
            env["GEOM_CLEAN_CANCEL_FILE"] = self.cancel_file
        try:
            manifest = json.loads(package_files('geom_clean').joinpath('resources/mcp_servers.json').read_text(encoding='utf-8'))
            self._runtime = tempfile.TemporaryDirectory(prefix="services_", dir=root)
            effective = os.path.join(self._runtime.name, "config.json")
            with open(effective, "w", encoding="utf-8") as stream:
                json.dump(self.config.model_dump(mode="json"), stream)
            for name, expected in EXPECTED_TOOLS.items():
                args = ["-m", manifest[name]["module"], "--config", effective,
                        "--caller-id", self.caller_id, "--workspace-root", str(self.workspace_root)]
                streams = await self.stack.enter_async_context(stdio_client(StdioServerParameters(
                    command=sys.executable, args=args, cwd=str(self.config.project_root), env=env)))
                session = await self.stack.enter_async_context(ClientSession(*streams,
                    read_timeout_seconds=timedelta(seconds=self.config.timeout_seconds + self.config.lock_timeout_seconds + 30)))
                await session.initialize()
                validate_tool_contract(name, (await session.list_tools()).tools)
                self.sessions[name] = session
            return self
        except BaseException:
            await self.__aexit__(None, None, None)
            raise

    async def __aexit__(self, *args):
        try:
            try:
                try:
                    self.request_cancel()
                    if self._transport_failed and self.cancel_file:
                        await self.wait_native_idle()
                except Exception as error:
                    raise ToolError("shutdown", {"message": str(error), "cleanup_failed": True}) from error
            finally:
                await self.stack.aclose()
        finally:
            try:
                if self._runtime:
                    self._runtime.cleanup()
                    self._runtime = None
            finally:
                for key, value in self._old_environment.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
                tempfile.tempdir = self._old_tempdir

    async def call(self, service: str, tool: str, arguments: dict) -> dict:
        try:
            result = await self.sessions[service].call_tool(tool, arguments,
                read_timeout_seconds=tool_timeout(self.config, service, tool))
        except BaseException:
            self._transport_failed = True
            self.request_cancel()
            raise
        if result.isError:
            text = "\n".join(block.text for block in result.content if hasattr(block, "text"))
            raise ToolError(f"{service}.{tool}", {"message": text})
        data = result.structuredContent
        if data is None:
            text = "\n".join(block.text for block in result.content if hasattr(block, "text"))
            try:
                data = json.loads(text)
            except ValueError as error:
                raise ToolError(tool, {"message": "MCP returned a non-JSON result"}) from error
        if not isinstance(data, dict) or data.get("success") is not True:
            raise ToolError(f"{service}.{tool}", data.get("error", data) if isinstance(data, dict) else data)
        return data
