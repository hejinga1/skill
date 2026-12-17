"""Read-only, fingerprinted PCB plans and domain validation."""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

STAGES = ("all", "chips", "board", "split", "surface", "volume", "continue", "cleanup_work",
          "delete_chip_mesh", "delete_silkscreen")
DEFAULTS = {"pcb_size": 0.25, "chip_size": 0.4, "solder_size": 0.07,
            "pcb_layers": 3, "chip_layers": 3, "jacobian": 0.7,
            "solder_material": "SAC305", "minimum_size": 0.001}


class MeshError(ValueError):
    code = "INVALID_ARGUMENTS"


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            value.update(block)
    return value.hexdigest()


def name(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 160 or any(c in value for c in "\r\n\x00"):
        raise MeshError("component names must be nonempty single-line strings, at most 160 characters")
    return value.strip()


def component_names(values):
    if type(values) is not list or len(values) > 50:
        raise MeshError("component_names must be an array of at most 50 names")
    result = [name(v) for v in values]
    if len(set(result)) != len(result):
        raise MeshError("component_names must be unique")
    return result


def chip_base(value):
    match = re.search(r"-(?:R|I)-", value)
    if not match or not value[:match.start()] or not value[match.end():]:
        raise MeshError("chip names must be <device>-R-<material> or <device>-I-<material>")
    return value[:match.start()]


def parameters(values=None):
    if values is not None and type(values) is not dict:
        raise MeshError("parameters must be an object")
    result = {**DEFAULTS, **(values or {})}
    if set(result) != set(DEFAULTS):
        raise MeshError("unknown PCB parameters")
    for key in ("pcb_size", "chip_size", "solder_size", "minimum_size"):
        value = result[key]
        if type(value) not in (float, int) or not math.isfinite(value) or not 0.000001 <= value <= 1000:
            raise MeshError(f"{key} must be finite in 0.000001..1000")
        result[key] = float(value)
    if result["minimum_size"] >= min(result[k] for k in ("pcb_size", "chip_size", "solder_size")):
        raise MeshError("minimum_size must be smaller than all requested mesh sizes")
    for key in ("pcb_layers", "chip_layers"):
        if type(result[key]) is not int or not 1 <= result[key] <= 100:
            raise MeshError(f"{key} must be an integer in 1..100")
    if type(result["jacobian"]) not in (float, int) or not math.isfinite(result["jacobian"]) or not 0.01 <= result["jacobian"] <= 0.999:
        raise MeshError("jacobian must be finite in 0.01..0.999")
    if not isinstance(result["solder_material"], str) or not re.fullmatch(r"[A-Za-z0-9_]+", result["solder_material"]):
        raise MeshError("solder_material must be an alphanumeric material code")
    return result


def chip_rows(rows, minimum=1):
    if type(rows) is not list or not minimum <= len(rows) <= 500:
        raise MeshError(f"chips must be an array of {minimum}..500 chip rows")
    result, seen = [], set()
    for row in rows:
        if type(row) is not dict or set(row) - {"component_name", "direction", "package", "solder_height", "solder_layers"}:
            raise MeshError("invalid or unknown chip row fields")
        if not {"component_name", "direction", "solder_height", "solder_layers"} <= set(row):
            raise MeshError("chip row requires component_name, direction, solder_height, solder_layers")
        current = {"package": "auto", **row, "component_name": name(row["component_name"])}
        base = chip_base(current["component_name"])
        if base in seen:
            raise MeshError("chip base names must be unique; their solder/film/set names would collide")
        seen.add(base)
        if current["direction"] not in ("TOP", "BOTTOM"):
            raise MeshError("chip direction must be TOP or BOTTOM")
        h = current["solder_height"]
        if type(h) not in (float, int) or not math.isfinite(h) or not 0 < h <= 1000:
            raise MeshError("solder_height must be a finite positive number")
        if type(current["solder_layers"]) is not int or not 1 <= current["solder_layers"] <= 100:
            raise MeshError("solder_layers must be an integer in 1..100")
        current["package"] = name(current["package"])
        result.append(current)
    return result


def fingerprint(plan):
    payload = {k: v for k, v in plan.items() if k != "plan_id"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def make_plan(input_path, output_path, pcb_component_name="", chips=None, stage="all", parameters=None,
              line_ids=None, reuse_chip_mesh=False, replace_pcb_mesh=False, pad_component_names=None, allow_face_pending=False):
    from .runtime import code_digest
    source = Path(input_path).expanduser().resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".hm" or not source.stat().st_size:
        raise MeshError("input_path must be a nonempty .hm file")
    if output_path is None:
        raise MeshError("output_path is required")
    requested = Path(output_path).expanduser()
    output = requested.resolve()
    if output == source:
        raise MeshError("output_path must be different from input_path")
    if requested.is_symlink() or output.suffix.lower() != ".hm" or output.exists() or output.is_symlink():
        raise MeshError("output_path must be a new .hm file; existing outputs and symlinks are refused")
    if not output.parent.is_dir():
        raise MeshError("output parent directory must exist")
    if stage not in STAGES:
        raise MeshError("unsupported PCB stage")
    if type(reuse_chip_mesh) is not bool or type(replace_pcb_mesh) is not bool or type(allow_face_pending) is not bool:
        raise MeshError("reuse_chip_mesh, replace_pcb_mesh and allow_face_pending must be boolean")
    if allow_face_pending and stage != "surface":
        raise MeshError("allow_face_pending applies only to the surface stage")
    if reuse_chip_mesh and stage not in ("all", "chips"):
        raise MeshError("reuse_chip_mesh applies to all/chips stages")
    if replace_pcb_mesh and stage not in ("all", "board", "volume"):
        raise MeshError("replace_pcb_mesh applies to all/board/volume stages")
    board, rows = name(pcb_component_name), chip_rows(
        [] if chips is None else chips,
        0 if stage in {"delete_silkscreen", "cleanup_work"} else 1,
    )
    pad_sources = component_names([] if pad_component_names is None else pad_component_names)
    if pad_sources and stage not in ("all", "chips"):
        raise MeshError("pad_component_names applies to all/chips stages")
    lines = [] if line_ids is None else line_ids
    if type(lines) is not list or len(lines) > 1000 or any(type(i) is not int or not 1 <= i <= 2000000000 for i in lines) or len(set(lines)) != len(lines):
        raise MeshError("line_ids must be unique positive integer IDs")
    if (stage == "delete_silkscreen") != bool(lines):
        raise MeshError("only delete_silkscreen requires explicit line_ids")
    if board in [r["component_name"] for r in rows] or board.startswith("__PCBMesh_"):
        raise MeshError("PCB and chip targets must be distinct and must not use scratch names")
    values = globals()["parameters"](parameters)
    plan = {"input_path": str(source), "output_path": str(output), "input_format": ".hm", "pcb_component_name": board,
            "chips": rows, "line_ids": lines, "stage": stage, "parameters": values,
            "reuse_chip_mesh": reuse_chip_mesh, "replace_pcb_mesh": replace_pcb_mesh,
            "pad_component_names": pad_sources, "allow_face_pending": allow_face_pending,
            "input_sha256": digest(source),
            "code_sha256": code_digest(), "units": "model_units", "geometry_preflight": False}
    plan["plan_id"] = fingerprint(plan)
    return plan


def validate_plan(plan, confirmed=False):
    if confirmed is not True:
        raise MeshError("explicit confirmation required for this plan")
    if type(plan) is not dict or plan.get("plan_id") != fingerprint(plan):
        raise MeshError("plan has been modified")
    current = make_plan(**{k: plan[k] for k in ("input_path", "output_path", "pcb_component_name", "chips", "line_ids", "stage", "parameters", "reuse_chip_mesh", "replace_pcb_mesh", "pad_component_names", "allow_face_pending")})
    if current != plan:
        raise MeshError("input or code changed; create a new plan")
    return current


def native_values(plan):
    return {"board": plan.get("pcb_component_name", ""), "components": plan.get("component_names", []),
            "chips": [[r["direction"], r["component_name"], r["package"], r["solder_height"], r["solder_layers"]]
                      for r in plan.get("chips", [])], "stage": plan.get("stage", "all"),
            "lines": plan.get("line_ids", []), "params": plan.get("parameters", DEFAULTS),
            "reuse_chip_mesh": plan.get("reuse_chip_mesh", False),
            "replace_pcb_mesh": plan.get("replace_pcb_mesh", False), "pad_components": plan.get("pad_component_names", []),
            "allow_face_pending": plan.get("allow_face_pending", False)}
