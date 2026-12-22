from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import signal
import sys
from pathlib import Path

from .config import Config
from . import __version__
from .analysis import CHECK_NAMES
from .mcp_client import McpServices, ToolError
from .paths import WorkContext, atomic_copy, fingerprint


class GeometryError(RuntimeError):
    def __init__(self, stage: str, message: str, details=None):
        super().__init__(message)
        self.stage = stage
        self.details = details or []


def verify_summary(before: dict, after: dict, precision: float) -> None:
    if before["counts"] != after["counts"]:
        raise GeometryError("reload", "Reloaded geometry/entity counts differ from the saved model")
    if before.get("reference_snapshot") != after.get("reference_snapshot"):
        raise GeometryError("reload", "Reloaded native entity references differ from the saved model")
    if before.get("assemblies") != after.get("assemblies"):
        raise GeometryError("reload", "Reloaded Assembly hierarchy differs from the saved model")
    old = {r["name"]: r for r in before["components"]}
    new = {r["name"]: r for r in after["components"]}
    if old.keys() != new.keys():
        raise GeometryError("reload", "Reloaded component names differ from saved results")
    for name, row in old.items():
        if row["counts"] != new[name]["counts"]:
            raise GeometryError("reload", f"Reloaded component counts differ: {name}")
        if row.get("references") != new[name].get("references"):
            raise GeometryError("reload", f"Reloaded component references differ: {name}")
        if row.get("assembly_ids") != new[name].get("assembly_ids") or row.get("assembly_paths") != new[name].get("assembly_paths"):
            raise GeometryError("reload", f"Reloaded component Assembly membership differs: {name}")
        a = row.get("bbox"); b = new[name].get("bbox")
        if a is not None:
            if b is None or len(a) != 6 or len(b) != 6 or any(abs(x-y) > precision for x, y in zip(a, b)):
                raise GeometryError("reload", f"Reloaded component bounding box differs: {name}")


def required_checks_pass(report: dict) -> bool:
    if report.get("geometry_valid") is not True:
        return False
    checks = report.get("checks")
    scope = report.get("validation_scope")
    if not isinstance(checks, list) or not isinstance(scope, list) or any(not isinstance(row, dict) for row in checks) or any(not isinstance(name, str) for name in scope):
        return False
    names = [row.get("name") for row in checks]
    if any(not isinstance(name, str) for name in names) or len(names) != len(set(names)):
        return False
    if not set(CHECK_NAMES) <= set(names) or set(names) != set(scope):
        return False
    optional = {"native_solid_volume", "native_surface_identity"}
    for row in checks:
        if row.get("required") is True:
            if row.get("status") != "passed" or row.get("applicable") is False:
                return False
        elif row.get("required") is False and row.get("applicable") is False and row["name"] in optional:
            if row.get("status") != "not_checked" or not row.get("reason"):
                return False
        else:
            return False
    return True


def action_key(kind: str, group: dict, report: dict) -> str:
    lines = {row["id"]: row for row in report.get("line_owners", [])}
    surfaces = {row["id"]: row for row in report.get("surface_owners", [])}
    if kind == "patch":
        geometry = sorted(str(lines.get(i, {}).get("samples", i)) for i in group["line_ids"])
    else:
        geometry = sorted(str([surfaces.get(i, {}).get("bbox"), surfaces.get(i, {}).get("area"), i]) for i in group["surface_ids"])
    return hashlib.sha256(json.dumps([kind, group.get("component_id"), geometry]).encode()).hexdigest()[:16]


def is_cancel_error(error: Exception) -> bool:
    return error_flag(error, "cancelled")


def error_flag(error: Exception, flag: str) -> bool:
    data = getattr(error, "data", {})
    def contains(value):
        return isinstance(value, dict) and (value.get(flag) is True or any(contains(v) for v in value.values()))
    return contains(data)


def error_record(stage: str, error: Exception) -> dict:
    return {"stage": getattr(error, "stage", stage), "message": str(error),
            "details": getattr(error, "data", getattr(error, "details", [])),
            **({"tool": error.tool} if isinstance(error, ToolError) else {})}


def defect_signature(defect: dict) -> tuple:
    """Stable identity for an unchanged defect across saves.

    The exported defect_id is content-bound to geometry samples, so deleting an
    unrelated entity can change it even though the defect itself was not
    touched. The repair gate must compare the defect, not its provenance hash.
    """
    kind = defect.get("type")
    if kind == "gap":
        return (kind, defect.get("component_id"), tuple(sorted(defect.get("line_ids", []))))
    if "surface_ids" in defect:
        return (kind, defect.get("component_id"), tuple(sorted(defect["surface_ids"])))
    if "surface_id" in defect:
        return (kind, defect.get("component_id"), defect["surface_id"])
    if "solid_id" in defect:
        return (kind, defect.get("component_id"), defect["solid_id"])
    if "line_ids" in defect:
        return (kind, defect.get("component_id"), tuple(sorted(defect["line_ids"])))
    return (kind, defect.get("check"), defect.get("message"))


def introduces_defect(before: dict, after: dict) -> bool:
    ranks = {"unresolved": 1, "defect": 2, "error": 3}
    old = {defect_signature(d) for d in before.get("defects", [])}
    threshold = min((ranks.get(d.get("severity"), 1) for d in before.get("defects", []) if ranks.get(d.get("severity"), 1) >= 2), default=2)
    return any(defect_signature(d) not in old and ranks.get(d.get("severity"), 1) >= threshold for d in after.get("defects", []))


class WorkflowRunner:
    def __init__(self, config: Config, config_path: str | None = None, client_factory=McpServices):
        self.config = config
        self.config_path = config_path
        self.client_factory = client_factory
        self.context = None
        self.cancelled = False
        self.active = False
        self.has_run = False

    def cancel(self):
        if self.has_run and not self.active:
            return
        self.cancelled = True
        if self.context:
            if self.context.work_dir.is_dir():
                self.context.path(".cancel").write_text("cancel", encoding="ascii")

    def ensure_running(self):
        if self.cancelled:
            raise GeometryError("cancelled", "Operation cancelled")

    async def scan(self, tools, path, model_context):
        self.ensure_running()
        report = await tools.call("geom_check", "scan_geometry", {"model_path": str(path), "model_context": model_context})
        self.ensure_running()
        return report

    async def repair(self, tools, ctx, selected, model_context, result):
        blocked = set()
        attempt = 0
        for iteration in range(1, self.config.max_iterations + 1):
            improved = False
            attempted_this_round = set()
            while True:
                self.ensure_running()
                deletion = sorted(set(selected["isolated_surface_ids"] + selected["duplicate_surface_ids"]))
                enabled = set(selected["isolated_surface_ids"] if self.config.repair_policy.delete_isolated_surfaces else [])
                enabled.update(selected["duplicate_surface_ids"] if self.config.repair_policy.delete_duplicate_surfaces else [])
                candidates = [("delete", {"surface_ids": [sid]}) for sid in sorted(enabled)]
                available = [(kind, group, action_key(kind, group, selected)) for kind, group in candidates]
                available = [row for row in available if row[2] not in blocked and row[2] not in attempted_this_round]
                if not available and self.config.repair_policy.patch_gap_line_groups:
                    # Delete and patch are always separate native plans, each followed
                    # by a rescan. A failed/blocked deletion must not hide a patch in
                    # the same component; the current deletion set is recomputed from
                    # the accepted probe on every pass.
                    available = [("patch", group, action_key("patch", group, selected)) for group in selected["gap_groups"]]
                    available = [row for row in available if row[2] not in blocked and row[2] not in attempted_this_round]
                if not available:
                    break
                kind, group, key = available[0]
                attempted_this_round.add(key)
                attempt += 1
                output = ctx.path(f"{kind}_{iteration}_{attempt}.hm")
                checked_sha = selected["model_sha256"]
                plan = {"model_sha256": selected["model_sha256"]}
                plan.update({"delete_surface_ids": group["surface_ids"]} if kind == "delete" else {"gap_groups": [group]})
                try:
                    native = await tools.call("geom_repair", "apply_repair_plan", {
                        "model_path": str(ctx.current), "output_path": str(output), "plan": plan})
                    probe = await self.scan(tools, output, model_context)
                    old_count = len(selected["gap_groups"]) + len(deletion) + len(selected["errors"])
                    new_count = len(probe["gap_groups"]) + len(probe["isolated_surface_ids"]) + len(probe["duplicate_surface_ids"]) + len(probe["errors"])
                    if introduces_defect(selected, probe) or new_count >= old_count:
                        raise GeometryError(kind, "Repair added a required defect or did not improve checked topology; previous checkpoint retained", probe.get("defects", probe["errors"]))
                    ctx.accept(native["model_path"])
                    selected = probe
                    improved = True
                    field = "deleted_surfaces" if kind == "delete" else "patched_gaps"
                    result["processed"][field] += len(native["data"]["deleted_surface_ids"] if kind == "delete" else native["data"]["patches"])
                    result["actions"].append({"stage": kind, "iteration": iteration, "defect_key": key, "status": "completed",
                        "checked_model_sha256": checked_sha, "model_sha256": native.get("model_sha256", probe["model_sha256"]),
                        "deleted_surface_ids": native["data"].get("deleted_surface_ids", []),
                        "created_surface_ids": native["data"].get("created_surface_ids", []),
                        "method": "deletemark_surfs" if kind == "delete" else self.config.repair_policy.patch_method})
                except (ToolError, GeometryError) as error:
                    if self.cancelled or is_cancel_error(error) or error_flag(error, "cleanup_failed") or getattr(error, "stage", None) == "cancelled":
                        raise
                    blocked.add(key)
                    result["errors"].append(error_record(kind, error))
                    result["actions"].append({"stage": kind, "iteration": iteration, "defect_key": key, "status": "failed", "checkpoint_retained": True,
                        "checked_model_sha256": checked_sha})
            if required_checks_pass(selected) or not improved:
                result["stop_reason"] = "checks_passed" if required_checks_pass(selected) else "no_improving_executable_action"
                break
        else:
            result["stop_reason"] = "max_iterations"
        return selected

    async def make_solids(self, tools, ctx, selected, model_context, result):
        blocked = set()
        attempt = 0
        while selected["solid_candidates"]:
            self.ensure_running()
            candidates = [(group, action_key("create_solids", group, selected)) for group in selected["solid_candidates"]]
            available = [row for row in candidates if row[1] not in blocked]
            if not available:
                break
            group, key = available[0]
            attempt += 1
            output = ctx.path(f"solids_{attempt}.hm")
            checked_sha = selected["model_sha256"]
            try:
                native = await tools.call("geom_repair", "create_solids", {
                    "model_path": str(ctx.current), "output_path": str(output),
                    "surface_groups": [group], "model_sha256": selected["model_sha256"]})
                probe = await self.scan(tools, output, model_context)
                # Each candidate is validated natively in create_solids (closed
                # bounds, positive volume, ownership). Unrelated defects in
                # other components must not block an independent solid group.
                if introduces_defect(selected, probe) or len(probe["solid_candidates"]) >= len(selected["solid_candidates"]):
                    raise GeometryError("create_solids", "Created solid failed native verification; previous checkpoint retained", probe.get("defects", probe["errors"]))
                ctx.accept(native["model_path"])
                result["processed"]["created_solids"] += len(native["data"]["created_solid_ids"])
                selected = probe
                result["checks"] = selected
                result["actions"].append({"stage": "create_solids", "defect_key": key, "status": "completed",
                    "checked_model_sha256": checked_sha, "model_sha256": native.get("model_sha256", probe["model_sha256"]),
                    "created_solid_ids": native["data"]["created_solid_ids"], "component_id": group["component_id"]})
            except (ToolError, GeometryError) as error:
                if self.cancelled or is_cancel_error(error) or error_flag(error, "cleanup_failed") or getattr(error, "stage", None) == "cancelled":
                    raise
                blocked.add(key)
                result["errors"].append(error_record("create_solids", error))
                result["actions"].append({"stage": "create_solids", "defect_key": key, "status": "failed", "checkpoint_retained": True,
                    "checked_model_sha256": checked_sha, "component_id": group["component_id"]})
        result["solid_creation_status"] = "failed" if selected["solid_candidates"] else "completed"
        return selected

    async def run(self, input_path: str, classify_only: bool = False, output_dir: str | None = None,
                  in_place_hm: bool = False) -> dict:
        if self.active:
            raise RuntimeError("This Runner is already processing a model")
        if self.has_run:
            self.cancelled = False
        self.has_run = True
        self.active = True
        self.context = None
        result = {"status": "failed", "input_path": input_path, "final_model_path": None,
                  "in_place": bool(in_place_hm),
                  "input_sha256_before": None, "input_sha256_after": None,
                  "skill_version": __version__,
                  "validation_passed": False, "solid_creation_status": "skipped",
                  "processed": {"merged_groups": 0, "deleted_empty_components": 0,
                                "deleted_surfaces": 0, "patched_gaps": 0, "created_solids": 0},
                  "errors": [], "actions": []}
        result["classify_only"] = classify_only
        if classify_only:
            result.update(geometry_status="not_checked", solid_creation_reason="classification_only")
        stage = "input"
        model_context = {}
        baseline_summary = None
        try:
            ctx = self.context = WorkContext.create(input_path, output_root=output_dir, in_place_hm=in_place_hm,
                                                    work_root=self.config.scratch_root())
            result.update(input_path=str(ctx.source), work_dir=str(ctx.work_dir), output_path=str(ctx.output_path),
                          in_place=ctx.in_place_hm, input_sha256_before=ctx.source_sha256,
                          input_sha256_after=ctx.source_sha256)
            snapshot = ctx.path("input_snapshot" + ctx.source.suffix.lower())
            atomic_copy(ctx.source, snapshot)
            if fingerprint(snapshot) != ctx.source_sha256:
                raise GeometryError("input", "Input changed while being frozen")
            if self.cancelled:
                self.cancel()
                raise GeometryError("cancelled", "Operation cancelled")
            cancel_file = ctx.path(".cancel")
            caller_id = os.environ.get("GEOM_CLEAN_CALLER_ID", "local-runner")
            async with self.client_factory(self.config, self.config_path, str(cancel_file),
                                           caller_id=caller_id, workspace_root=ctx.work_dir) as tools:
                try:
                    stage = "import"
                    if snapshot.suffix.lower() == ".hm":
                        initial = await tools.call("cad_io", "save_model", {"model_path": str(snapshot), "output_path": str(ctx.final_path)})
                    else:
                        initial = await tools.call("cad_io", "import_step", {"input_path": str(snapshot), "output_path": str(ctx.final_path)})
                    ctx.accept(initial["model_path"])
                    baseline_summary = initial["data"]
                    result["initial_counts"] = initial["data"].get("counts", {})
                    model_context = initial.get("model_context", {})
                    result["software_version"] = initial.get("software_version")
                    result["reader"] = initial.get("reader")
                    result["import_settings"] = initial.get("import_settings")
                    result["model_units"] = model_context.get("file_length_unit", "unknown")
                    if not classify_only:
                        # Repair geometry first, then create solids before component merging.
                        stage = "initial_check"
                        source_check = await self.scan(tools, ctx.current, model_context)
                        result["checks"] = source_check
                        model_context = source_check.get("model_context", model_context)
                        stage = "repair"
                        selected = await self.repair(tools, ctx, source_check, model_context, result)
                        result["checks"] = selected
                        if selected["solid_candidates"] and self.config.repair_policy.create_solids == "auto":
                            stage = "create_solids"
                            selected = await self.make_solids(tools, ctx, selected, model_context, result)
                            if selected["solid_candidates"]:
                                result["solid_creation_reason"] = "candidate_solid_creation_failed"
                        elif not selected["solid_candidates"]:
                            result["solid_creation_reason"] = "no_unowned_closed_solid_candidates"
                        else:
                            result["solid_creation_reason"] = "disabled_by_policy"
                        result["checks"] = selected
                    stage = "organize"
                    merged = await tools.call("cad_io", "organize_components", {"model_path": str(ctx.current), "output_path": str(ctx.path("organized.hm"))})
                    if merged.get("changed"):
                        ctx.accept(merged["model_path"])
                        baseline_summary = merged["data"]["summary"]
                    result["processed"]["merged_groups"] = len(merged.get("merge_plan", []))
                    result["processed"]["deleted_empty_components"] = len(merged.get("deleted_empty_component_ids", []))
                    result["component_map"] = merged.get("merge_plan", [])
                    result["deleted_empty_component_ids"] = merged.get("deleted_empty_component_ids", [])
                    result["classification"] = merged.get("classification", {})
                    result["assembly_checks"] = merged.get("assembly_checks", {})
                    if not classify_only:
                        stage = "post_merge_check"
                        selected = await self.scan(tools, ctx.current, model_context)
                        result["checks"] = selected
                except (Exception, asyncio.CancelledError) as error:
                    if self.cancelled or isinstance(error, asyncio.CancelledError) or is_cancel_error(error) or error_flag(error, "cleanup_failed"):
                        raise
                    result["errors"].append(error_record(stage, error))
                    if stage == "create_solids":
                        result["solid_creation_status"] = "failed"
                # Ordinary stage failures still get a fresh final-model check.
                # Cancellation/unsafe native cleanup errors exit without starting
                # another native operation.
                if ctx.current:
                    self.ensure_running()
                    stage = "final_save"
                    ctx.finalize()
                    saved_sha = fingerprint(ctx.final_path)
                    selected = result.get("checks", {})
                    if selected.get("model_sha256") == saved_sha:
                        baseline_summary = selected["summary"]
                    stage = "reload"
                    reloaded = await tools.call("cad_io", "load_model", {
                        "model_path": str(ctx.final_path), "validate_assemblies": True})
                    if baseline_summary is not None:
                        verify_summary(baseline_summary, reloaded["data"], self.config.geometry_precision)
                    result.setdefault("assembly_checks", {})["final"] = reloaded.get("assembly_checks", [])
                    result["final_counts"] = reloaded["data"].get("counts", {})
                    if classify_only:
                        if result.get("classification", {}).get("status") != "passed":
                            raise GeometryError(stage, "Component classification did not complete")
                        verified = {"success": True, "classification_valid": True, "geometry_checked": False,
                            "summary": reloaded["data"], "model_path": str(ctx.final_path), "model_sha256": saved_sha,
                            "model_context": model_context,
                            "validation_scope": ["component_names", "assembly_membership_and_isolation", "entity_counts_and_references", "saved_hm_reload"]}
                    else:
                        verified = await self.scan(tools, ctx.final_path, model_context)
                    result["checks"] = verified
                    if not classify_only and (not required_checks_pass(verified) or verified["solid_candidates"]):
                        details = verified.get("defects", verified["errors"]) + [
                            {"type": "remaining_solid_candidate", **group} for group in verified["solid_candidates"]]
                        if not required_checks_pass(verified):
                            details.append({"type": "required_check_acceptance", "message": "Complete applicable check records are required for acceptance",
                                            "expected_check_names": list(CHECK_NAMES), "checks": verified.get("checks", [])})
                        raise GeometryError(stage, "Saved HM has unresolved required geometry checks or solid creation", details)
                    result.update(status="failed" if result["errors"] else "passed", validation_passed=True)
                    result["model_units"] = verified.get("model_context", {}).get("file_length_unit", "unknown")
                stage = "close_services"
            if ctx.in_place_hm and result["status"] == "passed" and result["validation_passed"]:
                stage = "commit_in_place"
                before_sha256, after_sha256 = ctx.commit_in_place(cancel_check=self.ensure_running)
                result.update(final_model_path=str(ctx.source), input_sha256_before=before_sha256,
                              input_sha256_after=after_sha256)
        except (Exception, asyncio.CancelledError) as error:
            cancelled = self.cancelled or isinstance(error, asyncio.CancelledError) or is_cancel_error(error) or getattr(error, "stage", None) == "cancelled"
            result["status"] = "cancelled" if cancelled and not error_flag(error, "cleanup_failed") else "failed"
            result["errors"].append(error_record(stage, error))
            if stage != "close_services":
                result["validation_passed"] = False
            if stage == "create_solids":
                result["solid_creation_status"] = "failed"
        finally:
            if self.context:
                if not self.context.in_place_committed:
                    if not self.context.in_place_hm:
                        try:
                            self.context.finalize()
                        except Exception as error:
                            result["errors"].append({"stage": "finalize", "message": str(error)})
                            result["status"] = "failed"
                        try:
                            if self.context.final_path.is_file():
                                if result.get("status") == "passed" and result.get("validation_passed") is True:
                                    stage = "publish"
                                    published = self.context.publish_default()
                                    result["final_model_path"] = str(published)
                                else:
                                    result["final_model_path"] = None
                        except Exception as error:
                            result["errors"].append({"stage": "publish", "message": str(error)})
                            result["status"] = "failed"
                    try:
                        errors = self.context.cleanup(keep_final=False)
                        result["errors"].extend({"stage": "cleanup", "message": message} for message in errors)
                        if errors:
                            result["status"] = "failed"
                    except Exception as error:
                        result["errors"].append({"stage": "cleanup", "message": str(error)})
                        result["status"] = "failed"
                    if self.context.in_place_hm:
                        try:
                            result["original_preserved"] = fingerprint(self.context.source) == self.context.source_sha256
                        except OSError:
                            result["original_preserved"] = False
                # Checks retain the evaluated hash, but never hand out a deleted
                # checkpoint path as a deliverable.
                checks = result.get("checks", {})
                try:
                    if checks.get("model_path") and (not Path(checks["model_path"]).is_file() or checks.get("model_sha256") != fingerprint(checks["model_path"])):
                        checks.pop("model_path")
                except OSError:
                    checks.pop("model_path", None)
            self.active = False
        result["execution_status"] = result["status"]
        return result


def display_result(result: dict) -> str:
    errors = json.dumps(result["errors"], ensure_ascii=False) if result["errors"] else "无"
    lines = [
        f"原始文件路径：{result['input_path']}",
        f"{'整理分类' if result.get('classify_only') else '几何清理'}状态：{result['status']}",
        f"实体创建状态：{result['solid_creation_status']}",
        f'".hm"路径：{result.get("final_model_path") or "未成功保存"}',
        "处理结果：" + json.dumps(result["processed"], ensure_ascii=False),
        "整理前统计：" + json.dumps(result.get("initial_counts", {}), ensure_ascii=False),
        "整理后统计：" + json.dumps(result.get("final_counts", {}), ensure_ascii=False),
        f"错误信息：{errors or '无'}",
    ]
    if result.get("in_place"):
        lines.append("原地修改：" + ("已提交" if result.get("final_model_path") else "未提交（原文件保留）"))
        lines.append(f"输入SHA-256：{result.get('input_sha256_before')} -> {result.get('input_sha256_after')}")
    return "\n".join(lines)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Standalone automatic HyperMesh geometry cleanup")
    parser.add_argument("--version", action="version", version=f"geom-clean {__version__}")
    parser.add_argument("input_path", nargs="?")
    parser.add_argument("--input", dest="input_option")
    parser.add_argument("--config")
    parser.add_argument("--runtime-info", action="store_true",
                        help="Read-only check of local HyperMesh availability (exits 0 when ready, 2 when needs_configuration)")
    parser.add_argument("--json", action="store_true", help="Return JSON to stdout, not a report file")
    parser.add_argument("--classify-only", action="store_true", help="Import, organize components and validate Assembly/reload only")
    parser.add_argument("--output-dir", help="Existing directory for the direct output HM; no task subfolder is created")
    parser.add_argument("--in-place-hm", action="store_true",
                        help="After successful validation, atomically replace the input HM; only .hm is accepted")
    args = parser.parse_args()
    if args.runtime_info:
        config_path = str(Path(args.config).resolve()) if args.config else None
        info = Config.load(config_path).runtime_info()
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0 if info["status"] == "ready" else 2
    raw = args.input_option or args.input_path
    if not raw:
        parser.error("Provide an input .stp/.step/.hm path")
    if args.in_place_hm and args.output_dir:
        parser.error("--in-place-hm cannot be combined with --output-dir")
    try:
        config_path = str(Path(args.config).resolve()) if args.config else None
        workflow = WorkflowRunner(Config.load(config_path), config_path)
        old = signal.signal(signal.SIGINT, lambda *_: workflow.cancel())
        try:
            result = asyncio.run(workflow.run(raw, classify_only=args.classify_only,
                                              output_dir=args.output_dir, in_place_hm=args.in_place_hm))
        finally:
            signal.signal(signal.SIGINT, old)
    except Exception as error:
        result = {"status": "failed", "input_path": raw, "final_model_path": None,
                  "skill_version": __version__,
                  "execution_status": "failed",
                  "validation_passed": False, "solid_creation_status": "skipped", "processed": {},
                  "errors": [{"stage": "configuration", "message": str(error)}]}
    print(json.dumps(result, ensure_ascii=False) if args.json else display_result(result))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
