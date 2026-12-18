from __future__ import annotations

import asyncio
import json


def create_server():
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError("MCP support requires: pip install 'cae-agent-toolkit[mcp]'") from exc

    from .core import capabilities, run_project
    server = FastMCP("cae-toolkit")

    @server.tool()
    def cae_capabilities() -> str:
        """List registered CAE projects, versions and command availability."""
        return json.dumps(capabilities(), ensure_ascii=False, indent=2)

    @server.tool()
    def cae_project_info(project_id: str) -> str:
        """Return registration and runtime availability for one project."""
        projects = capabilities()["projects"]
        for project in projects:
            if project["id"] == project_id:
                return json.dumps(project, ensure_ascii=False, indent=2)
        raise ValueError(f"Unknown project: {project_id}")

    @server.tool()
    async def cae_invoke(project_id: str, arguments: list[str] | None = None) -> str:
        """Invoke an installed project CLI with an explicit argument list; no shell is used."""
        result = await asyncio.to_thread(run_project, project_id, arguments or [])
        return json.dumps({"command": result.command, "returncode": result.returncode,
                           "stdout": result.stdout, "stderr": result.stderr}, ensure_ascii=False)

    return server


def main() -> int:
    try:
        create_server().run(transport="stdio")
        return 0
    except RuntimeError as exc:
        import sys
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
