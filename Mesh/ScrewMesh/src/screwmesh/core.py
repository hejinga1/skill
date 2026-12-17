"""Immutable, read-only screw-mesh plans; no native execution here."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path


class MeshError(ValueError):
    code = "INVALID_ARGUMENTS"


DEFAULTS = {"mesh_size": 0.5, "mesh_min_size": 0.025, "jacobian": 0.7, "head_layers": 1,
            "collapse": 0.1, "holnum": 8}
LIMITS = {"mesh_size": (0.001, 1000.0), "mesh_min_size": (0.001, 1000.0)}


EXTERNAL_SCRIPT_KEYS = ("meshopt_script", "inpclean_script")


def digest(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def external_script_hashes(runtime):
    return {key: digest(runtime[key]) for key in EXTERNAL_SCRIPT_KEYS}


def validate_external_script_hashes(runtime, expected):
    if not isinstance(expected, dict) or set(expected) != set(EXTERNAL_SCRIPT_KEYS):
        raise MeshError("structure_tet plan is missing its external script fingerprint")
    if not isinstance(runtime, dict):
        raise MeshError("structure_tet plan is missing its external runtime binding")
    for key in EXTERNAL_SCRIPT_KEYS:
        path = runtime.get(key)
        if not isinstance(path, str) or not path:
            raise MeshError("structure_tet plan is missing its external runtime binding")
        try:
            actual = digest(path)
        except OSError as exc:
            raise MeshError(f"{key} changed since plan; create a new plan") from exc
        if actual != expected[key]:
            raise MeshError(f"{key} changed since plan; create a new plan")


def validate_names(names, key="component_names", minimum=1):
    if not isinstance(names, (list, tuple)) or not minimum <= len(names) <= 50:
        raise MeshError(f"{key} must be a list of {minimum}..50 exact component names")
    checked = []
    for name in names:
        if not isinstance(name, str):
            raise MeshError(f"{key} entries must be strings")
        name = name.strip()
        if not name or len(name) > 160 or any(c in name for c in "\n\r\x00"):
            raise MeshError(f"{key} entries must be nonempty single-line names")
        if name in checked:
            raise MeshError(f"{key} must be unique")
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
    layers = values["head_layers"]
    if type(layers) is not int or not 1 <= layers <= 50:
        raise MeshError("head_layers must be an integer between 1 and 50")
    if values["mesh_min_size"] >= values["mesh_size"]:
        raise MeshError("mesh_min_size must be smaller than mesh_size")
    if type(values["collapse"]) not in (int, float) or not math.isfinite(values["collapse"]) or not 0 < values["collapse"] <= 1:
        raise MeshError("collapse must be a finite number in (0, 1]")
    values["collapse"] = float(values["collapse"])
    if type(values["holnum"]) is not int or not 1 <= values["holnum"] <= 1000:
        raise MeshError("holnum must be an integer between 1 and 1000")
    return values


def plan_digest(plan):
    payload = {k: v for k, v in plan.items() if k != "plan_id"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False, separators=(",", ":")).encode()).hexdigest()


class ScrewMesh:
    def plan(self, input_path, output_path=None, *, screw_component_names=None, structure_component_names=None,
             parameters=None, stage="screws"):
        from .executor import code_digest
        source = Path(input_path).expanduser().resolve(strict=True)
        if not source.is_file() or source.suffix.lower() != ".hm" or not source.stat().st_size:
            raise MeshError("input_path must be a nonempty .hm file")
        screws = validate_names(screw_component_names or [], "screw_component_names", 0)
        structures = validate_names(structure_component_names or [], "structure_component_names", 0)
        if set(screws) & set(structures):
            raise MeshError("screw and structure component names must be disjoint")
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
        if stage not in {"screws", "structure_tet"}:
            raise MeshError("stage must be screws or structure_tet")
        if stage == "screws" and not screws:
            raise MeshError("screws stage requires screw_component_names")
        if stage == "structure_tet" and not structures:
            raise MeshError("structure_tet requires structure_component_names")
        values = validate_parameters(parameters)
        stages = (["ScrewMesh", "independent_reload"] if stage == "structure_tet" else
                  ["GenScrewAndHole", "independent_reload"])
        plan = {"input_path": str(source), "input_sha256": digest(source), "input_format": ".hm",
                "output_path": str(dest), "screw_component_names": screws,
                "structure_component_names": structures, "stage": stage,
                "parameters": values, "code_sha256": code_digest(),
                "stages": stages,
                "units": "model_units", "geometry_preflight": False}
        plan["plan_id"] = plan_digest(plan)
        return plan

    def validate_plan(self, plan, *, confirmed=False):
        if confirmed is not True:
            raise MeshError("explicit confirmation required for this plan")
        if not isinstance(plan, dict) or plan.get("plan_id") != plan_digest(plan):
            raise MeshError("plan has been modified")
        current = self.plan(plan["input_path"], plan["output_path"],
                            screw_component_names=plan["screw_component_names"],
                            structure_component_names=plan.get("structure_component_names"),
                            parameters=plan["parameters"], stage=plan.get("stage", "screws"))
        if plan.get("stage") == "structure_tet":
            if not isinstance(plan.get("external_runtime"), dict):
                raise MeshError("structure_tet plan is missing its external runtime binding")
            hashes = plan.get("external_runtime_sha256")
            validate_external_script_hashes(plan["external_runtime"], hashes)
            current["external_runtime"] = plan["external_runtime"]
            current["external_runtime_sha256"] = hashes
            current["plan_id"] = plan_digest(current)
        if current != plan:
            raise MeshError("input or code changed since plan was created; make and confirm a new plan")
        return current
