"""One portable tool contract shared by all transports."""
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
IDS = field("array", [], items=field("integer", minimum=1, maximum=2000000000), maxItems=1000, uniqueItems=True)
PATH = field("string", minLength=1, description="Existing nonempty HM or STP/STEP path on the execution machine.")
SOFTWARE = field(["string", "null"], None)
PARAMS = field("object", {}, additionalProperties=True)


def tool(operation, description, properties=None, required=()):
    return {"name": TOOL_PREFIX + "_" + operation, "description": description,
            "inputSchema": {"type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}


JOB = {"job_id": field("string", pattern="^[a-f0-9]{24}$")}
TOOLS = [
    tool("runtime_info", "Read configuration and bundled algorithm availability; never launch CAE."),
    tool("inspect", "Inspect a frozen HM/STP/STEP copy: thin-solid thickness and FRONT/BACK source groups.",
         {"input_path": PATH, "component_names": NAMES, "hypermesh_path": SOFTWARE}, ["input_path"]),
    tool("check", "Check existing mixed shells/Hex8/Wedge6 in a frozen HM copy; no output publication.",
         {"input_path": PATH, "component_names": NAMES, "parameters": PARAMS, "hypermesh_path": SOFTWARE}, ["input_path"]),
    tool("plan", "Plan shield source surfaces, one-layer mixed body and one-layer solder; no native execution.",
         {"input_path": PATH, "output_path": field(["string", "null"], None, description="Optional for STP (<stem>-mesh.hm); HM is committed in place and must match the input."), "component_names": NAMES, "solid_ids": IDS,
          "side": field("string", "FRONT", enum=["FRONT", "BACK"]), "stage": field("string", "auto", enum=list(STAGES)),
          "replace_solder": field("boolean", False),
          "allow_surface_pending": field("boolean", False, description="Record partial/surface_pending without publishing a diagnostic HM; return the previous trusted HM or input."),
          "parameters": PARAMS}, ["input_path"]),
    tool("run", "Queue a confirmed plan; independent reload must pass before output publication.",
         {"plan": field("object", additionalProperties=True), "confirmed": field("boolean", False), "hypermesh_path": SOFTWARE}, ["plan"]),
    tool("job_status", "Read durable state and native progress.", JOB, ["job_id"]),
    tool("job_result", "Read the terminal result and clean intermediate files; retry uses the original input and code.", JOB, ["job_id"]),
    tool("job_log", "Read bounded log tails.", {**JOB, "lines": field("integer", 100, minimum=1, maximum=2000)}, ["job_id"]),
    tool("cancel_job", "Cancel only the owned job and preserve cleanup diagnostics.", JOB, ["job_id"]),
    tool("retry_job", "Confirm a full rerun of an unchanged failed plan and frozen software configuration.",
         {**JOB, "confirmed": field("boolean", False)}, ["job_id"]),
    tool("list_jobs", "List jobs shared by API, CLI, MCP and plugins.", {"limit": field("integer", 20, minimum=1, maximum=200)}),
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
