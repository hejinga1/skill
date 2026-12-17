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
    return {"name": "glassmesh_" + name, "description": description,
            "inputSchema": {"type": "object", "properties": properties,
                            "required": list(required), "additionalProperties": False}}


PATH = field("string", "Existing nonempty HM path on the execution machine.")
COMPONENT = field("string", "Name of the single glass component to select; normalized by the original script at run time.")
SOFTWARE = field(["string", "null"], "hmbatch.exe; overrides environment/config for this job.", None)
JOB = {"job_id": field("string", "Opaque job ID returned by submission.")}
TOOLS = [
    spec("runtime_info", "Read configuration and file availability; never launches HyperMesh.", {}),
    spec("inspect", "Queue read-only native inspection of a frozen HM; not mesh acceptance.",
         {"input_path": PATH, "component_name": field(["string", "null"], "Optional exact component to inspect.", None),
          "hypermesh_path": SOFTWARE}, ("input_path",)),
    spec("plan", "Read-only input/parameter/output validation; show plan and obtain explicit user confirmation. Does not inspect geometry.",
         {"input_path": PATH, "component_name": COMPONENT,
          "output_path": field("string", "New HM output; parent must exist."),
          "parameters": field(["object", "null"], "GlassMesh meshing parameters, in model units.", None)},
         ("input_path", "component_name", "output_path")),
    spec("run", "Submit the same explicitly confirmed plan. queued is not acceptance; read job_result.",
         {"plan": field("object", "Exact plan returned by glassmesh_plan."),
          "confirmed": field("boolean", "User explicitly confirmed this plan.", False),
          "hypermesh_path": SOFTWARE}, ("plan",)),
    spec("job_status", "Read persistent state and native progress.", copy.deepcopy(JOB), ("job_id",)),
    spec("job_result", "Read terminal result, separate meshing/independent-reload validation and output hashes.", copy.deepcopy(JOB), ("job_id",)),
    spec("job_log", "Read bounded job log tails.", {**JOB, "lines": field("integer", "Trailing lines per log.", 100, minimum=1, maximum=2000)}, ("job_id",)),
    spec("cancel_job", "Cancel only an owned job; cleanup must succeed before another native execution.", copy.deepcopy(JOB), ("job_id",)),
    spec("retry_job", "Explicitly confirm a full rerun of the same failed job; no cross-session stage resume.",
         {**JOB, "confirmed": field("boolean", "User confirmed retry of this same plan.", False)}, ("job_id",)),
    spec("list_jobs", "List jobs shared by consumers of this runtime.", {"limit": field("integer", "Maximum jobs.", 20, minimum=1, maximum=200)}),
]
TOOL_MAP = {tool["name"]: tool for tool in TOOLS}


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
        kind = "null" if value is None else {str: "string", bool: "boolean", int: "integer", dict: "object"}.get(type(value))
        if kind not in kinds:
            raise MeshError(f"{key} has an invalid type")
        if kind == "string" and (not value.strip() or "\x00" in value):
            raise MeshError(f"{key} must be nonempty and contain no NUL")
        if kind == "integer" and not definition.get("minimum", value) <= value <= definition.get("maximum", value):
            raise MeshError(f"{key} is outside its bounds")
        result[key] = copy.deepcopy(value)
    if "job_id" in result and not re.fullmatch(r"[a-f0-9]{24}", result["job_id"]):
        raise MeshError("Invalid job_id")
    return result


def envelope(**values):
    return {"schema_version": SCHEMA_VERSION, "tool_version": __version__, **values}
