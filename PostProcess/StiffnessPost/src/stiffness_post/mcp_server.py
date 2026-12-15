"""Standard stdio MCP; import does not launch Abaqus or Office."""
import argparse
import asyncio
import json

from .api import API, envelope
from .contracts import TOOLS


def create_server(config=None):
    from mcp.server import Server
    from mcp.types import Tool, CallToolResult, TextContent
    server=Server('stiffness-post')
    @server.list_tools()
    async def list_tools():
        return [Tool(**tool) for tool in TOOLS]
    @server.call_tool()
    async def call_tool(name, arguments):
        try:
            result=await asyncio.to_thread(API(config).call,name,arguments)
        except (ValueError,OSError):
            result=envelope(name,False,'failed',error={'message':'Private runtime configuration is invalid'})
        return CallToolResult(content=[TextContent(type='text',text=json.dumps(result,ensure_ascii=False))],
            structuredContent=result,isError=not result['success'])
    return server


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--config');args=parser.parse_args()
    from mcp.server.stdio import stdio_server
    server=create_server(args.config)
    async def serve():
        async with stdio_server() as (read,write):
            await server.run(read,write,server.create_initialization_options())
    asyncio.run(serve())


if __name__=='__main__':
    main()
