"""Immutable, read-only envelope-mesh plans; no native execution here."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

RESERVED_PREFIX = "_envTmp"
MODES = ("components", "solids")


class MeshError(ValueError):
    code = "INVALID_ARGUMENTS"


DEFAULTS = {"mesh_size": 0.5, "mesh_min_size": 0.025, "jacobian": 0.7, "min_layers": 2,
            "orientation": "auto", "angle": 0.0, "adapt_oblique": True}
LIMITS = {"mesh_size": (0.001, 1000.0), "mesh_min_size": (0.001, 1000.0)}
ORIENTATIONS = ("auto", "axis", "angle")


def digest(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def validate_component_names(names):
    if not isinstance(names, (list, tuple)) or not 1 <= len(names) <= 50:
        raise MeshError("component_names must be a list of 1..50 exact component names")
    checked = []
    for name in names:
        if not isinstance(name, str):
            raise MeshError("component_names entries must be strings")
        name = name.strip()
        if not name or len(name) > 160 or any(c in name for c in "\n\r\x00"):
            raise MeshError("component_names entries must be nonempty single-line names")
        if name.startswith(RESERVED_PREFIX):
            raise MeshError("component_names must not use the algorithm's reserved _envTmp prefix")
        if name in checked:
            raise MeshError("component_names must be unique")
        checked.append(name)
    return checked


def validate_solid_ids(ids):
    if not isinstance(ids, (list, tuple)) or not 1 <= len(ids) <= 1000:
        raise MeshError("solid_ids must be a list of 1..1000 positive integer IDs")
    checked = []
    for value in ids:
        if type(value) is not int or not 1 <= value <= 2_000_000_000:
            raise MeshError("solid_ids entries must be positive integers")
        if value in checked:
            raise MeshError("solid_ids must be unique")
        checked.append(value)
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
    layers = values["min_layers"]
    if type(layers) is not int or not 1 <= layers <= 1000:
        raise MeshError("min_layers must be an integer between 1 and 1000")
    if values["mesh_min_size"] >= values["mesh_size"]:
        raise MeshError("mesh_min_size must be smaller than mesh_size")
    if type(values["adapt_oblique"]) is not bool:
        raise MeshError("adapt_oblique must be boolean")
    if not isinstance(values["orientation"], str) or values["orientation"] not in ORIENTATIONS:
        raise MeshError("orientation must be one of auto, axis, angle")
    angle = values["angle"]
    if type(angle) is bool or type(angle) not in (int, float) or not math.isfinite(angle):
        raise MeshError("angle must be a finite number of degrees")
    values["angle"] = float(angle)
    return values


def validate_targets(mode, component_names, solid_ids):
    if mode not in MODES:
        raise MeshError("mode must be 'components' or 'solids'")
    named = validate_component_names(component_names) if component_names else None
    ids = validate_solid_ids(solid_ids) if solid_ids else None
    if mode == "components":
        if not named:
            raise MeshError("components mode requires component_names")
        if ids:
            raise MeshError("components mode must not pass solid_ids")
        return named, None
    if not ids:
        raise MeshError("solids mode requires solid_ids")
    if named:
        raise MeshError("solids mode must not pass component_names")
    return None, ids


def plan_digest(plan):
    payload = {k: v for k, v in plan.items() if k != "plan_id"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False, separators=(",", ":")).encode()).hexdigest()


class EnvelopeMesh:
    def plan(self, input_path, output_path=None, *, mode="components", component_names=None,
             solid_ids=None, parameters=None, allow_partial=False):
        from .executor import code_digest
        source = Path(input_path).expanduser().resolve(strict=True)
        if not source.is_file() or source.suffix.lower() != ".hm" or not source.stat().st_size:
            raise MeshError("input_path must be a nonempty .hm file")
        names, ids = validate_targets(mode, component_names, solid_ids)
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
        if type(allow_partial) is not bool:
            raise MeshError("allow_partial must be boolean")
        values = validate_parameters(parameters)
        plan = {"input_path": str(source), "input_sha256": digest(source), "input_format": ".hm",
                "output_path": str(dest), "mode": mode,
                "component_names": names, "solid_ids": ids,
                "parameters": values, "allow_partial": allow_partial, "code_sha256": code_digest(),
                "stages": ["envelope", "independent_reload"],
                "units": "model_units", "geometry_preflight": False}
        plan["plan_id"] = plan_digest(plan)
        return plan

    def validate_plan(self, plan, *, confirmed=False):
        if confirmed is not True:
            raise MeshError("explicit confirmation required for this plan")
        if not isinstance(plan, dict) or plan.get("plan_id") != plan_digest(plan):
            raise MeshError("plan has been modified")
        current = self.plan(plan["input_path"], plan["output_path"], mode=plan.get("mode", "components"),
                            component_names=plan.get("component_names"), solid_ids=plan.get("solid_ids"),
                            parameters=plan["parameters"], allow_partial=plan.get("allow_partial", False))
        if current != plan:
            raise MeshError("input or code changed since plan was created; make and confirm a new plan")
        return current
