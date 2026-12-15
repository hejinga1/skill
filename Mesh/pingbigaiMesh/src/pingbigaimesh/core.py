"""Read-only shield-cover plans; front/back follow the global-Z convention."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

STAGES = ("auto", "surface", "volume")
DEFAULTS = {"mesh_size": 0.5, "mesh_min_size": 0.05, "jacobian": 0.7, "solder_height": 0.05}


class MeshError(ValueError):
    code = "INVALID_ARGUMENTS"


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            value.update(block)
    return value.hexdigest()


def component_names(values):
    if type(values) is not list or len(values) > 50:
        raise MeshError("component_names must be an array of at most 50 names")
    names = []
    for value in values:
        if not isinstance(value, str) or not value.strip() or len(value) > 160 or any(c in value for c in "\r\n\x00"):
            raise MeshError("component names must be nonempty single-line strings")
        names.append(value.strip())
    if len(set(names)) != len(names):
        raise MeshError("component_names must be unique")
    return names


def solid_ids(values):
    if type(values) is not list or len(values) > 1000 or any(type(v) is not int or not 1 <= v <= 2000000000 for v in values):
        raise MeshError("solid_ids must contain at most 1000 positive integer IDs")
    if len(set(values)) != len(values):
        raise MeshError("solid_ids must be unique")
    return values


def parameters(values=None):
    if values is not None and type(values) is not dict:
        raise MeshError("parameters must be an object")
    result = {**DEFAULTS, **(values or {})}
    if set(result) != set(DEFAULTS):
        raise MeshError("unknown shield parameters; body and solder each use one layer")
    for key in result:
        value = result[key]
        if type(value) not in (float, int) or not math.isfinite(value) or not 0 < value <= 1000:
            raise MeshError(f"{key} must be a finite positive number")
        result[key] = float(value)
    if not 0.01 <= result["jacobian"] <= 0.999:
        raise MeshError("jacobian must be in 0.01..0.999")
    if result["mesh_min_size"] >= result["mesh_size"]:
        raise MeshError("mesh_min_size must be smaller than mesh_size")
    return result


def fingerprint(plan):
    return hashlib.sha256(json.dumps({k: v for k, v in plan.items() if k != "plan_id"}, sort_keys=True,
                                     ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def make_plan(input_path, output_path, component_names=None, solid_ids=None, side="FRONT", stage="auto", parameters=None, replace_solder=False, allow_surface_pending=False):
    from .runtime import code_digest
    source, output = Path(input_path).expanduser().resolve(strict=True), Path(output_path).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".hm" or not source.stat().st_size:
        raise MeshError("input_path must be a nonempty HM file")
    if output == source or output.suffix.lower() != ".hm" or output.exists() or output.is_symlink():
        raise MeshError("output_path must be a new HM file distinct from the input")
    if not output.parent.is_dir():
        raise MeshError("output parent directory must exist")
    names = globals()["component_names"]([] if component_names is None else component_names)
    ids = globals()["solid_ids"]([] if solid_ids is None else solid_ids)
    if bool(names) == bool(ids):
        raise MeshError("select exactly one of component_names or solid_ids")
    if side not in ("FRONT", "BACK") or stage not in STAGES:
        raise MeshError("side must be FRONT/BACK and stage must be auto/surface/volume")
    if type(replace_solder) is not bool or type(allow_surface_pending) is not bool:
        raise MeshError("replace_solder and allow_surface_pending must be boolean")
    if allow_surface_pending and stage != "surface":
        raise MeshError("allow_surface_pending applies only to the surface stage")
    if replace_solder and stage == "surface":
        raise MeshError("replace_solder applies only to body/solder generation")
    plan = {"input_path": str(source), "output_path": str(output), "component_names": names,
            "solid_ids": ids, "side": side, "stage": stage, "replace_solder": replace_solder,
            "allow_surface_pending": allow_surface_pending, "parameters": globals()["parameters"](parameters),
            "input_sha256": digest(source), "code_sha256": code_digest(), "units": "model_units",
            "thickness_layers": 1, "solder_layers": 1, "geometry_preflight": False}
    plan["plan_id"] = fingerprint(plan)
    return plan


def validate_plan(plan, confirmed=False):
    if confirmed is not True:
        raise MeshError("explicit confirmation required for this plan")
    if type(plan) is not dict or plan.get("plan_id") != fingerprint(plan):
        raise MeshError("plan has been modified")
    current = make_plan(**{k: plan[k] for k in ("input_path", "output_path", "component_names", "solid_ids", "side", "stage", "parameters", "replace_solder", "allow_surface_pending")})
    if current != plan:
        raise MeshError("input or code changed; create a new plan")
    return current


def native_values(plan):
    return {"components": plan.get("component_names", []), "solids": plan.get("solid_ids", []),
            "side": plan.get("side", "FRONT"), "stage": plan.get("stage", "auto"),
            "replace_solder": plan.get("replace_solder", False),
            "allow_surface_pending": plan.get("allow_surface_pending", False),
            "params": plan.get("parameters", DEFAULTS)}
