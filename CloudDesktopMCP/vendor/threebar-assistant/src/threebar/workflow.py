"""Isolated 3Bar workflow with plan -> native inspection -> confirmed build/export."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import copy
import json
import math
import shutil
from typing import Any, Callable

from .catalog import bundle_path, check_bundle
from .naming import recommend_components


class WorkflowError(ValueError):
    pass


DEFAULT_PARAMETERS = {"rod_mode": "跨距", "rod_distance": 140, "rod_diameter": 6,
                      "load_type": "加载位移", "load_value": 8, "calculation_time": 10,
                      "mass_scale": 1.6e-5, "mass_scaling_frequency": 1, "output_field_interval": 0.1,
                      "output_history_interval": 0.01}
CHECK_NAMES = ("mesh", "material", "connect", "rod", "load", "output", "template")


def file_sha256(path: Path) -> str:
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _token(data: dict) -> str:
    return sha256(json.dumps({k: v for k, v in data.items() if k != "plan_id"}, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _parameters(values: dict | None) -> dict:
    received = {} if values is None else values
    if not isinstance(received, dict):
        raise WorkflowError("parameters must be an object")
    unknown = set(received) - set(DEFAULT_PARAMETERS)
    if unknown:
        raise WorkflowError("unknown case parameters: " + ", ".join(sorted(unknown)))
    result = {**DEFAULT_PARAMETERS, **received}
    for field, choices in (("rod_mode", ("跨距", "边距")), ("load_type", ("加载位移", "加载力"))):
        if result[field] not in choices:
            raise WorkflowError(f"invalid {field}")
    for field in set(result) - {"rod_mode", "load_type"}:
        value = result[field]
        if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
            raise WorkflowError(f"{field} must be positive and finite")
    if type(result['mass_scaling_frequency']) is not int:
        raise WorkflowError('mass_scaling_frequency must be a positive integer')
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
                output_dir: str, parameters: dict | None = None, participate: list[str] | None = None,
                exclude: list[str] | None = None, rename_plastic_to: str | None = None) -> dict:
        source = Path(input_path).expanduser().resolve(strict=True)
        if not source.is_file() or not source.stat().st_size or source.suffix.lower() not in (".hm", ".stp", ".step"):
            raise WorkflowError("input must be a nonempty HM/STEP file")
        metal = _component_name(metal_component)
        plastic = _component_name(plastic_component)
        rename = _component_name("" if rename_plastic_to is None else rename_plastic_to, optional=True)
        if metal.casefold() == plastic.casefold() or (rename and rename.casefold() == metal.casefold()):
            raise WorkflowError("distinct metal/plastic component names required")
        target = Path(output_dir).expanduser().absolute()
        if target.exists() or target.is_symlink():
            raise WorkflowError("output directory already exists")
        if not target.parent.is_dir() or target.parent.is_symlink():
            raise WorkflowError("output parent must exist and not be a symlink")
        if source.is_relative_to(target) or target == source.parent or target == source:
            raise WorkflowError("output location overlaps input")
        include = _selected(participate, "participate")
        excluded = _selected(exclude, "exclude")
        if include is not None and excluded is not None and set(include) & set(excluded):
            raise WorkflowError("participate and exclude conflict")
        case = _parameters(parameters)
        plan = {"input_path": str(source), "source_sha256": file_sha256(source), "output_dir": str(target),
                "metal_component": metal, "plastic_component": plastic, "parameters": case,
                "participate": include, "exclude": excluded, "rename_plastic_to": rename,
                "source_components_verified": False, "status": "requires_inspection", "requires_confirmation": True,
                "inspection": None}
        plan["plan_id"] = _token(plan)
        return plan

    def _validate_plan(self, plan: dict, *, expected_status: str) -> tuple[Path, Path]:
        fields = {"plan_id", "input_path", "source_sha256", "output_dir", "metal_component",
                  "plastic_component", "parameters", "participate", "exclude", "rename_plastic_to",
                  "source_components_verified", "status", "requires_confirmation", "inspection"}
        if not isinstance(plan, dict) or set(plan) != fields or plan.get("plan_id") != _token(plan):
            raise WorkflowError("plan changed or invalid")
        if _parameters(plan["parameters"]) != plan["parameters"]:
            raise WorkflowError("plan parameters must be complete and valid")
        for key in ("metal_component", "plastic_component", "rename_plastic_to"):
            if _component_name(plan[key], optional=key == "rename_plastic_to") != plan[key]:
                raise WorkflowError("plan component names must be canonical")
        if plan["metal_component"].casefold() == plan["plastic_component"].casefold() or (plan["rename_plastic_to"] and plan["rename_plastic_to"].casefold() == plan["metal_component"].casefold()):
            raise WorkflowError("distinct metal/plastic component names required")
        for key in ("participate", "exclude"):
            if _selected(plan[key], key) != plan[key]:
                raise WorkflowError("invalid component selection")
        if plan["participate"] is not None and plan["exclude"] is not None and set(plan["participate"]) & set(plan["exclude"]):
            raise WorkflowError("participate and exclude conflict")
        if plan.get("status") != expected_status or plan["requires_confirmation"] is not True:
            raise WorkflowError("component selection or plan status invalid")
        if type(plan["source_components_verified"]) is not bool:
            raise WorkflowError("invalid inspection flag")
        for key in ("input_path", "output_dir"):
            if not isinstance(plan[key], str) or not plan[key] or any(c in plan[key] for c in "\r\n\x00="):
                raise WorkflowError("invalid model/output path")
        source = Path(plan["input_path"])
        target = Path(plan["output_dir"])
        if not source.is_absolute() or not target.is_absolute() or not source.is_file() or source.suffix.lower() not in {".hm", ".stp", ".step"}:
            raise WorkflowError("invalid source or output location")
        if target.is_symlink() or not target.parent.is_dir() or target.parent.is_symlink():
            raise WorkflowError("invalid output parent or symlink")
        if source.resolve().is_relative_to(target.resolve()) or target.resolve() == source.parent.resolve():
            raise WorkflowError("output location overlaps input")
        if file_sha256(source) != plan["source_sha256"]:
            raise WorkflowError("source changed since plan")
        if source.suffix.lower() == ".hm" and target.exists():
            raise WorkflowError("output directory exists")
        return source, target

    def inspect(self, plan: dict) -> dict:
        source, target = self._validate_plan(plan, expected_status="requires_inspection")
        if self.executor is None:
            from .runtime import ensure_runtime
            ensure_runtime(self.config)
        if source.suffix.lower() != ".hm":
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
        if plan["metal_component"] in names and plan["plastic_component"] in names:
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
        updated["status"] = "ready_to_confirm"
        updated["source_components_verified"] = True
        updated["inspection"] = {"components": checked["components"], "hm_path": str(merged),
                                 "hm_sha256": file_sha256(merged), "source_sha256": plan["source_sha256"],
                                 "metal_components": metals, "plastic_components": plastics,
                                  "diagnostics_dir": checked.get("diagnostics_dir"),
                                  "merge_diagnostics_dir": result.get("diagnostics_dir")}
        updated["plan_id"] = _token(updated)
        return updated

    def execute(self, plan: dict, *, confirmed: bool = False) -> dict:
        if confirmed is not True:
            raise WorkflowError("explicit confirmation required after inspection")
        if not isinstance(plan, dict):
            raise WorkflowError("plan changed or invalid")
        plan = copy.deepcopy(plan)
        if plan.get("status") == "requires_inspection":
            raise WorkflowError("inspect source components before execution")
        source, target = self._validate_plan(plan, expected_status="ready_to_confirm")
        if plan.get("source_components_verified") is not True:
            raise WorkflowError("selected component not verified")
        inspection = plan.get("inspection")
        names = [row.get("name") for row in inspection.get("components", [])] if isinstance(inspection, dict) else []
        if plan["metal_component"] not in names or plan["plastic_component"] not in names:
            raise WorkflowError("component selection does not match inspection")
        if plan.get("participate") is not None and not set(plan["participate"]) <= set(names):
            raise WorkflowError("participate contains component not found in inspected model")
        if plan.get("exclude") is not None and not set(plan["exclude"]) <= set(names):
            raise WorkflowError("exclude contains component not found in inspected model")
        if plan.get("participate") is not None and not {plan["metal_component"], plan["plastic_component"]} <= set(plan["participate"]):
            raise WorkflowError("metal/plastic components must participate")
        if plan.get("exclude") and {plan["metal_component"], plan["plastic_component"]} & set(plan["exclude"]):
            raise WorkflowError("metal/plastic components cannot be excluded")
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
        # Private directory is reserved exclusively; failures are retained for diagnosis.
        if source.suffix.lower() == ".hm":
            target.mkdir(exist_ok=False)
        staged = target / ("input_" + staged_source.name)
        shutil.copy2(staged_source, staged)
        if file_sha256(staged) != file_sha256(staged_source) or file_sha256(source) != plan["source_sha256"]:
            raise WorkflowError("source changed during staging")
        case_parameters = _parameters(plan["parameters"])
        result = self._native("build_case", {**case_parameters, "hm_path": str(staged), "metal_component": plan["metal_component"],
                                              "plastic_component": plan["plastic_component"],
                                              
                                              **({"participate": plan["participate"]} if plan["participate"] is not None else {}),
                                              **({"exclude": plan["exclude"]} if plan["exclude"] is not None else {}),
                                              **({"rename_plastic_to": plan["rename_plastic_to"]} if plan["rename_plastic_to"] else {})})
        hm = Path(result.get("copy_path", "")) if result.get("copy_path") else None
        detail = result.get("check_details", [])
        checks = {name: next((item for item in detail if isinstance(item, str) and item.startswith(name + "=OK")), None)
                  for name in CHECK_NAMES}
        verified = (result.get("status") == "ok" and result.get("check_passed") in ("1", True)
                    and all(checks.values()) and hm is not None and hm.is_file() and hm.stat().st_size > 0
                    and not hm.is_symlink() and hm.resolve().parent == target.resolve() and not result.get("undeleted_components"))
        if not verified:
            return {"status": "failed", "check_passed": False, "hm_path": str(hm) if hm else None,
                    "inp_files": [], "details": result}
        if file_sha256(source) != plan["source_sha256"]:
            raise WorkflowError("source changed during build")
        exported = self._native("export_inp", {**case_parameters, "copy_path": str(hm), "metal_component": plan["metal_component"],
                                               "plastic_component": plan["plastic_component"],
                                               **({"participate": plan["participate"]} if plan["participate"] is not None else {})})
        paths = [Path(f) for f in exported.get("inp_files", [])]
        directions = {direction for path in paths for direction in ("FRONT", "BACK") if "_" + direction + "_" in path.stem.upper()}
        valid_paths = (len(paths) == 2 and len({p.resolve() for p in paths}) == 2 and directions == {"FRONT", "BACK"}
                       and all(p.is_file() and p.stat().st_size > 0 and p.suffix.lower() == ".inp"
                               and p.resolve().is_relative_to(target.resolve()) for p in paths))
        if exported.get("status") != "ok" or not valid_paths:
            return {"status": "failed", "check_passed": True, "hm_path": str(hm),
                    "inp_files": [str(p) for p in paths if p.is_file()], "details": exported}
        from .inp import InpError, validate_export
        inp_validation = {}
        try:
            for path in paths:
                markers = [direction for direction in ('FRONT','BACK') if '_'+direction+'_' in path.stem.upper()]
                if len(markers) != 1:
                    raise InpError('Export filename does not identify one direction')
                inp_validation[str(path)] = validate_export(path,case_parameters,markers[0])
        except (InpError,OSError,UnicodeError) as exc:
            return {'status':'failed','check_passed':True,'hm_path':str(hm),'inp_files':[str(p) for p in paths],
                    'details':{'build':result,'export':exported,'inp_validation_error':str(exc)}}
        if file_sha256(source) != plan["source_sha256"]:
            raise WorkflowError("source changed during export")
        if not hm.is_file() or not hm.stat().st_size:
            raise WorkflowError("export removed or emptied HM")
        if any(file_sha256(path) != inp_validation[str(path)]['sha256'] for path in paths):
            raise WorkflowError('INP changed after parameter validation')
        return {"status": "passed", "check_passed": True, "hm_path": str(hm),
                "inp_files": [str(p) for p in paths], "checks": {key: True for key in CHECK_NAMES},
                "source_sha256": plan["source_sha256"], "hm_sha256": file_sha256(hm),
                "inp_sha256": {str(p): inp_validation[str(p)]['sha256'] for p in paths},
                "inp_validation": inp_validation, "solver_ready": False, "details": {"build": result, "export": exported}}
