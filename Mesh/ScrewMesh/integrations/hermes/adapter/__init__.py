"""Optional adapter. Install the package in Hermes; never add a hardcoded sys.path."""
import json


def register(ctx):
    from screwmesh.api import API
    from screwmesh.contracts import TOOLS
    for tool in TOOLS:
        def handler(args, _name=tool["name"], **kwargs):
            return json.dumps(API().call(_name, args), ensure_ascii=False)
        ctx.register_tool(name=tool["name"], toolset="screwmesh", handler=handler,
                          schema={"name": tool["name"], "description": tool["description"],
                                  "parameters": tool["inputSchema"]})
