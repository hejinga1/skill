"""The same JSON schemas drive API, CLI, MCP and plugin registration."""
import copy
import math
import re

from . import SCHEMA_VERSION, TOOL_PREFIX, __version__
from .core import MeshError, STAGES


def field(kind, default=..., **rules):
    result = {"type": kind, **rules}
    if default is not ...:
        result["default"] = default
    return result


NAME = field("string", minLength=1, maxLength=160)
NAMES = field("array", [], items=NAME, maxItems=50, uniqueItems=True)
PATH = field("string", minLength=1)
SOFTWARE = field(["string", "null"], None)
PARAMS = field("object", {}, additionalProperties=True)
CHIP = field("object", properties={"component_name": NAME, "direction": field("string", enum=["TOP", "BOTTOM"]),
    "package": field("string", "auto", minLength=1), "solder_height": field("number", exclusiveMinimum=0, maximum=1000),
    "solder_layers": field("integer", minimum=1, maximum=100)},
    required=["component_name", "direction", "solder_height", "solder_layers"], additionalProperties=False)


def tool(operation, description, properties=None, required=()):
    return {"name": TOOL_PREFIX + "_" + operation, "description": description,
            "inputSchema": {"type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}


JOB = {"job_id": field("string", pattern="^[a-f0-9]{24}$")}
TOOLS = [
    tool("runtime_info", "Read software configuration and bundled algorithm availability; never launch CAE."),
    tool("inspect", "Inspect a frozen HM copy: components, board bounds, chip/pad eligibility.",
         {"input_path": PATH, "component_names": NAMES, "hypermesh_path": SOFTWARE}, ["input_path"]),
    tool("check", "Check existing shell/Hex8/Wedge6 mesh in a frozen HM copy; no output publication.",
         {"input_path": PATH, "component_names": NAMES, "parameters": PARAMS, "hypermesh_path": SOFTWARE}, ["input_path"]),
    tool("plan", "Create a read-only fingerprinted PCB plan. Geometry is checked by inspect/run, not by plan.",
         {"input_path": PATH, "output_path": PATH, "pcb_component_name": NAME,
          "chips": field("array", [], items=CHIP, maxItems=500), "stage": field("string", "all", enum=list(STAGES)),
           "line_ids": field("array", [], items=field("integer", minimum=1, maximum=2000000000), maxItems=1000, uniqueItems=True),
           "reuse_chip_mesh": field("boolean", False, description="Reuse existing chip/solder mesh after quality and placement validation."),
           "replace_pcb_mesh": field("boolean", False, description="Replace selected PCB body/film mesh and update its named sets, preserving their IDs."),
           "pad_component_names": field("array", [], items=NAME, maxItems=50, uniqueItems=True, description="Additional exact collectors containing pad curves; the PCB collector is always included."),
           "allow_face_pending": field("boolean", False, description="Record partial/face_pending without publishing a diagnostic HM; return the previous trusted HM or input."),
          "parameters": PARAMS}, ["input_path", "output_path", "pcb_component_name"]),
    tool("run", "Queue the same confirmed plan; completion requires nested job_result validation to pass.",
         {"plan": field("object", additionalProperties=True), "confirmed": field("boolean", False), "hypermesh_path": SOFTWARE}, ["plan"]),
    tool("job_status", "Read durable job state and native progress.", JOB, ["job_id"]),
    tool("job_result", "Read the terminal result and clean intermediate files; retry uses the original input and code.", JOB, ["job_id"]),
    tool("job_log", "Read bounded log tails.", {**JOB, "lines": field("integer", 100, minimum=1, maximum=2000)}, ["job_id"]),
    tool("cancel_job", "Cancel the owned job; preserve process cleanup diagnostics.", JOB, ["job_id"]),
    tool("retry_job", "Confirm a full rerun using unchanged input/code and frozen software configuration.",
         {**JOB, "confirmed": field("boolean", False)}, ["job_id"]),
    tool("list_jobs", "List persistent jobs shared by API, CLI, MCP and plugins.", {"limit": field("integer", 20, minimum=1, maximum=200)}),
]
TOOL_MAP = {t["name"]: t for t in TOOLS}


def validate_value(value, schema, path="arguments"):
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    kind = "null" if value is None else {str: "string", bool: "boolean", int: "integer", float: "number", list: "array", dict: "object"}.get(type(value))
    if kind not in kinds and not (kind == "integer" and "number" in kinds):
        raise MeshError(f"{path} has an invalid type")
    if "enum" in schema and value not in schema["enum"]:
        raise MeshError(f"{path} is not an allowed value")
    if kind in ("integer", "number"):
        if not math.isfinite(value) or value < schema.get("minimum", value) or value > schema.get("maximum", value) or ("exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]):
            raise MeshError(f"{path} is outside its finite bounds")
    if kind == "string":
        if "\x00" in value or len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", len(value)) or ("pattern" in schema and not re.fullmatch(schema["pattern"], value)):
            raise MeshError(f"{path} is invalid")
    if kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            raise MeshError(f"{path} has an invalid number of items")
        result = [validate_value(v, schema["items"], f"{path}[{i}]") for i, v in enumerate(value)]
        if schema.get("uniqueItems") and len({repr(v) for v in result}) != len(result):
            raise MeshError(f"{path} contains duplicates")
        return result
    if kind == "object" and "properties" in schema:
        props = schema["properties"]
        if set(schema.get("required", [])) - set(value) or (not schema.get("additionalProperties", True) and set(value) - set(props)):
            raise MeshError(f"{path} has missing or unknown fields")
        return {k: validate_value(value.get(k, copy.deepcopy(s["default"]) if "default" in s else None), s, path + "." + k)
                for k, s in props.items() if k in value or "default" in s}
    return copy.deepcopy(value)


def validate(name, arguments):
    if name not in TOOL_MAP:
        raise MeshError("unknown tool")
    return validate_value(arguments, TOOL_MAP[name]["inputSchema"])


def envelope(**values):
    return {"schema_version": SCHEMA_VERSION, "tool_version": __version__, **values}
