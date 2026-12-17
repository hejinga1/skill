"""Immutable, read-only meshing plans; no native execution in this module."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

RESERVED_COMPONENTS = {"tempfpc", "tempfpcsolid"}


class MeshError(ValueError):
    code = "INVALID_ARGUMENTS"


DEFAULTS = {
    "mesh_size": 0.5,
    "mesh_min_size": 0.05,
    "jacobian": 0.7,
    "angle_quad_max": 135.0,
    "angle_quad_min": 45.0,
    "angle_tria_max": 120.0,
    "angle_tria_min": 20.0,
    "thick_layers": 1,
}

LIMITS = {
    "mesh_size": (0.001, 1000.0),
    "mesh_min_size": (0.001, 1000.0),
    "angle_quad_max": (91.0, 179.0),
    "angle_quad_min": (1.0, 89.0),
    "angle_tria_max": (61.0, 179.0),
    "angle_tria_min": (1.0, 59.0),
}


def digest(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def validate_profile_names(names):
    if not isinstance(names, (list, tuple)) or not 1 <= len(names) <= 50:
        raise MeshError("component_names must be a list of 1..50 exact component names")
    checked = []
    for name in names:
        if not isinstance(name, str):
            raise MeshError("component_names entries must be strings")
        name = name.strip()
        if not name or len(name) > 160 or any(c in name for c in "\n\r\x00"):
            raise MeshError("component_names entries must be nonempty single-line names")
        if name in RESERVED_COMPONENTS or name.startswith("FPC_FAILED_"):
            raise MeshError("component_names must not use the algorithm's reserved scratch names")
        if name in checked:
            raise MeshError("component_names must be unique")
        checked.append(name)
    return checked


def validate_parameters(params=None):
    if params is not None and not isinstance(params, dict):
        raise MeshError("parameters must be an object")
    values = dict(DEFAULTS)
    supplied = params if params is not None else {}
    if set(supplied) - set(values):
        raise MeshError("unknown parameters: " + ", ".join(sorted(set(supplied) - set(values))))
    values.update(supplied)
    for key, (low, high) in LIMITS.items():
        value = values[key]
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise MeshError(f"{key} must be a finite number in {low}..{high}")
        values[key] = float(value)
    jacobian = values["jacobian"]
    if type(jacobian) not in (int, float) or not math.isfinite(jacobian) or not 0.01 <= jacobian <= 0.999:
        raise MeshError("jacobian must be in 0.01..0.999")
    values["jacobian"] = float(jacobian)
    layers = values["thick_layers"]
    if type(layers) is not int or not 1 <= layers <= 100:
        raise MeshError("thick_layers must be an integer between 1 and 100")
    if values["mesh_min_size"] >= values["mesh_size"]:
        raise MeshError("mesh_min_size must be smaller than mesh_size")
    return values


def plan_digest(plan):
    payload = {k: v for k, v in plan.items() if k != "plan_id"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False, separators=(",", ":")).encode()).hexdigest()


class FPCMesh:
    def plan(self, input_path, component_names, *, output_path=None, parameters=None):
        from .executor import code_digest
        source = Path(input_path).expanduser().resolve(strict=True)
        if not source.is_file() or source.suffix.lower() != ".hm" or not source.stat().st_size:
            raise MeshError("input_path must be a nonempty .hm file")
        names = validate_profile_names(component_names)
        if output_path is None:
            raise MeshError("output_path is required")
        requested = Path(output_path).expanduser()
        dest = requested.resolve()
        if dest == source:
            raise MeshError("output_path must be different from input_path")
        if requested.is_symlink() or dest.suffix.lower() != ".hm" or dest.exists() or dest.is_symlink():
            raise MeshError("output_path must be a new .hm file; existing outputs are refused")
        if not dest.parent.is_dir():
            raise MeshError("output parent directory must exist")
        values = validate_parameters(parameters)
        plan = {"input_path": str(source), "input_sha256": digest(source), "input_format": ".hm",
                "output_path": str(dest), "component_names": names,
                "parameters": values, "code_sha256": code_digest(),
                "stages": ["clean", "hardpoints", "surface", "solids", "independent_reload"],
                "units": "model_units", "geometry_preflight": False}
        plan["plan_id"] = plan_digest(plan)
        return plan

    def validate_plan(self, plan, *, confirmed=False):
        if confirmed is not True:
            raise MeshError("explicit confirmation required for this plan")
        if not isinstance(plan, dict) or plan.get("plan_id") != plan_digest(plan):
            raise MeshError("plan has been modified")
        current = self.plan(plan["input_path"], plan["component_names"],
                            output_path=plan["output_path"], parameters=plan["parameters"])
        if current != plan:
            raise MeshError("input or code changed since plan was created; make and confirm a new plan")
        return current
