"""Immutable, read-only meshing plans; no native execution in this module."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path


class MeshError(ValueError):
    code = "INVALID_ARGUMENTS"


DEFAULTS = {"mesh_size": 0.8, "mesh_min_size": 0.025, "jacobian": 0.7,
            "corner_size": 0.3, "corner_arc_factor": 1.2, "thick_layers": 4,
            "skip_meshed_faces": True, "material": "CG5"}


def digest(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def validate_parameters(params=None):
    if params is not None and not isinstance(params, dict):
        raise MeshError("parameters must be an object")
    values = dict(DEFAULTS)
    supplied = params if params is not None else {}
    if set(supplied) - set(values):
        raise MeshError("unknown parameters: " + ", ".join(sorted(set(supplied) - set(values))))
    values.update(supplied)
    for key in ("mesh_size", "mesh_min_size", "corner_size", "corner_arc_factor"):
        value = values[key]
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value < 10000:
            raise MeshError(f"{key} must be a finite positive number below 10000")
    if type(values["jacobian"]) not in (float, int) or not 0 < values["jacobian"] <= 1:
        raise MeshError("jacobian must be in (0,1]")
    if type(values["thick_layers"]) is not int or not 1 <= values["thick_layers"] <= 100:
        raise MeshError("thick_layers must be an integer between 1 and 100")
    if type(values["skip_meshed_faces"]) is not bool:
        raise MeshError("skip_meshed_faces must be boolean")
    material = values["material"]
    if not isinstance(material, str) or not material or len(material) > 32 or not all(c.isalnum() or c in "_-" for c in material):
        raise MeshError("material must be 1-32 alphanumeric/_/- characters")
    return values


def plan_digest(plan):
    payload = {k: v for k, v in plan.items() if k != "plan_id"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                    allow_nan=False, separators=(",", ":")).encode()).hexdigest()


class GlassMesh:
    def plan(self, input_path, component_name, *, output_path, parameters=None):
        from .executor import code_digest
        source = Path(input_path).expanduser().resolve(strict=True)
        if not source.is_file() or source.suffix.lower() != ".hm" or not source.stat().st_size:
            raise MeshError("input_path must be a nonempty .hm file")
        if not isinstance(component_name, str) or not component_name.strip() or len(component_name) > 160 or any(c in component_name for c in "\n\r\x00"):
            raise MeshError("component_name is required")
        dest = Path(output_path).expanduser().resolve()
        if dest == source:
            raise MeshError("output_path must be different from input_path")
        if dest.suffix.lower() != ".hm" or dest.exists() or dest.is_symlink():
            raise MeshError("output_path must be a new .hm file; existing outputs are refused")
        if not dest.parent.is_dir():
            raise MeshError("output parent directory must exist")
        values = validate_parameters(parameters)
        expected_component = f"TP-LENS-R-{values['material']}"
        if component_name.strip() != expected_component:
            raise MeshError(f"component_name must be exactly {expected_component} for material {values['material']}")
        plan = {"input_path": str(source), "input_sha256": digest(source),
                "output_path": str(dest), "component_name": component_name.strip(),
                "parameters": values, "code_sha256": code_digest(),
                "stages": ["split", "seams", "secondary_split", "hardpoints", "surface", "solids", "independent_reload"],
                "units": "model_units", "geometry_preflight": False}
        plan["plan_id"] = plan_digest(plan)
        return plan

    def validate_plan(self, plan, *, confirmed=False):
        if confirmed is not True:
            raise MeshError("explicit confirmation required for this plan")
        if not isinstance(plan, dict) or plan.get("plan_id") != plan_digest(plan):
            raise MeshError("plan has been modified")
        current = self.plan(plan["input_path"], plan["component_name"],
                            output_path=plan["output_path"], parameters=plan["parameters"])
        if current != plan:
            raise MeshError("input or code changed since plan was created; make and confirm a new plan")
        return current
