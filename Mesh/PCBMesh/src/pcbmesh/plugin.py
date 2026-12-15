"""Optional in-process adapter; the hosting Agent supplies register_tool."""
import json

from .api import API
from .contracts import TOOLS


def register(ctx, home=None, config_path=None):
    names = []
    for tool in TOOLS:
        def handler(arguments, _name=tool["name"], **kwargs):
            return json.dumps(API(home, config_path).call(_name, arguments), ensure_ascii=False)
        ctx.register_tool(name=tool["name"], toolset="pcbmesh", handler=handler,
                          schema={"name": tool["name"], "description": tool["description"], "parameters": tool["inputSchema"]})
        names.append(tool["name"])
    return names
