"""Standard stdio MCP. Shared HTTP/channel authentication is intentionally not invented here."""
import argparse
import asyncio
import hashlib
import json

from .api import API
from .config import Config, Context
from .contracts import TOOLS, envelope


def _session_id(config_path=None):
    local = Context.local()
    config = Config(config_path)
    return "stdio:" + hashlib.sha256((local.principal_id + "|" + str(config.path)).encode()).hexdigest()[:24]


def create_server(config_path=None):
    from mcp.server import Server
    from mcp.types import Tool, CallToolResult, TextContent
    local = Context.local()
    context = Context(local.principal_id, _session_id(config_path))
    server = Server("hpcbridge")

    @server.list_tools()
    async def list_tools():
        return [Tool(**tool) for tool in TOOLS]

    @server.call_tool()
    async def call_tool(name, arguments):
        try:
            api = API(config_path, context=context)
            result = await asyncio.to_thread(api.call, name, arguments)
        except (ValueError, OSError) as exc:
            result = envelope(name, False, "configuration_error", error={"code": "CONFIGURATION_ERROR", "message": "Private configuration is missing or invalid"})
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False))],
                              structuredContent=result, isError=not result["success"])
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config")
    parser.add_argument("--transport", choices=["stdio"], default="stdio")
    args = parser.parse_args()
    from mcp.server.stdio import stdio_server
    server = create_server(args.config)
    async def serve():
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())
    asyncio.run(serve())


if __name__ == "__main__":
    main()
