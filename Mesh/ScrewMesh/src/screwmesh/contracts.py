"""One public tool registry shared by API, CLI and MCP."""
from __future__ import annotations

import copy
import re

from . import SCHEMA_VERSION, __version__
from .core import MeshError


def field(kind, description, default=..., **extra):
    value = {"type": kind, "description": description, **extra}
    if default is not ...:
        value["default"] = default
    return value


def spec(name, description, properties, required=()):
    return {"name": "screwmesh_" + name, "description": description,
            "inputSchema": {"type": "object", "properties": properties,
                            "required": list(required), "additionalProperties": False}}


PATH = field("string", "Existing nonempty HM path on the execution machine.")
SCREWS = field("array", "Exact component names holding screw geometry, in processing order.",
               items=field("string", "Exact component name."), minItems=1, maxItems=50)
STRUCT = field("array", "Optional exact structure components used for hole-angle alignment or structure_tet.",
               items=field("string", "Exact component name."), maxItems=50, default=[])
SOFTWARE = field(["string", "null"], "hmbatch.exe; overrides environment/config for this job.", None)
JOB = {"job_id": field("string", "Opaque job ID returned by submission.")}
TOOLS = [
    spec("runtime_info", "Read configuration and file availability; never launches HyperMesh.", {}),
    spec("inspect", "Queue read-only native inspection of a frozen HM; not mesh acceptance.",
         {"input_path": PATH, "component_names": field("array", "Optional exact components to inspect.",
          items=field("string", "Exact component name."), maxItems=50, default=[]),
          "hypermesh_path": SOFTWARE}, ("input_path",)),
    spec("plan", "Read-only input/parameter/output validation; show the plan and obtain explicit user confirmation. Does not inspect geometry.",
         {"input_path": PATH, "output_path": field("string", "New HM output; parent must exist."),
          "screw_component_names": {**SCREWS, "minItems": 0, "default": []},
          "structure_component_names": copy.deepcopy(STRUCT),
          "stage": field("string", "screws or structure_tet", "screws", enum=["screws", "structure_tet"]),
          "parameters": field(["object", "null"], "Screw or structure Tet meshing parameters, in model units.", None)},
         ("input_path", "output_path")),
    spec("run", "Submit the same explicitly confirmed plan. queued is not acceptance; read job_result.",
         {"plan": field("object", "Exact plan returned by screwmesh_plan."),
          "confirmed": field("boolean", "User explicitly confirmed this plan.", False),
          "hypermesh_path": SOFTWARE}, ("plan",)),
    spec("job_status", "Read persistent state and native progress.", copy.deepcopy(JOB), ("job_id",)),
    spec("job_result", "Read terminal result, separate meshing/independent-reload validation and output hashes.", copy.deepcopy(JOB), ("job_id",)),
    spec("job_log", "Read bounded job log tails.", {**JOB, "lines": field("integer", "Trailing lines per log.", 100, minimum=1, maximum=2000)}, ("job_id",)),
    spec("cancel_job", "Cancel only an owned job; cleanup must succeed before another native execution.", copy.deepcopy(JOB), ("job_id",)),
    spec("retry_job", "Explicitly confirm a full rerun of the same failed job; no cross-session stage resume.",
         {**JOB, "confirmed": field("boolean", "User confirmed retry of this same plan.", False)}, ("job_id",)),
    spec("list_jobs", "List jobs shared by consumers of this runtime.", {"limit": field("integer", "Maximum jobs.", 20, minimum=1, maximum=200)}, ()),
]
TOOL_MAP = {tool["name"]: tool for tool in TOOLS}


def _check_string(key, value):
    if not isinstance(value, str):
        raise MeshError(f"{key} has an invalid type")
    if not value.strip() or "\x00" in value:
        raise MeshError(f"{key} must be nonempty and contain no NUL")


def validate(name, arguments):
    if name not in TOOL_MAP or not isinstance(arguments, dict):
        raise MeshError("Unknown tool or arguments must be an object")
    schema = TOOL_MAP[name]["inputSchema"]
    if set(arguments) - set(schema["properties"]) or set(schema["required"]) - set(arguments):
        raise MeshError("Unknown or missing arguments")
    result = {}
    for key, definition in schema["properties"].items():
        if key not in arguments and "default" not in definition:
            continue
        value = arguments.get(key, definition.get("default"))
        kinds = definition["type"] if isinstance(definition["type"], list) else [definition["type"]]
        kind = "null" if value is None else {str: "string", bool: "boolean", int: "integer",
                                             dict: "object", list: "array"}.get(type(value))
        if kind not in kinds:
            raise MeshError(f"{key} has an invalid type")
        if kind == "string":
            _check_string(key, value)
        if kind == "integer" and not definition.get("minimum", value) <= value <= definition.get("maximum", value):
            raise MeshError(f"{key} is outside its bounds")
        if kind == "array":
            if len(value) > definition.get("maxItems", len(value)):
                raise MeshError(f"{key} has too many entries")
            for item in value:
                _check_string(key, item)
        result[key] = copy.deepcopy(value)
    if result.get("screw_component_names"):
        from .core import validate_names
        result["screw_component_names"] = validate_names(result["screw_component_names"], "screw_component_names", 1)
    if result.get("structure_component_names"):
        from .core import validate_names
        result["structure_component_names"] = validate_names(result["structure_component_names"], "structure_component_names", 0)
    if "screw_component_names" in result:
        from .core import validate_names
        result["screw_component_names"] = validate_names(result["screw_component_names"], "screw_component_names", 0)
        if result.get("stage", "screws") == "screws" and not result["screw_component_names"]:
            raise MeshError("screws stage requires screw_component_names")
        if result.get("stage") == "structure_tet" and not result.get("structure_component_names"):
            raise MeshError("structure_tet requires structure_component_names")
    if result.get("component_names"):
        from .core import validate_names
        result["component_names"] = validate_names(result["component_names"], "component_names", 1)
    if "job_id" in result and not re.fullmatch(r"[a-f0-9]{24}", result["job_id"]):
        raise MeshError("Invalid job_id")
    return result


def envelope(**values):
    return {"schema_version": SCHEMA_VERSION, "tool_version": __version__, **values}
