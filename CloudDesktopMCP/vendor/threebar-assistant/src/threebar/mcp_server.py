"""Portable MCP adapter for the staged 3Bar assistant."""
from __future__ import annotations

from .catalog import check_bundle, describe, plan
from .api import runtime_info, prepare_case, inspect_case, classify_step, execute_case


def describe_flow() -> dict:
    return describe()


def check_dependencies() -> dict:
    return check_bundle()


def plan_handoff(input_path: str, metal_component: str, plastic_component: str) -> dict:
    return plan(input_path, metal_component, plastic_component)


def main() -> None:
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise SystemExit("Install the optional mcp dependency before starting threebar-mcp") from exc
    server = FastMCP("threebar-planner")
    server.tool()(describe_flow)
    server.tool()(runtime_info)
    server.tool()(check_dependencies)
    server.tool()(plan_handoff)
    server.tool()(prepare_case)
    server.tool()(inspect_case)
    server.tool()(classify_step)
    server.tool()(execute_case)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
