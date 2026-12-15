"""CLI/MCP are read-only in these tests; no HPC connectivity or monitor process is started."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


def cli(*args):
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).parents[1] / "src")
    return subprocess.run([sys.executable, "-m", "hpcbridge.cli", *args], capture_output=True,
                          text=True, env=environment, timeout=20)


def test_mcp_session_is_stable_for_same_config(tmp_path):
    from hpcbridge.mcp_server import _session_id
    config = tmp_path / "config.toml"
    assert _session_id(config) == _session_id(config)
    assert _session_id(config) != _session_id(tmp_path / "other.toml")


def test_cli_discovery_and_registration_reminder(tmp_path):
    result = cli("--config", str(tmp_path / "missing.toml"), "runtime-info")
    assert result.returncode == 0
    data = json.loads(result.stdout)
    assert data["schema_version"] == "1.0" and data["status"] == "needs_registration"
    listed = cli("--config", str(tmp_path / "missing.toml"), "tools")
    assert len(json.loads(listed.stdout)["data"]["tools"]) >= 15
    invalid = cli("unexpected-command")
    assert invalid.returncode == 2 and json.loads(invalid.stdout)["error"]["code"] == "CLI_ARGUMENTS"


def test_stdio_mcp_has_standard_envelopes_and_no_identity_override(tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from hpcbridge.contracts import TOOLS
    async def verify():
        params = StdioServerParameters(command=sys.executable,
            args=["-m", "hpcbridge.mcp_server", "--config", str(tmp_path / "missing.toml")],
            env={"PYTHONPATH": str(Path(__file__).parents[1] / "src"), "PYTHONDONTWRITEBYTECODE": "1"})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert {tool.name for tool in tools.tools} == {tool["name"] for tool in TOOLS}
                response = await session.call_tool("hpc_runtime_info", {})
                data = response.structuredContent or json.loads(response.content[0].text)
                assert data["schema_version"] == "1.0" and data["status"] == "needs_registration"
                refused = await session.call_tool("hpc_prepare_job", {"linux_user": "foreign"})
                assert refused.isError
    asyncio.run(verify())
