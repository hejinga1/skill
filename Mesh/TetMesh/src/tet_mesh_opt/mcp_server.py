from __future__ import annotations

import argparse
import inspect
from typing import Annotated

from .api import API
from .contracts import TOOLS


def create_server(home=None, config_path=None):
    from mcp.server.fastmcp import FastMCP
    from pydantic import Field, StrictBool, StrictFloat, StrictInt
    server = FastMCP("tet-mesh-opt", instructions="Configure SimLab on first use or device migration. Native tools queue durable jobs; report completion only from job_result stage states and independent reload validation.")
    def annotation(definition):
        kinds = definition["type"]
        nullable = isinstance(kinds, list) and "null" in kinds
        kind = next(k for k in kinds if k != "null") if isinstance(kinds, list) else kinds
        value = {"string": str, "integer": StrictInt, "number": StrictFloat, "boolean": StrictBool, "array": list[StrictInt]}[kind]
        if nullable:
            value = value | None
        extras = {key: val for key, val in definition.items() if key not in {"type", "description", "default"}}
        return Annotated[value, Field(description=definition["description"], json_schema_extra=extras)]
    for tool in TOOLS:
        def build(spec):
            def invoke(**kwargs) -> dict:
                # Reload config between requests, while each submitted job freezes its own config.
                return API(home, config_path).call(spec["name"], kwargs)
            properties = spec["inputSchema"]["properties"]
            required = spec["inputSchema"]["required"]
            params = []
            for name in [*required, *(key for key in properties if key not in required)]:
                definition = properties[name]
                params.append(inspect.Parameter(name, inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    default=inspect.Parameter.empty if name in required else definition.get("default"),
                    annotation=annotation(definition)))
            invoke.__name__ = spec["name"]
            invoke.__signature__ = inspect.Signature(params, return_annotation=dict)
            invoke.__annotations__ = {p.name: p.annotation for p in params} | {"return": dict}
            return invoke
        server.add_tool(build(tool), name=tool["name"], description=tool["description"])
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home")
    parser.add_argument("--config")
    parser.add_argument("--transport", choices=["stdio"], default="stdio")
    args = parser.parse_args()
    create_server(args.home, args.config).run(transport="stdio")


if __name__ == "__main__":
    main()
