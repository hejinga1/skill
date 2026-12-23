"""Isolated 3Bar workflow with plan -> native inspection -> confirmed build/export."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import copy
import json
import math
import re
import shutil
from typing import Any, Callable

from .catalog import bundle_path, check_bundle
from .naming import recommend_components


class WorkflowError(ValueError):
    pass


DEFAULT_PARAMETERS = {"rod_mode": "跨距", "rod_distance": 140, "rod_diameter": 6,
                      "load_type": "加载位移", "load_value": 8, "calculation_time": 10,
                      "mass_scale": 1.6e-5, "mass_scaling_frequency": 1, "output_field_interval": 0.1,
                      "output_history_interval": 0.01,
                      "cohesive_criterion": "QUADS",
                      "cohesive_normal_stress": 50,
                      "cohesive_shear_stress_1": 60,
                      "cohesive_shear_stress_2": 60,
                      "cohesive_mixed_mode": "BK",
                      "cohesive_fracture_energy": None,
                      "cohesive_power": 2.0,
                      "cohesive_normal_fracture_energy": 0.1,
                      "cohesive_shear_fracture_energy_1": 0.15,
                      "cohesive_shear_fracture_energy_2": 0.15,
                      "preserve_existing_materials": False,
                      "export_directions": ["FRONT", "BACK"],
                      "output_stress_strain": True}
COHESIVE_MIXED_FIELDS = ("cohesive_power", "cohesive_normal_fracture_energy",
                         "cohesive_shear_fracture_energy_1", "cohesive_shear_fracture_energy_2")
CHECK_NAMES = ("mesh", "material", "connect", "rod", "load", "output", "template")


def file_sha256(path: Path) -> str:
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _token(data: dict) -> str:
    return sha256(json.dumps({k: v for k, v in data.items() if k != "plan_id"}, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _require_positive_finite(value: Any, field: str) -> None:
    if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
        raise WorkflowError(f"{field} must be positive and finite")


def _parameters(values: dict | None) -> dict:
    received = {} if values is None else values
    if not isinstance(received, dict):
        raise WorkflowError("parameters must be an object")
    unknown = set(received) - set(DEFAULT_PARAMETERS)
    if unknown:
        raise WorkflowError("unknown case parameters: " + ", ".join(sorted(unknown)))
    result = {**DEFAULT_PARAMETERS, **received}
    for field in ("preserve_existing_materials", "output_stress_strain"):
        if type(result[field]) is not bool:
            raise WorkflowError(f"{field} must be a boolean")
    directions = result["export_directions"]
    if (not isinstance(directions, list) or not directions
            or any(item not in ("FRONT", "BACK") for item in directions)
            or len(set(directions)) != len(directions)):
        raise WorkflowError("export_directions must be a nonempty list of unique FRONT/BACK values")
    result["export_directions"] = list(directions)
    for field, choices in (("rod_mode", ("跨距", "边距")),
                           ("load_type", ("加载位移", "加载力")),
                           ("cohesive_criterion", ("MAXS", "QUADS")),
                           ("cohesive_mixed_mode", ("NONE", "BK", "POWER LAW"))):
        if result[field] not in choices:
            raise WorkflowError(f"invalid {field}")
    always_positive = (
        "rod_distance", "rod_diameter", "load_value", "calculation_time",
        "mass_scale", "mass_scaling_frequency", "output_field_interval",
        "output_history_interval", "cohesive_normal_stress",
        "cohesive_shear_stress_1", "cohesive_shear_stress_2",
    )
    for field in always_positive:
        _require_positive_finite(result[field], field)
    if type(result['mass_scaling_frequency']) is not int:
        raise WorkflowError('mass_scaling_frequency must be a positive integer')
    if result["cohesive_mixed_mode"] == "NONE":
        if "cohesive_fracture_energy" not in received or received["cohesive_fracture_energy"] is None:
            raise WorkflowError("cohesive_fracture_energy is required when cohesive_mixed_mode is NONE")
        _require_positive_finite(result["cohesive_fracture_energy"], "cohesive_fracture_energy")
        for field in COHESIVE_MIXED_FIELDS:
            if field in received and received[field] is not None:
                raise WorkflowError(f"{field} is only allowed when cohesive_mixed_mode is BK or POWER LAW")
            result[field] = None
    else:
        if "cohesive_fracture_energy" in received and received["cohesive_fracture_energy"] is not None:
            raise WorkflowError("cohesive_fracture_energy cannot be set when cohesive_mixed_mode is BK or POWER LAW")
        result["cohesive_fracture_energy"] = None
        for field in COHESIVE_MIXED_FIELDS:
            if result[field] is None:
                raise WorkflowError(f"{field} is required when cohesive_mixed_mode is {result['cohesive_mixed_mode']}")
            _require_positive_finite(result[field], field)
    return result


def _component_name(value, *, optional=False):
    if not isinstance(value, str) or (not optional and not value.strip()):
        raise WorkflowError("component name must be a nonempty string")
    if any(c in value for c in "\r\n\x00\x1f="):
        raise WorkflowError("component name contains a protocol delimiter")
    return value.strip()


def _selected(values, name):
    if values is None:
        return None
    if not isinstance(values, list) or any(not isinstance(item, str) or not item.strip() for item in values):
        raise WorkflowError(f"{name} must be a list of component names")
    result = [_component_name(item) for item in values]
    if len(set(result)) != len(result):
        raise WorkflowError(f"duplicate {name}")
    return result


def _cohesive_pairs(values, *, metal: str, plastic: str, rename_plastic_to: str = "") -> list[list[str]] | None:
    if values is None:
        return None
    if not isinstance(values, list) or not values:
        raise WorkflowError("cohesive_pairs must be a nonempty list of [component_a, component_b] pairs")
    pairs: list[list[str]] = []
    seen: set[frozenset[str]] = set()
    primary = frozenset((metal.casefold(), plastic.casefold()))
    for item in values:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise WorkflowError("each cohesive pair must contain exactly two component names")
        first = _component_name(item[0])
        second = _component_name(item[1])
        if first.casefold() == second.casefold():
            raise WorkflowError("cohesive pair components must be distinct")
        key = frozenset((first.casefold(), second.casefold()))
        if key in seen:
            raise WorkflowError("duplicate cohesive pair")
        seen.add(key)
        if rename_plastic_to:
            for member in (first, second):
                if member.casefold() != plastic.casefold() and member.casefold() == rename_plastic_to.casefold():
                    raise WorkflowError("rename_plastic_to collides with a cohesive_pairs component")
        pairs.append([first, second])
    if primary not in seen:
        raise WorkflowError("cohesive_pairs must include the primary metal/plastic component pair")
    return pairs


def _effective_cohesive_pairs(plan: dict) -> list[list[str]]:
    pairs = plan.get("cohesive_pairs")
    if pairs:
        return [list(pair) for pair in pairs]
    return [[plan["metal_component"], plan["plastic_component"]]]


def _cohesive_components(plan: dict) -> set[str]:
    return {member for pair in _effective_cohesive_pairs(plan) for member in pair}


def _step_component_names(entries) -> set[str]:
    if not isinstance(entries, list) or not entries:
        raise WorkflowError("STEP inspection requires a complete component list; inspect again")
    names = []
    for row in entries:
        name = row.get("name") if isinstance(row, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise WorkflowError("STEP inspection contains an invalid component name")
        names.append(name)
    if len(names) != len(set(names)):
        raise WorkflowError("STEP inspection contains duplicate component names")
    return set(names)


def _relocate_inp(path: Path, base: str, target: Path) -> Path:
    prefix = base + "_3bar_"
    name = base + "_" + path.stem[len(prefix):] + path.suffix if path.stem.startswith(prefix) else path.name
    destination = target / name
    if destination == path:
        return path
    if destination.exists() or destination.is_symlink():
        raise WorkflowError("final INP path already exists: " + str(destination))
    shutil.move(str(path), str(destination))
    return destination


def _prune_empty_dirs(start: Path, stop: Path) -> None:
    stop = stop.resolve()
    current = start
    while True:
        try:
            inside = current.resolve() != stop and current.resolve().is_relative_to(stop)
        except OSError:
            return
        if not inside:
            return
        try:
            current.rmdir()
        except OSError:
            return
        current = current.parent


def _is_legacy_export_dir(path: Path, stem: str) -> bool:
    if path.is_symlink() or not path.is_dir():
        return False
    children = list(path.iterdir())
    if not children:
        return True
    expected = path / (stem + "_3bar")
    if len(children) != 1 or children[0] != expected or expected.is_symlink() or not expected.is_dir():
        return False
    for entry in expected.iterdir():
        if entry.is_symlink() or not entry.is_file() or entry.suffix.lower() != ".inp":
            return False
        if not entry.name.startswith((stem + "_3bar_FRONT_", stem + "_3bar_BACK_")):
            return False
    return True


def _is_replaceable_output(target: Path, stem: str) -> bool:
    if target.is_symlink():
        return False
    if not target.exists():
        return True
    if not target.is_dir():
        return False
    fixed = {stem + ".hm", stem + "_3bar.hm", "input_" + stem + ".hm",
             "unmerged.hm", "classified.hm"}
    inp_prefixes = (stem + "_FRONT_", stem + "_BACK_",
                    stem + "_3bar_FRONT_", stem + "_3bar_BACK_")
    for entry in target.iterdir():
        if entry.is_symlink():
            return False
        if entry.is_dir():
            if entry.name != "3bar" or not _is_legacy_export_dir(entry, stem):
                return False
            continue
        if not entry.is_file():
            return False
        if entry.name in fixed:
            continue
        if entry.suffix.lower() == ".inp" and entry.name.startswith(inp_prefixes):
            continue
        return False
    return True


def _reset_output_dir(target: Path, stem: str) -> None:
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise WorkflowError("output path is not a replaceable directory")
    if not target.exists():
        return
    if not _is_replaceable_output(target, stem):
        raise WorkflowError("output directory contains unrelated files; refusing to overwrite")
    shutil.rmtree(target)


def _keep_only_outputs(target: Path, names: set[str]) -> None:
    for entry in list(target.iterdir()):
        if entry.name in names:
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()


_SHORT_HM_NAME = re.compile(r"^(.+)-(\d{2})\.hm$", re.IGNORECASE)


def _is_short_hm_name(path: Path) -> bool:
    return bool(_SHORT_HM_NAME.fullmatch(path.name))


def _is_staged_output(target: Path, source: Path) -> bool:
    pattern = re.compile(rf"^{re.escape(source.stem)}_(FRONT|BACK)_.*\.inp$", re.IGNORECASE)
    for entry in target.iterdir():
        if entry == source:
            continue
        if entry.is_symlink():
            return False
        if entry.is_file() and pattern.match(entry.name):
            continue
        return False
    return True


def _validate_staged_diagnostics(config: dict, target: Path) -> None:
    raw = config.get("diagnostics_dir")
    if not raw:
        return
    diagnostics = Path(raw).expanduser()
    if not diagnostics.is_absolute():
        diagnostics = Path(config.get("_config_dir", Path.cwd())) / diagnostics
    diagnostics = diagnostics.resolve()
    if diagnostics == target or diagnostics.is_relative_to(target):
        raise WorkflowError("diagnostics_dir must be outside the staged HM output directory")


def _stage_previous_inps(target: Path, source: Path, work_dir: Path) -> list[str]:
    pattern = re.compile(rf"^{re.escape(source.stem)}_(FRONT|BACK)_.*\.inp$", re.IGNORECASE)
    backup = work_dir / "previous-inps"
    moved = []
    for entry in list(target.iterdir()):
        if entry.name == source.name or entry.is_symlink() or not entry.is_file():
            continue
        if not pattern.match(entry.name):
            continue
        backup.mkdir(exist_ok=True)
        shutil.move(str(entry), str(backup / entry.name))
        moved.append(str(entry))
    return moved


def _staged_inp_name(path: Path, source: Path, parameters: dict) -> str:
    directions = [direction for direction in ("FRONT", "BACK") if "_" + direction + "_" in path.stem.upper()]
    if len(directions) != 1:
        raise WorkflowError("export filename does not identify one direction")
    unit = "mm" if parameters["load_type"] == "加载位移" else "N"
    return f"{source.stem}_{directions[0]}_{parameters['load_value']}{unit}.inp"


def _relocate_staged_inp(path: Path, source: Path, target: Path, parameters: dict) -> Path:
    destination = target / _staged_inp_name(path, source, parameters)
    if destination == path:
        return path
    if destination.exists() or destination.is_symlink():
        raise WorkflowError("final INP path already exists: " + str(destination))
    shutil.move(str(path), str(destination))
    return destination


def _keep_staged_outputs(target: Path, source: Path, inp_paths: list[Path]) -> None:
    keep = {source.name, *(path.name for path in inp_paths)}
    pattern = re.compile(rf"^{re.escape(source.stem)}_(FRONT|BACK)_.*\.inp$", re.IGNORECASE)
    for entry in list(target.iterdir()):
        if entry.name in keep:
            continue
        if entry.is_symlink():
            if pattern.match(entry.name):
                raise WorkflowError("refusing to replace symlinked INP: " + str(entry))
            continue
        if entry.is_file() and pattern.match(entry.name):
            entry.unlink()


def _solid_ids(value):
    if not isinstance(value, list) or not value:
        raise WorkflowError("merge solid IDs are missing")
    if any(type(item) not in (str, int) or not str(item).isdigit() or int(item) <= 0 for item in value):
        raise WorkflowError("invalid merge solid IDs")
    ids = sorted(int(item) for item in value)
    if len(set(ids)) != len(ids):
        raise WorkflowError("duplicate merge solid IDs")
    return ids


def _hints(entries: list[dict], native: dict) -> dict:
    """Keyword hints for human review only.

    The driver classifies against real HyperMesh entities and honours explicit
    overrides, so its candidate groups win when reported; local name matching is
    only a fallback. Neither source authorizes a model change.
    """
    hints = recommend_components(entries)
    reported = {key: native.get(key) for key in
                ("metal_candidates", "plastic_candidates", "other_candidates")}
    for key, value in reported.items():
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            hints[key] = list(value)
    return hints


class ThreeBar:
    def __init__(self, *, config: dict | None = None, executor: Callable | None = None):
        if config is None:
            from .runtime import load_config
            config = load_config()
        self.config = config
        self.executor = executor

    def _native(self, action: str, params: dict) -> dict:
        if self.executor is not None:
            return self.executor(action, params)
        from .runtime import run_action
        return run_action(action, params, self.config)

    def prepare(self, input_path: str, *, metal_component: str, plastic_component: str,
                output_dir: str | None = None, parameters: dict | None = None, participate: list[str] | None = None,
                exclude: list[str] | None = None, rename_plastic_to: str | None = None,
                staged_hm: bool = False, cohesive_pairs: list[list[str]] | None = None) -> dict:
        source = Path(input_path).expanduser().resolve(strict=True)
        if not source.is_file() or not source.stat().st_size or source.suffix.lower() not in (".hm", ".stp", ".step"):
            raise WorkflowError("input must be a nonempty HM/STEP file")
        if type(staged_hm) is not bool:
            raise WorkflowError("staged_hm must be a boolean")
        if staged_hm and source.suffix.lower() != ".hm":
            raise WorkflowError("staged_hm mode requires the first-step HM output")
        if staged_hm and not _is_short_hm_name(source):
            raise WorkflowError("staged HM filename must use the short <name>-<NN>.hm form")
        metal = _component_name(metal_component)
        plastic = _component_name(plastic_component)
        rename = _component_name("" if rename_plastic_to is None else rename_plastic_to, optional=True)
        if metal.casefold() == plastic.casefold() or (rename and rename.casefold() == metal.casefold()):
            raise WorkflowError("distinct metal/plastic component names required")
        pairs = _cohesive_pairs(cohesive_pairs, metal=metal, plastic=plastic, rename_plastic_to=rename)
        if staged_hm:
            target = source.parent if output_dir is None else Path(output_dir).expanduser().resolve()
            if target != source.parent:
                raise WorkflowError("staged HM output directory must be the input HM directory")
            if not _is_staged_output(target, source):
                raise WorkflowError("staged HM directory contains unrelated files")
            _validate_staged_diagnostics(self.config, target)
        else:
            target = (source.parent / (source.stem + "_3bar")) if output_dir is None else Path(output_dir).expanduser().resolve()
            if target.is_symlink() or (target.exists() and not _is_replaceable_output(target, source.stem)):
                raise WorkflowError("output directory exists with unrelated contents")
        if target.is_symlink() or not target.parent.is_dir() or target.parent.is_symlink():
            raise WorkflowError("output parent must exist and not be a symlink")
        if not staged_hm and (source.is_relative_to(target) or target == source.parent or target == source):
            raise WorkflowError("output location overlaps input")
        include = _selected(participate, "participate")
        excluded = _selected(exclude, "exclude")
        if include is not None and excluded is not None and set(include) & set(excluded):
            raise WorkflowError("participate and exclude conflict")
        if pairs is not None:
            pair_members = {member for pair in pairs for member in pair}
            if include is not None and not (pair_members <= set(include)):
                raise WorkflowError("cohesive_pairs components must participate")
            if excluded is not None and (pair_members & set(excluded)):
                raise WorkflowError("cohesive_pairs components cannot be excluded")
        case = _parameters(parameters)
        plan = {"input_path": str(source), "source_sha256": file_sha256(source), "output_dir": str(target),
                "metal_component": metal, "plastic_component": plastic, "cohesive_pairs": pairs,
                "parameters": case,
                "participate": include, "exclude": excluded, "rename_plastic_to": rename,
                "staged_hm": staged_hm,
                "source_components_verified": False, "status": "requires_inspection", "requires_confirmation": True,
                "inspection": None}
        plan["plan_id"] = _token(plan)
        return plan

    def _validate_plan(self, plan: dict, *, expected_status: str) -> tuple[Path, Path]:
        fields = {"plan_id", "input_path", "source_sha256", "output_dir", "metal_component",
                  "plastic_component", "cohesive_pairs", "parameters", "participate", "exclude",
                  "rename_plastic_to", "staged_hm", "source_components_verified", "status",
                  "requires_confirmation", "inspection"}
        if not isinstance(plan, dict) or set(plan) != fields or plan.get("plan_id") != _token(plan):
            raise WorkflowError("plan changed or invalid")
        if _parameters(plan["parameters"]) != plan["parameters"]:
            raise WorkflowError("plan parameters must be complete and valid")
        for key in ("metal_component", "plastic_component", "rename_plastic_to"):
            if _component_name(plan[key], optional=key == "rename_plastic_to") != plan[key]:
                raise WorkflowError("plan component names must be canonical")
        if plan["metal_component"].casefold() == plan["plastic_component"].casefold() or (plan["rename_plastic_to"] and plan["rename_plastic_to"].casefold() == plan["metal_component"].casefold()):
            raise WorkflowError("distinct metal/plastic component names required")
        if _cohesive_pairs(plan["cohesive_pairs"], metal=plan["metal_component"],
                           plastic=plan["plastic_component"],
                           rename_plastic_to=plan["rename_plastic_to"]) != plan["cohesive_pairs"]:
            raise WorkflowError("invalid cohesive_pairs")
        for key in ("participate", "exclude"):
            if _selected(plan[key], key) != plan[key]:
                raise WorkflowError("invalid component selection")
        if plan["participate"] is not None and plan["exclude"] is not None and set(plan["participate"]) & set(plan["exclude"]):
            raise WorkflowError("participate and exclude conflict")
        if plan["cohesive_pairs"] is not None:
            pair_members = _cohesive_components(plan)
            if plan["participate"] is not None and not (pair_members <= set(plan["participate"])):
                raise WorkflowError("cohesive_pairs components must participate")
            if plan["exclude"] is not None and (pair_members & set(plan["exclude"])):
                raise WorkflowError("cohesive_pairs components cannot be excluded")
        if plan.get("status") != expected_status or plan["requires_confirmation"] is not True:
            raise WorkflowError("component selection or plan status invalid")
        if type(plan["source_components_verified"]) is not bool:
            raise WorkflowError("invalid inspection flag")
        if type(plan["staged_hm"]) is not bool:
            raise WorkflowError("invalid staged HM flag")
        for key in ("input_path", "output_dir"):
            if not isinstance(plan[key], str) or not plan[key] or any(c in plan[key] for c in "\r\n\x00="):
                raise WorkflowError("invalid model/output path")
        source = Path(plan["input_path"])
        target = Path(plan["output_dir"])
        if not source.is_absolute() or not target.is_absolute() or not source.is_file() or source.suffix.lower() not in {".hm", ".stp", ".step"}:
            raise WorkflowError("invalid source or output location")
        if target.is_symlink() or not target.parent.is_dir() or target.parent.is_symlink():
            raise WorkflowError("invalid output parent or symlink")
        if plan["staged_hm"]:
            if source.suffix.lower() != ".hm" or not _is_short_hm_name(source) or target.resolve() != source.parent.resolve():
                raise WorkflowError("invalid staged HM location or filename")
            if not _is_staged_output(target, source):
                raise WorkflowError("staged HM directory contains unrelated files")
            _validate_staged_diagnostics(self.config, target)
        else:
            if source.resolve().is_relative_to(target.resolve()) or target.resolve() == source.parent.resolve():
                raise WorkflowError("output location overlaps input")
            if source.suffix.lower() == ".hm" and target.exists() and not _is_replaceable_output(target, source.stem):
                raise WorkflowError("output directory exists with unrelated contents")
        if file_sha256(source) != plan["source_sha256"]:
            raise WorkflowError("source changed since plan")
        return source, target

    def inspect(self, plan: dict) -> dict:
        source, target = self._validate_plan(plan, expected_status="requires_inspection")
        if self.executor is None:
            from .runtime import ensure_runtime
            ensure_runtime(self.config)
        if source.suffix.lower() != ".hm":
            _reset_output_dir(target, source.stem)
            target.mkdir(exist_ok=False)
            staging = target / "unmerged.hm"
            result = self._native("import_step", {"step_path": str(source), "hm_path": str(staging), "merge": False})
            if result.get("status") != "ok" or not staging.is_file() or not staging.stat().st_size:
                raise WorkflowError("STEP import for classification failed; preserve output for diagnosis")
            entries = result.get("components")
            _step_component_names(entries)
            updated = {k: v for k, v in plan.items() if k != "plan_id"}
            updated["status"] = "requires_selection"
            updated["inspection"] = {"components": entries, **_hints(entries, result),
                                     "hm_path": str(staging), "hm_sha256": file_sha256(staging), "diagnostics_dir": result.get("diagnostics_dir")}
            updated["plan_id"] = _token(updated)
            return updated
        result = self._native("inspect", {"hm_path": str(source)})
        if result.get("status") != "ok":
            raise WorkflowError("native inspect failed: " + str(result.get("error", "unknown")))
        entries = result.get("components", [])
        names = [row.get("name", "") for row in entries if isinstance(row, dict)]
        if not names or any(not n for n in names) or len(names) != len(set(names)):
            raise WorkflowError("inspect returned no unique components")
        updated = {k: v for k, v in plan.items() if k != "plan_id"}
        updated["inspection"] = {"components": entries, **_hints(entries, result),
                                 "source_sha256": plan["source_sha256"], "diagnostics_dir": result.get("diagnostics_dir")}
        if _cohesive_components(plan) <= set(names):
            updated["source_components_verified"] = True
            updated["status"] = "ready_to_confirm"
        else:
            updated["status"] = "requires_selection"
        updated["plan_id"] = _token(updated)
        return updated

    def classify_step(self, plan: dict, *, metal_components: list[str], plastic_components: list[str],
                      confirmed: bool = False) -> dict:
        if confirmed is not True:
            raise WorkflowError("explicit confirmation required for STEP classification")
        plan = copy.deepcopy(plan)
        source, target = self._validate_plan(plan, expected_status="requires_selection")
        if source.suffix.lower() not in (".step", ".stp"):
            raise WorkflowError("STEP source required")
        inspection = plan.get("inspection") or {}
        staged = target / "unmerged.hm"
        if not staged.is_file() or file_sha256(staged) != inspection.get("hm_sha256"):
            raise WorkflowError("STEP inspection HM changed")
        metals = _selected(metal_components, "metal_components")
        plastics = _selected(plastic_components, "plastic_components")
        if not metals or not plastics or set(metals) & set(plastics):
            raise WorkflowError("distinct nonempty metal/plastic classification required")
        # Keyword groups are hints; only the actual imported inventory limits selection.
        allowed = _step_component_names(inspection.get("components"))
        if not set(metals + plastics) <= allowed:
            raise WorkflowError("classification component not present in imported model")
        for name, selected in ((plan["metal_component"], metals), (plan["plastic_component"], plastics)):
            if name in allowed and name not in selected:
                raise WorkflowError("classification target collides with an unselected or opposite-role component")
        inventory = {row["name"]: row for row in inspection["components"]}
        expected_counts = {}
        for role, selected in (("metal", metals), ("plastic", plastics)):
            counts = [inventory[name].get("solids") for name in selected]
            if any(type(count) is not int or count <= 0 for count in counts):
                raise WorkflowError("STEP inspection requires actual positive solid counts; inspect again")
            expected_counts[role] = sum(counts)
        merged = target / "classified.hm"
        if merged.exists() or merged.is_symlink():
            raise WorkflowError("classification output already exists")
        result = self._native("import_step", {"step_path": str(source), "hm_path": str(merged),
                                               "merge": True, "metal_components": metals, "plastic_components": plastics,
                                               "metal_component_name": plan["metal_component"],
                                               "plastic_component_name": plan["plastic_component"]})
        if result.get("status") != "ok" or result.get("merge_verified") not in ("1", True) or not merged.is_file() or merged.is_symlink() or not merged.stat().st_size:
            raise WorkflowError("STEP classification merge failed; preserve output for diagnosis: " + str(result.get("diagnostics_dir", "")))
        merged_ids = {}
        for role in ("metal", "plastic"):
            merged_ids[role] = _solid_ids(result.get(role + "_solid_ids"))
            if len(merged_ids[role]) != expected_counts[role] or str(result.get(role + "_solid_count")) != str(expected_counts[role]):
                raise WorkflowError("STEP merge solid count differs from confirmed selection")
        if set(merged_ids["metal"]) & set(merged_ids["plastic"]):
            raise WorkflowError("STEP merge solid roles overlap")
        checked = self._native("inspect", {"hm_path": str(merged)})
        entries = checked.get("components", []) if checked.get("status") == "ok" else []
        names = _step_component_names(entries)
        if plan["metal_component"] not in names or plan["plastic_component"] not in names:
            raise WorkflowError("classified HM missing required component")
        reloaded = {row["name"]: row for row in entries}
        for role in ("metal", "plastic"):
            row = reloaded[plan[role + "_component"]]
            if _solid_ids(row.get("solid_ids")) != merged_ids[role] or row.get("solids") != expected_counts[role]:
                raise WorkflowError("reloaded STEP merge solid IDs/counts differ from confirmed selection")
        if file_sha256(source) != plan["source_sha256"]:
            raise WorkflowError("STEP source changed during classification")
        updated = {k: v for k, v in plan.items() if k != "plan_id"}
        updated["status"] = "requires_external_meshing"
        updated["source_components_verified"] = True
        updated["inspection"] = {"components": checked["components"], "hm_path": str(merged),
                                 "hm_sha256": file_sha256(merged), "source_sha256": plan["source_sha256"],
                                 "metal_components": metals, "plastic_components": plastics,
                                  "diagnostics_dir": checked.get("diagnostics_dir"),
                                  "merge_diagnostics_dir": result.get("diagnostics_dir"),
                                 "next_action": "external_meshing_then_reprepare"}
        updated["plan_id"] = _token(updated)
        return updated

    def execute(self, plan: dict, *, confirmed: bool = False) -> dict:
        if confirmed is not True:
            raise WorkflowError("explicit confirmation required after inspection")
        if not isinstance(plan, dict):
            raise WorkflowError("plan changed or invalid")
        plan = copy.deepcopy(plan)
        if plan.get("status") == "requires_external_meshing":
            source, target = self._validate_plan(plan, expected_status="requires_external_meshing")
            inspected = plan.get("inspection") or {}
            return {"status": "blocked", "reason": "external_meshing_required",
                    "check_passed": False, "hm_path": inspected.get("hm_path"),
                    "inp_files": [], "output_dir": str(target),
                    "next_action": "run_external_meshing_then_reprepare",
                    "details": {"message": "STEP classification is complete; mesh non-rod components with an upstream meshing skill, then prepare a new plan from the meshed HM."}}
        if plan.get("status") == "requires_inspection":
            raise WorkflowError("inspect source components before execution")
        source, target = self._validate_plan(plan, expected_status="ready_to_confirm")
        if source.suffix.lower() != ".hm":
            inspected = plan.get("inspection") or {}
            return {"status": "blocked", "reason": "external_meshing_required",
                    "check_passed": False, "hm_path": inspected.get("hm_path"),
                    "inp_files": [], "output_dir": str(target),
                    "next_action": "run_external_meshing_then_reprepare",
                    "details": {"message": "ThreeBar does not mesh non-rod components; use an upstream meshing skill and prepare a new plan from the meshed HM."}}
        if plan.get("source_components_verified") is not True:
            raise WorkflowError("selected component not verified")
        inspection = plan.get("inspection")
        names = [row.get("name") for row in inspection.get("components", [])] if isinstance(inspection, dict) else []
        required_cohesive = _cohesive_components(plan)
        if not (required_cohesive <= set(names)):
            raise WorkflowError("component selection does not match inspection")
        if plan.get("participate") is not None and not set(plan["participate"]) <= set(names):
            raise WorkflowError("participate contains component not found in inspected model")
        if plan.get("exclude") is not None and not set(plan["exclude"]) <= set(names):
            raise WorkflowError("exclude contains component not found in inspected model")
        if plan.get("participate") is not None and not (required_cohesive <= set(plan["participate"])):
            raise WorkflowError("metal/plastic and cohesive_pairs components must participate")
        if plan.get("exclude") and (required_cohesive & set(plan["exclude"])):
            raise WorkflowError("metal/plastic and cohesive_pairs components cannot be excluded")
        staged_mode = plan["staged_hm"]
        work_dir = None
        previous_inps = []
        if staged_mode:
            staged_source = source
            from .runtime import create_workspace
            work_dir = create_workspace(self.config)
            staged = work_dir / "input.hm"
            expected_hm_parent = work_dir
            previous_inps = _stage_previous_inps(target, source, work_dir)
        else:
            if source.suffix.lower() != ".hm":
                inspected = plan.get("inspection") or {}
                staged_source = target / "classified.hm"
                if not target.is_dir() or not staged_source.is_file() or file_sha256(staged_source) != inspected.get("hm_sha256"):
                    raise WorkflowError("classified STEP HM changed or missing")
                if set(p.name for p in target.iterdir()) != {"unmerged.hm", "classified.hm"}:
                    raise WorkflowError("unexpected files in STEP output directory")
            else:
                staged_source = source
            if self.executor is None:
                from .runtime import ensure_runtime
                ensure_runtime(self.config)
            # Private directory is reserved exclusively; a same-task rerun replaces prior artifacts.
            if source.suffix.lower() == ".hm":
                _reset_output_dir(target, source.stem)
                target.mkdir(exist_ok=False)
            staged = target / (source.stem + ".hm")
            expected_hm_parent = target
        shutil.copy2(staged_source, staged)
        if file_sha256(staged) != file_sha256(staged_source) or file_sha256(source) != plan["source_sha256"]:
            raise WorkflowError("source changed during staging")
        case_parameters = _parameters(plan["parameters"])
        cohesive_payload = (
            {"cohesive_pair_masters": [pair[0] for pair in plan["cohesive_pairs"]],
             "cohesive_pair_slaves": [pair[1] for pair in plan["cohesive_pairs"]]}
            if plan["cohesive_pairs"] is not None else {}
        )
        result = self._native("build_case", {**case_parameters, "hm_path": str(staged), "metal_component": plan["metal_component"],
                                              "plastic_component": plan["plastic_component"],
                                              **cohesive_payload,
                                              **({"participate": plan["participate"]} if plan["participate"] is not None else {}),
                                              **({"exclude": plan["exclude"]} if plan["exclude"] is not None else {}),
                                              **({"rename_plastic_to": plan["rename_plastic_to"]} if plan["rename_plastic_to"] else {})})
        hm = Path(result.get("copy_path", "")) if result.get("copy_path") else None
        detail = result.get("check_details", [])
        checks = {name: next((item for item in detail if isinstance(item, str) and item.startswith(name + "=OK")), None)
                  for name in CHECK_NAMES}
        verified = (result.get("status") == "ok" and result.get("check_passed") in ("1", True)
                    and all(checks.values()) and hm is not None and hm.is_file() and hm.stat().st_size > 0
                    and not hm.is_symlink() and hm.resolve().parent == expected_hm_parent.resolve() and not result.get("undeleted_components"))
        if not verified:
            return {"status": "failed", "check_passed": False, "hm_path": str(hm) if hm else None,
                    "inp_files": [], "details": result,
                    **({"recovery_dir": str(work_dir), "previous_inps": previous_inps} if staged_mode else {})}
        if file_sha256(source) != plan["source_sha256"]:
            raise WorkflowError("source changed during build")
        exported = self._native("export_inp", {**case_parameters, "copy_path": str(hm), "metal_component": plan["metal_component"],
                                               "plastic_component": plan["plastic_component"],
                                               **cohesive_payload,
                                               **({"participate": plan["participate"]} if plan["participate"] is not None else {})})
        paths = [Path(f) for f in exported.get("inp_files", [])]
        expected_directions = set(case_parameters["export_directions"])
        directions = {direction for path in paths for direction in ("FRONT", "BACK") if "_" + direction + "_" in path.stem.upper()}
        valid_paths = (len(paths) == len(expected_directions)
                       and len({p.resolve() for p in paths}) == len(expected_directions)
                       and directions == expected_directions
                       and all(p.is_file() and not p.is_symlink() and p.stat().st_size > 0 and p.suffix.lower() == ".inp"
                               for p in paths))
        if exported.get("status") != "ok" or not valid_paths:
            return {"status": "failed", "check_passed": True, "hm_path": str(hm),
                    "inp_files": [str(p) for p in paths if p.is_file()], "details": exported,
                    **({"recovery_dir": str(work_dir), "previous_inps": previous_inps} if staged_mode else {})}
        from .inp import InpError, validate_export
        effective_pairs = _effective_cohesive_pairs(plan)
        if plan["rename_plastic_to"]:
            effective_pairs = [
                [plan["rename_plastic_to"] if member == plan["plastic_component"] else member for member in pair]
                for pair in effective_pairs
            ]
        inp_validation = {}
        try:
            for path in paths:
                markers = [direction for direction in ('FRONT','BACK') if '_'+direction+'_' in path.stem.upper()]
                if len(markers) != 1:
                    raise InpError('Export filename does not identify one direction')
                inp_validation[str(path)] = validate_export(
                    path, case_parameters, markers[0], cohesive_pairs=effective_pairs
                )
        except (InpError,OSError,UnicodeError) as exc:
            return {'status':'failed','check_passed':True,'hm_path':str(hm),'inp_files':[str(p) for p in paths],
                    'details':{'build':result,'export':exported,'inp_validation_error':str(exc)},
                    **({'recovery_dir':str(work_dir),'previous_inps':previous_inps} if staged_mode else {})}
        if file_sha256(source) != plan["source_sha256"]:
            raise WorkflowError("source changed during export")
        if not hm.is_file() or not hm.stat().st_size:
            raise WorkflowError("export removed or emptied HM")
        relocated = []
        old_parents = set()
        for path in paths:
            old_parents.add(path.parent)
            if staged_mode:
                relocated.append(_relocate_staged_inp(path, source, target, case_parameters))
            else:
                relocated.append(_relocate_inp(path, source.stem, target))
        inp_validation = {str(new): inp_validation[str(old)] for old, new in zip(paths, relocated)}
        paths = relocated
        for parent in old_parents:
            _prune_empty_dirs(parent, target)
        exported = {**exported, "inp_files": [str(p) for p in paths]}
        if any(p.resolve().parent != target.resolve() for p in paths):
            raise WorkflowError("final INP is outside the output directory")
        if any(file_sha256(path) != inp_validation[str(path)]['sha256'] for path in paths):
            raise WorkflowError('INP changed after parameter validation')
        if staged_mode:
            _keep_staged_outputs(target, source, paths)
        else:
            _keep_only_outputs(target, {hm.name, *(path.name for path in paths)})
        diagnostics = []
        if work_dir is not None:
            diagnostics.append(str(work_dir))
        inspection = plan.get("inspection") or {}
        for key in ("diagnostics_dir", "merge_diagnostics_dir"):
            if inspection.get(key):
                diagnostics.append(inspection[key])
        for native_result in (result, exported):
            if native_result.get("diagnostics_dir"):
                diagnostics.append(native_result["diagnostics_dir"])
        cleaned_diagnostics = []
        if diagnostics:
            from .runtime import cleanup_diagnostics
            cleaned_diagnostics = cleanup_diagnostics(self.config, diagnostics)
        build_details = {key: value for key, value in result.items() if key != "diagnostics_dir"}
        export_details = {key: value for key, value in exported.items() if key != "diagnostics_dir"}
        if staged_mode:
            build_details.pop("copy_path", None)
            export_details.pop("export_dir", None)
        final_hm = source if staged_mode else hm
        return {"status": "passed", "check_passed": True, "hm_path": str(final_hm),
                "inp_files": [str(p) for p in paths], "checks": {key: True for key in CHECK_NAMES},
                "source_sha256": plan["source_sha256"], "hm_sha256": file_sha256(final_hm),
                "inp_sha256": {str(p): inp_validation[str(p)]['sha256'] for p in paths},
                "inp_validation": inp_validation, "solver_ready": False,
                "staged_hm": staged_mode, "built_hm_retained": not staged_mode,
                "diagnostics_cleaned": cleaned_diagnostics,
                "details": {"build": build_details, "export": export_details}}
