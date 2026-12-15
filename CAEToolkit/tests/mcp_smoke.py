"""Optional real stdio MCP discovery smoke test."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run() -> None:
    root = Path(os.environ.get("CAE_MCP_TOOLKIT_ROOT", Path(__file__).resolve().parents[1]))
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root / "src" if (root / "src/cae_toolkit").is_dir() else root)
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "cae_toolkit.mcp_server"], env=env, errlog=sys.stderr)
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {tool.name for tool in tools.tools}
            assert names == {"cae_capabilities", "cae_project_info", "cae_invoke"}, names
            result = await session.call_tool("cae_project_info", {"project_id": "threebar"})
            assert not result.isError
            assert '"id": "threebar"' in result.content[0].text
            print("MCP discovery and cae_project_info: OK")


if __name__ == "__main__":
    asyncio.run(run())
