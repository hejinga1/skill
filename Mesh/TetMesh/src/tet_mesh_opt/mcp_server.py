"""Exact shared schemas over standard MCP stdio; import has no side effects."""
from __future__ import annotations

import argparse
import asyncio
import json

from .api import API
from .contracts import TOOLS


def create_server(home=None, config_path=None):
    from mcp.server import Server
    from mcp.types import CallToolResult, TextContent, Tool
    server = Server("tet-mesh-opt")

    @server.list_tools()
    async def list_tools():
        return [Tool(**{key: value for key, value in tool.items() if key != "operation"})
                for tool in TOOLS]

    @server.call_tool()
    async def call_tool(name, arguments):
        result = await asyncio.to_thread(API(home, config_path).call, name, arguments)
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False))],
            structuredContent=result, isError=not result.get("success", False),
        )
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home")
    parser.add_argument("--config")
    parser.add_argument("--transport", choices=["stdio"], default="stdio")
    args = parser.parse_args()
    try:
        from mcp.server.stdio import stdio_server
    except ImportError as exc:
        raise SystemExit('Install tet-mesh-opt[mcp] in the server Python environment') from exc
    server = create_server(args.home, args.config)

    async def serve():
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())
    asyncio.run(serve())


if __name__ == "__main__":
    main()
