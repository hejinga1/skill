from __future__ import annotations

import argparse
import inspect
import os
from functools import wraps

from mcp.server.fastmcp import FastMCP

from ..caller import Caller, CallerError
from ..config import Config
from ..services import Services
from ..hypermesh_executor import HyperMeshError


def result_handler(function):
    # FastMCP versions differ in whether they follow ``__wrapped__`` when
    # inspecting decorated bound methods. Publish the bound signature explicitly
    # so the tool schema can never leak the instance ``self`` parameter.
    signature = inspect.signature(function)
    if "self" in signature.parameters:
        raise ValueError(f"MCP tool signature must not expose self: {function.__name__}")

    @wraps(function)
    def call(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except HyperMeshError as error:
            return {"success": False, "error": {"stage": error.operation, "message": str(error), "details": error.detail}}
        except CallerError as error:
            return {"success": False, "error": {"stage": "caller", "message": str(error)}}
        except (ValueError, OSError, KeyError, TypeError) as error:
            return {"success": False, "error": {"stage": function.__name__, "message": str(error)}}

    call.__signature__ = signature  # type: ignore[attr-defined]
    return call


def build_server(service: str, config: Config | None = None, caller: Caller | None = None) -> FastMCP:
    # Fail closed: an MCP server never invents a caller identity. The platform
    # backend (or the local single-user client) supplies it at process start.
    if caller is None:
        raise ValueError("build_server requires a verified Caller")
    api = Services(config or Config.load(), caller=caller)
    mcp = FastMCP("Geom-Clean " + service)
    registrations = {
        "cad_io": ("import_step", "load_model", "organize_components", "save_model"),
        "geom_check": ("scan_free_edges", "classify_free_edges", "locate_gaps", "scan_geometry"),
        "geom_repair": ("apply_repair_plan", "create_solids"),
    }
    descriptions = {
        "import_step": "Import a frozen STEP file and save HM at the explicit output path.",
        "load_model": "Read saved HM in a new native process; optionally validate Assembly isolation/member scopes for final acceptance.",
        "organize_components": "Classify name candidates using native Assembly hierarchy/membership and isolated geometry/elements; merge within identical Assembly scopes by default (merge_requires_assembly: false merges by name only) and verify preserved relationships.",
        "save_model": "Load the saved input HM and atomically save it at the explicit output path.",
        "scan_free_edges": "Extract geometric free-edge IDs using by-topology selection and verified native line types.",
        "classify_free_edges": "Classify free edges as gap, isolated-face, normal-sheet or unresolved boundaries using surface ownership and connectivity.",
        "locate_gaps": "Return complete cyclic free boundary groups tied to the current model hash.",
        "scan_geometry": "Check surface area, line topology, native closed solid bounds/volume and classify repair actions.",
        "apply_repair_plan": "Delete confirmed unowned surplus surfaces OR patch checked boundary groups; rescan after deletion before patching.",
        "create_solids": "Create solids only from selected native-validated closed unowned surface groups.",
    }
    for name in registrations[service]:
        mcp.tool(name=name, description=descriptions[name])(result_handler(getattr(api, name)))
    return mcp


def caller_from_arguments(args) -> Caller:
    caller_id = args.caller_id or os.environ.get("GEOM_CLEAN_CALLER_ID", "")
    workspace = args.workspace_root or os.environ.get("GEOM_CLEAN_WORKSPACE", "")
    if not caller_id or not workspace:
        raise SystemExit("geom-clean MCP requires --caller-id and --workspace-root (or GEOM_CLEAN_CALLER_ID/GEOM_CLEAN_WORKSPACE); refusing to run without a verified identity")
    return Caller.create(caller_id, workspace)


def main(service: str) -> None:
    parser = argparse.ArgumentParser(description="Standalone Geom-Clean " + service + " MCP")
    parser.add_argument("--config")
    parser.add_argument("--caller-id", help="Verified caller identity injected by the platform (never from tool arguments)")
    parser.add_argument("--workspace-root", help="Absolute directory this caller may read and write")
    args = parser.parse_args()
    caller = caller_from_arguments(args)
    build_server(service, Config.load(args.config), caller).run(transport="stdio")
