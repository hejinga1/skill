from __future__ import annotations

import copy
import math
import re

from . import PATCH_VERSION, SCHEMA_VERSION, UPSTREAM_VERSION, __version__


class InputError(ValueError):
    code = "INVALID_ARGUMENTS"


def field(kind, description, default=..., **extras):
    result = {"type": kind, "description": description, **extras}
    if default is not ...:
        result["default"] = default
    return result


MODEL = {
    "input_model_path": field("string", "Nonempty HM or STP/STEP. HM writes its accepted mesh back to the input path; STP generates <stem>-mesh.hm. Existing mesh optimize/check requires HM."),
    "component_ids": field(["array", "null"], "Actual component IDs bound to expected_model_sha256; null selects all for inspection/check.", None,
        items={"type": "integer", "minimum": 1}, uniqueItems=True),
    "expected_model_sha256": field(["string", "null"], "Model SHA-256 returned by inspection; reject stale component IDs.", None),
    "hypermesh_path": field(["string", "null"], "Headless HyperMesh hmbatch.exe only; GUI launchers are rejected. Single call overrides environment/configuration.", None),
}
PARAMETERS = {
    "element_size": field("number", "Global element size in millimeters.", 0.5, exclusiveMinimum=0),
    "minimum_size": field("number", "Minimum edge/height, less than 25% of global size.", 0.025, exclusiveMinimum=0),
    "minimum_collapse": field("number", "Minimum tetra collapse, between zero and one.", 0.1, exclusiveMinimum=0, exclusiveMaximum=1),
    "maximum_size": field(["number", "null"], "Maximum edge; null uses 5 * element_size.", None),
    "jacobian": field("number", "Minimum native 3D Jacobian.", 0.7, exclusiveMinimum=0, maximum=1),
    "volume_tolerance": field("number", "Maximum relative volume error against source CAD/mesh.", 0.02, exclusiveMinimum=0, exclusiveMaximum=1),
    "units": field("string", "Input geometry and sizes use millimeters; no implicit unit conversion.", "mm", enum=["mm"]),
}
GENERATE = {
    "output_directory": field(["string", "null"], "STP/STEP output directory; defaults to the input directory. Output <stem>-mesh.hm must not exist. HM input is committed in place and cannot be redirected.", None),
    "simlab_path": field(["string", "null"], "Required SimLab .bat/.exe launcher, resolved from call > environment > config. Configure after installation or device migration.", None),
    "refine_corners": field("boolean", "Use global XY four-corner refinement.", False),
    "corner_ratio": field("number", "Global X bbox width / corner length; greater than two.", 5.0),
    "corner_size": field("number", "Corner size in mm; <= global size and > 4 * minimum size.", 0.3),
    "hole_elements": field("integer", "Circle segmentation; zero disables the control.", 8, minimum=0),
    "auto_optimize": field("boolean", "Enabled by default: run the script's component optimization after all selected solids generate successfully. Change defaults only when explicitly requested.", True),
    "native_fallback": field("boolean", "Allow HyperMesh fallback after a SimLab compute failure, never after cancellation/cleanup failure.", True),
    "native_merge_tolerance": field(["number", "null"], "Native node equivalence tolerance in mm; null uses 0.2 * minimum_size.", None),
    "preserve_failed_mesh": field("boolean", "Retain owned problem meshes/checkpoints only during execution; terminal cleanup removes them.", True),
    "simlab_timeout_seconds": field(["integer", "null"], "Per SimLab invocation timeout; null uses configuration.", None),
}


def spec(name: str, operation: str, description: str, properties: dict, required=()):
    return {"name": name, "operation": operation, "description": description,
        "inputSchema": {"type": "object", "properties": copy.deepcopy(properties),
            "required": list(required), "additionalProperties": False}}


def build_tools():
    mesh = {**MODEL, **PARAMETERS, **GENERATE}
    mesh["component_ids"] = field("array", "Explicit actual component IDs.", items={"type": "integer", "minimum": 1}, minItems=1, uniqueItems=True)
    return [
        spec("tet_mesh_runtime_info", "runtime_info", "Read configuration/version/software paths without launching CAE; remind users to configure SimLab after installation or migration.", {}),
        spec("tet_mesh_inspect", "inspect", "Inspect a frozen .hm model; return actual component IDs and a model SHA-256. Queues a native read job.", MODEL, ("input_model_path",)),
        spec("tet_mesh_generate", "generate", "Generate Tet4, optionally refine corners and optimize. Returns queued job_id, not mesh acceptance. Read job_result for separate generation/optimization/reload validation.", mesh, ("input_model_path", "component_ids")),
        spec("tet_mesh_optimize", "optimize", "Optimize existing Tet4/Tet10 on a model copy. Validated Tet4 candidates preserve source mesh and clone component properties; result returns actual candidate IDs, not solver-ready node/element reference transfer.", mesh, ("input_model_path", "component_ids")),
        spec("tet_mesh_check", "check", "Check selected Tet4 quality, signed volume and boundary topology in a frozen HM. Does not require SimLab. Queued result must pass all reported checks.", {**MODEL, **PARAMETERS}, ("input_model_path",)),
        spec("tet_mesh_preview_corners", "preview_corners", "Read four-corner split-plane context on a frozen model. Global XY coordinates, millimeter geometry; HyperMesh only.", mesh, ("input_model_path", "component_ids")),
        spec("tet_mesh_job_status", "job_status", "Read persistent job state and native progress.", {"job_id": field("string", "Job ID.")}, ("job_id",)),
        spec("tet_mesh_job_result", "job_result", "Read final stage states, model hash, component mappings, quality and independent reload acceptance.", {"job_id": field("string", "Job ID.")}, ("job_id",)),
        spec("tet_mesh_job_log", "job_log", "Read owned worker/HyperMesh logs.", {"job_id": field("string", "Job ID."), "lines": field("integer", "Maximum trailing lines.", 100, minimum=1, maximum=2000)}, ("job_id",)),
        spec("tet_mesh_cancel_job", "cancel_job", "Cancel an owned job; queued cancellation is immediate and native cancellation waits for process cleanup.", {"job_id": field("string", "Job ID.")}, ("job_id",)),
        spec("tet_mesh_retry_job", "retry_job", "Retry a terminal non-successful job with identical input hash/parameters/code. Start a full isolated rerun from the original HM; cleaned checkpoints are not reused.", {"job_id": field("string", "Job ID.")}, ("job_id",)),
        spec("tet_mesh_list_jobs", "list_jobs", "List persistent jobs across all API/MCP/CLI adapters sharing the runtime directory.", {"limit": field("integer", "Maximum jobs.", 20, minimum=1, maximum=200)}, ()),
    ]


TOOLS = build_tools()
TOOL_MAP = {tool["name"]: tool for tool in TOOLS}


def validate(tool: str, arguments: dict) -> dict:
    if tool not in TOOL_MAP:
        raise InputError(f"Unknown tool: {tool}")
    if not isinstance(arguments, dict):
        raise InputError("arguments must be an object")
    schema = TOOL_MAP[tool]["inputSchema"]
    unknown = set(arguments) - set(schema["properties"])
    if unknown:
        raise InputError(f"Unknown arguments: {', '.join(sorted(unknown))}")
    if set(schema["required"]) - set(arguments):
        raise InputError(f"Missing arguments: {', '.join(sorted(set(schema['required']) - set(arguments)))}")
    values = {}
    for key, definition in schema["properties"].items():
        if key not in arguments and "default" not in definition:
            continue
        value = arguments.get(key, definition.get("default"))
        types = definition["type"] if isinstance(definition["type"], list) else [definition["type"]]
        valid = ((value is None and "null" in types) or (isinstance(value, str) and "string" in types)
            or (isinstance(value, bool) and "boolean" in types)
            or (isinstance(value, int) and not isinstance(value, bool) and "integer" in types)
            or (isinstance(value, (int, float)) and not isinstance(value, bool) and "number" in types)
            or (isinstance(value, list) and "array" in types))
        if not valid:
            raise InputError(f"{key} has an invalid type")
        if isinstance(value, str) and ("\x00" in value or not value.strip()):
            raise InputError(f"{key} must be nonempty and contain no NUL")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if not math.isfinite(value):
                raise InputError(f"{key} must be finite")
            for bound, compare in (("minimum", lambda v, b: v >= b), ("maximum", lambda v, b: v <= b),
                ("exclusiveMinimum", lambda v, b: v > b), ("exclusiveMaximum", lambda v, b: v < b)):
                if bound in definition and not compare(value, definition[bound]):
                    raise InputError(f"{key} is outside {bound}={definition[bound]}")
        if isinstance(value, list):
            if any(isinstance(v, bool) or not isinstance(v, int) or v < 1 for v in value) or len(set(value)) != len(value):
                raise InputError(f"{key} must contain distinct positive integer IDs")
            if not value:
                raise InputError(f"{key} cannot be empty; use null to select all")
        if "enum" in definition and value not in definition["enum"]:
            raise InputError(f"{key} must be one of {definition['enum']}")
        values[key] = value
    if values.get("expected_model_sha256") and not re.fullmatch(r"[a-fA-F0-9]{64}", values["expected_model_sha256"]):
        raise InputError("expected_model_sha256 must be a SHA-256 hex digest")
    return values


def native_parameters(values: dict, config) -> dict:
    result = {key: copy.deepcopy(item.get("default")) for key, item in {**PARAMETERS, **GENERATE}.items()}
    result.update({key: value for key, value in values.items() if key in result})
    result["maximum_size"] = result["maximum_size"] if result["maximum_size"] is not None else result["element_size"] * 5
    result["native_merge_tolerance"] = result["native_merge_tolerance"] if result["native_merge_tolerance"] is not None else result["minimum_size"] * 0.2
    result["simlab_timeout_seconds"] = result["simlab_timeout_seconds"] or config.simlab_timeout_seconds
    for name in ("maximum_size", "native_merge_tolerance", "corner_ratio", "corner_size"):
        v = result[name]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0:
            raise InputError(f"{name} must be finite and positive")
    if result["minimum_size"] >= result["element_size"] * 0.25:
        raise InputError("minimum_size must be less than 25% of element_size")
    if result["maximum_size"] < result["element_size"]:
        raise InputError("maximum_size must be >= element_size")
    if result["native_merge_tolerance"] >= result["minimum_size"]:
        raise InputError("native_merge_tolerance must be less than minimum_size")
    if result["refine_corners"] and (result["corner_ratio"] <= 2 or result["corner_size"] > result["element_size"]
        or result["minimum_size"] >= result["corner_size"] * 0.25):
        raise InputError("Corner ratio must be >2; corner_size <= element_size; minimum_size < 25% of corner_size")
    return result


def envelope(**values):
    return {"schema_version": SCHEMA_VERSION, "tool_version": __version__,
        "algorithm_version": UPSTREAM_VERSION, "patch_version": PATCH_VERSION, **values}
