from __future__ import annotations

import inspect
import mmap
import re
import time
from functools import wraps
from pathlib import Path

from .analysis import analyze_snapshot
from .assemblies import annotate_assemblies, classification_report
from .caller import Caller, CallerError
from .config import Config
from .hypermesh_executor import HyperMeshExecutor
from .naming import organize_plan
from .paths import fingerprint


_STEP_TOKEN_RE = re.compile(
    rb"/\*.*?\*/|"
    rb"\b(?P<shape>MANIFOLD_SOLID_BREP|BREP_WITH_VOIDS|SHELL_BASED_SURFACE_MODEL)\s*\(\s*'(?P<name>(?:''|[^'])*)'|"
    rb"\b(?P<unit>SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\))",
    re.I | re.S,
)


def step_context(path: Path) -> dict:
    shapes = []
    millimeter = False
    if path.stat().st_size:
        with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            for match in _STEP_TOKEN_RE.finditer(data):
                shape = match.group("shape")
                if shape:
                    kind = shape.decode("ascii").upper()
                    name = match.group("name").decode("utf-8", errors="replace").replace("''", "'")
                    shapes.append((kind, name))
                elif match.group("unit"):
                    millimeter = True
    solid = any(kind != "SHELL_BASED_SURFACE_MODEL" for kind, _ in shapes)
    sheet = any(kind == "SHELL_BASED_SURFACE_MODEL" for kind, _ in shapes)
    parts = {}
    for kind, name in shapes:
        intent = "sheet" if kind == "SHELL_BASED_SURFACE_MODEL" else "solid"
        if name:
            parts[name] = intent if name not in parts or parts[name] == intent else "unknown"
    return {"step_intent": "solid" if solid and not sheet else "sheet" if sheet and not solid else "unknown",
            "shape_count": len(shapes), "part_intents": parts,
            "file_length_unit": "mm" if millimeter else "unknown"}


def positive_ids(values: list[int]) -> list[int]:
    if any(type(v) is not int or v <= 0 for v in values) or len(values) != len(set(values)):
        raise ValueError("Entity IDs must be unique positive integers")
    return values


def audited(method):
    """Record one bounded audit line per public operation.

    The caller identity and workspace come from process start, never from the
    arguments being recorded. A failed operation is recorded and re-raised.
    """

    @wraps(method)
    def call(self, *args, **kwargs):
        # Bind positionally or by keyword so the recorded paths are the ones
        # the operation actually resolved, whatever the calling convention.
        fields = inspect.signature(method).bind(self, *args, **kwargs)
        fields.apply_defaults()
        named = {key: value for key, value in fields.arguments.items() if key != "self"}
        started = time.monotonic()
        try:
            result = method(self, *args, **kwargs)
        except BaseException as error:
            self._audit(method.__name__, named, "failed", time.monotonic() - started, error=error)
            raise
        self._audit(method.__name__, named, "succeeded", time.monotonic() - started, result=result)
        return result

    return call


class Services:
    def __init__(self, config: Config, executor=None, caller: Caller | None = None):
        if caller is None:
            raise CallerError("A verified caller identity is required (fail closed)")
        self.config = config
        self.executor = executor or HyperMeshExecutor(config)
        self.caller = caller

    def _audit(self, operation: str, fields: dict, status: str, seconds: float, result=None, error=None) -> None:
        raw_input = fields.get("input_path") or fields.get("model_path") or ""
        record = {
            "operation": operation,
            "status": status,
            "input": self.caller.relative(Path(raw_input)) if raw_input else "",
            "output": self.caller.relative(Path(fields["output_path"])) if "output_path" in fields else "",
            "model_sha256": str((result or {}).get("model_sha256", "")) if isinstance(result, dict) else "",
            "duration_ms": round(seconds * 1000, 3),
        }
        if error is not None:
            record["error"] = {"stage": getattr(error, "operation", None) or getattr(error, "stage", None) or operation,
                               "message": str(error)}
        self.caller.record(record)

    @audited
    def import_step(self, input_path: str, output_path: str) -> dict:
        source = self.caller.resolve_input(input_path)
        destination = self.caller.resolve_output(output_path)
        result = self.executor.execute("import_step", source, output_path=destination)
        annotate_assemblies(result["data"])
        if not result["data"]["counts"]["surfs"]:
            raise ValueError("STEP import produced no CAD surfaces")
        result["model_context"] = step_context(source)
        if self.config.model_units != "auto":
            result["model_context"]["file_length_unit"] = self.config.model_units
        return result

    @audited
    def load_model(self, model_path: str, validate_assemblies: bool = False) -> dict:
        source = self.caller.resolve_model(model_path)
        result = self.executor.execute("classify_components" if validate_assemblies else "load_model", source)
        if validate_assemblies:
            result["assembly_checks"] = [{**row, "model_sha256": result["model_sha256"]} for row in result["data"]["assembly_checks"]]
            result["data"] = result["data"]["summary"]
        annotate_assemblies(result["data"])
        return result

    @audited
    def save_model(self, model_path: str, output_path: str) -> dict:
        source = self.caller.resolve_model(model_path)
        destination = self.caller.resolve_output(output_path, not_equal_to=source)
        result = self.executor.execute("save_model", source, output_path=destination)
        annotate_assemblies(result["data"])
        return result

    @audited
    def organize_components(self, model_path: str, output_path: str) -> dict:
        source = self.caller.resolve_model(model_path)
        destination = self.caller.resolve_output(output_path, not_equal_to=source)
        inspection = self.executor.execute("classify_components", source)
        initial = {**inspection, "data": annotate_assemblies(inspection["data"]["summary"])}
        components = initial["data"]["components"]
        require_assembly = self.config.merge_requires_assembly
        plan = organize_plan(components, self.config.component_name_rules, require_assembly=require_assembly)
        name_candidates = organize_plan(components, self.config.component_name_rules, require_assembly=False)
        classification = classification_report(components, plan, name_candidates, require_assembly=require_assembly)
        classification["model_sha256"] = initial["model_sha256"]
        checks = {"before": [{**row, "model_sha256": inspection["model_sha256"]} for row in inspection["data"]["assembly_checks"]], "after": []}
        empty_ids = [row["id"] for row in components if not any((row.get("counts") or {}).values())]
        if not plan and not empty_ids:
            return {**initial, "changed": False, "merge_plan": [], "component_map": [],
                    "deleted_empty_component_ids": [], "classification": classification, "assembly_checks": checks}
        result = self.executor.execute("organize_components", source,
            {"groups": plan, "verify_assembly": require_assembly,
             "provenance_key": "geom_clean_merge_" + initial["model_sha256"][:12]},
            destination, expected_sha256=initial["model_sha256"])
        deleted_empty = result["data"].get("deleted_empty_component_ids", [])
        if deleted_empty:
            removed = set(deleted_empty)
            for row in classification["components"]:
                if row["component_id"] in removed:
                    row["action"] = "deleted_empty"
                    row["target_name"] = None
        annotate_assemblies(result["data"]["summary"])
        verification = self.executor.execute("classify_components", Path(result["model_path"]), expected_sha256=result["model_sha256"])
        verified = annotate_assemblies(verification["data"]["summary"])
        checks["after"] = [{**row, "model_sha256": verification["model_sha256"]} for row in verification["data"]["assembly_checks"]]
        if require_assembly:
            by_name = {row["name"]: row for row in verified["components"]}
            for group in plan:
                if by_name[group["target_name"]]["assembly_ids"] != group["assembly_ids"]:
                    raise ValueError(f"Merged component Assembly membership changed: {group['target_name']}")
            old_assemblies = {row["assembly_id"]: row for row in checks["before"]}
            for row in checks["after"]:
                if row["visible_entities"] != old_assemblies[row["assembly_id"]]["visible_entities"]:
                    raise ValueError(f"Name merging changed isolated geometry/elements for Assembly {row['assembly_id']}")
        result.update(changed=bool(plan) or bool(deleted_empty), merge_plan=plan,
                      component_map=result["data"]["mappings"], deleted_empty_component_ids=deleted_empty,
                      classification=classification, assembly_checks=checks)
        return result

    @audited
    def scan_geometry(self, model_path: str, model_context: dict | None = None) -> dict:
        source = self.caller.resolve_model(model_path)
        native = self.executor.execute("scan_geometry", source, {"geometry_precision": self.config.geometry_precision})
        annotate_assemblies(native["data"]["summary"])
        context = dict(model_context or {})
        if self.config.model_units != "auto":
            context["file_length_unit"] = self.config.model_units
        result = analyze_snapshot(native["data"], self.config, context)
        result.update(model_path=native["model_path"], model_sha256=native["model_sha256"], duration_seconds=native["duration_seconds"])
        return result

    def scan_free_edges(self, model_path: str) -> dict:
        result = self.scan_geometry(model_path)
        return {key: result[key] for key in ("success", "model_path", "model_sha256", "freeEdgeIds", "freeEdgeCount", "hasFreeEdge", "selection_method")}

    def classify_free_edges(self, model_path: str, model_context: dict | None = None) -> dict:
        return self.scan_geometry(model_path, model_context)

    def locate_gaps(self, model_path: str, model_context: dict | None = None) -> dict:
        result = self.scan_geometry(model_path, model_context)
        return {key: result[key] for key in ("success", "model_path", "model_sha256", "gap_groups", "errors")}

    @audited
    def apply_repair_plan(self, model_path: str, output_path: str, plan: dict) -> dict:
        source = self.caller.resolve_model(model_path)
        destination = self.caller.resolve_output(output_path, not_equal_to=source)
        deletion = positive_ids(plan.get("delete_surface_ids", []))
        groups = plan.get("gap_groups", [])
        if deletion and groups:
            raise ValueError("Rescan the saved model between deletion and patching")
        if not deletion and not groups:
            raise ValueError("Repair plan is empty")
        used = set()
        for group in groups:
            positive_ids([group["component_id"]]); positive_ids(group["line_ids"])
            if not group["line_ids"]:
                raise ValueError("Gap boundary is empty")
            if used.intersection(group["line_ids"]):
                raise ValueError("Gap groups must not share boundary IDs")
            used.update(group["line_ids"])
        if len(groups) > 1:
            raise ValueError("Patch one gap, save and rescan before selecting the next")
        expected = plan.get("model_sha256")
        if not expected:
            raise ValueError("Repair plan requires the checked model_sha256")
        return self.executor.execute("apply_repair_plan", source,
            {"delete_surface_ids": deletion, "gap_groups": groups,
             "geometry_precision": self.config.geometry_precision,
             "patch_method": self.config.repair_policy.patch_method,
             "stitch_tolerance": self.config.repair_policy.stitch_tolerance}, destination, expected)

    @audited
    def create_solids(self, model_path: str, output_path: str, surface_groups: list[dict], model_sha256: str) -> dict:
        source = self.caller.resolve_model(model_path)
        destination = self.caller.resolve_output(output_path, not_equal_to=source)
        if not surface_groups:
            raise ValueError("No closed surface groups were selected")
        for group in surface_groups:
            positive_ids([group["component_id"]]); positive_ids(group["surface_ids"])
            if not group["surface_ids"]:
                raise ValueError("Solid candidate is empty")
        if len(surface_groups) > 1:
            raise ValueError("Create one solid group, save and rescan before selecting the next")
        if not model_sha256:
            raise ValueError("Solid creation requires the checked model_sha256")
        return self.executor.execute("create_solids", source, {"surface_groups": surface_groups}, destination, model_sha256)
