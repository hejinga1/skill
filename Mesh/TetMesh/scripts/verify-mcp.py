import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tet_mesh_opt.contracts import TOOLS


async def main():
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(command=sys.executable,
        args=["-m", "tet_mesh_opt.mcp_server", "--home", str(root)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert {tool.name for tool in tools.tools} == {tool["name"] for tool in TOOLS}
            result = await session.call_tool("tet_mesh_runtime_info", {})
            assert not result.isError
            payload = result.structuredContent or json.loads(result.content[0].text)
            assert payload["schema_version"] == "1.0"
            assert "simlab_path" in payload["software"]
            for tool in tools.tools:
                assert tool.inputSchema["type"] == "object"
            print(json.dumps({"mcp_tools": len(tools.tools), "initialized": True,
                "runtime_info": payload["status"], "schema_version": payload["schema_version"]}))


asyncio.run(main())
