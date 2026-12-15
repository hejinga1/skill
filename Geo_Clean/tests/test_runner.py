"""Runner repair gate: unchanged defects stay comparable across saves."""
from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from geom_clean.analysis import CHECK_NAMES
from geom_clean.config import Config
from geom_clean.mcp_client import ToolError
from geom_clean.paths import WorkContext, fingerprint
from geom_clean.runner import WorkflowRunner, defect_signature, introduces_defect


def gap(line_ids: list[int], defect_id: str, component_id: int = 60) -> dict:
    return {"type": "gap", "component_id": component_id, "line_ids": line_ids,
            "defect_id": defect_id, "severity": "defect"}


def surplus(surface_id: int, defect_id: str) -> dict:
    return {"type": "surplus_surface", "surface_id": surface_id,
            "defect_id": defect_id, "severity": "defect"}


def empty_summary() -> dict:
    return {"counts": {}, "components": [], "assemblies": [], "reference_snapshot": {}}


class FakeServices:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def call(self, service, tool, arguments):
        if (service, tool) == ("cad_io", "save_model"):
            output = Path(arguments["output_path"])
            output.write_bytes(b"validated-hm")
            return {"success": True, "model_path": str(output), "model_sha256": fingerprint(output),
                    "data": empty_summary()}
        if (service, tool) == ("cad_io", "organize_components"):
            return {"success": True, "changed": False, "merge_plan": [],
                    "deleted_empty_component_ids": [], "classification": {"status": "passed"},
                    "assembly_checks": {}}
        if (service, tool) == ("cad_io", "load_model"):
            return {"success": True, "data": empty_summary(), "assembly_checks": []}
        raise AssertionError(f"Unexpected tool call: {service}.{tool}")


class FailingServices(FakeServices):
    async def call(self, service, tool, arguments):
        raise ToolError(f"{service}.{tool}", {"message": "simulated native failure"})


def valid_report(path: Path, solid_candidates=None, isolated_surface_ids=None, defects=None) -> dict:
    optional = {"native_solid_volume", "native_surface_identity"}
    checks = []
    for name in CHECK_NAMES:
        if name in optional:
            checks.append({"name": name, "status": "not_checked", "required": False,
                           "applicable": False, "reason": "not applicable in fixture"})
        else:
            checks.append({"name": name, "status": "passed", "required": True,
                           "applicable": True, "reason": "fixture"})
    isolated = list(isolated_surface_ids or [])
    return {"success": True, "geometry_valid": not isolated and not defects,
            "summary": empty_summary(), "model_path": str(path), "model_sha256": fingerprint(path),
            "model_context": {}, "validation_scope": list(CHECK_NAMES), "checks": checks,
            "gap_groups": [], "isolated_surface_ids": isolated, "duplicate_surface_ids": [],
            "solid_candidates": list(solid_candidates or []), "errors": [], "defects": list(defects or []),
            "line_owners": [], "surface_owners": [{"id": 20, "bbox": [0, 0, 0, 1, 1, 1], "area": 1.0}]}


class OrderedServices(FakeServices):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls = []
        self.scan_count = 0
        self.candidate = {"component_id": 1, "surface_ids": [10]}

    async def call(self, service, tool, arguments):
        self.calls.append(f"{service}.{tool}")
        if (service, tool) == ("cad_io", "save_model"):
            output = Path(arguments["output_path"])
            output.write_bytes(b"initial-hm")
            return {"success": True, "model_path": str(output), "model_sha256": fingerprint(output),
                    "data": empty_summary()}
        if (service, tool) == ("geom_check", "scan_geometry"):
            self.scan_count += 1
            path = Path(arguments["model_path"])
            if self.scan_count == 1:
                return valid_report(path, solid_candidates=[self.candidate], isolated_surface_ids=[20],
                                    defects=[{"type": "surplus_surface", "surface_id": 20, "severity": "defect"}])
            if self.scan_count == 2:
                return valid_report(path, solid_candidates=[self.candidate])
            return valid_report(path)
        if (service, tool) == ("geom_repair", "apply_repair_plan"):
            output = Path(arguments["output_path"])
            output.write_bytes(b"repaired-hm")
            return {"success": True, "model_path": str(output), "model_sha256": fingerprint(output),
                    "data": {"deleted_surface_ids": [20], "created_surface_ids": [], "patches": [],
                             "summary": empty_summary()}}
        if (service, tool) == ("geom_repair", "create_solids"):
            output = Path(arguments["output_path"])
            output.write_bytes(b"solid-hm")
            return {"success": True, "model_path": str(output), "model_sha256": fingerprint(output),
                    "data": {"created_solid_ids": [30], "summary": empty_summary()}}
        if (service, tool) == ("cad_io", "organize_components"):
            output = Path(arguments["output_path"])
            output.write_bytes(b"organized-hm")
            return {"success": True, "changed": True, "model_path": str(output),
                    "model_sha256": fingerprint(output), "data": {"summary": empty_summary()},
                    "merge_plan": [{"target_name": "part"}], "deleted_empty_component_ids": [],
                    "classification": {"status": "passed"}, "assembly_checks": {}}
        if (service, tool) == ("cad_io", "load_model"):
            return {"success": True, "data": empty_summary(), "assembly_checks": []}
        raise AssertionError(f"Unexpected tool call: {service}.{tool}")


class WorkflowOrderTests(unittest.TestCase):
    def test_repair_then_solids_then_merge_then_post_merge_scan(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "part.hm"
            source.write_bytes(b"original-hm")
            services = OrderedServices()
            result = asyncio.run(WorkflowRunner(Config(), client_factory=lambda *a, **k: services).run(str(source)))
            self.assertEqual(result["status"], "passed")
            self.assertEqual(services.calls, [
                "cad_io.save_model",
                "geom_check.scan_geometry",
                "geom_repair.apply_repair_plan",
                "geom_check.scan_geometry",
                "geom_repair.create_solids",
                "geom_check.scan_geometry",
                "cad_io.organize_components",
                "geom_check.scan_geometry",
                "cad_io.load_model",
                "geom_check.scan_geometry",
            ])


class InPlaceRunnerTests(unittest.TestCase):
    def _source(self, folder: Path, name: str = "part.hm", content: bytes = b"original-hm") -> Path:
        path = folder / name
        path.write_bytes(content)
        return path

    def test_default_mode_still_copies_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as folder:
            source = self._source(Path(folder))
            result = asyncio.run(WorkflowRunner(Config(), client_factory=FakeServices).run(
                str(source), classify_only=True))
            self.assertEqual(result["status"], "passed")
            self.assertFalse(result["in_place"])
            self.assertEqual(source.read_bytes(), b"original-hm")
            self.assertEqual(Path(result["final_model_path"]).read_bytes(), b"validated-hm")
            self.assertNotEqual(Path(result["final_model_path"]), source)

    def test_in_place_success_replaces_source_after_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            source = self._source(Path(folder))
            before = fingerprint(source)
            result = asyncio.run(WorkflowRunner(Config(), client_factory=FakeServices).run(
                str(source), classify_only=True, in_place_hm=True))
            self.assertEqual(result["status"], "passed")
            self.assertTrue(result["in_place"])
            self.assertEqual(result["final_model_path"], str(source))
            self.assertEqual(result["input_sha256_before"], before)
            self.assertEqual(result["input_sha256_after"], fingerprint(source))
            self.assertEqual(source.read_bytes(), b"validated-hm")
            self.assertFalse(Path(result["work_dir"]).exists())

    def test_in_place_failure_preserves_original_and_removes_generated_files(self):
        with tempfile.TemporaryDirectory() as folder:
            source = self._source(Path(folder))
            before = fingerprint(source)
            result = asyncio.run(WorkflowRunner(Config(), client_factory=FailingServices).run(
                str(source), classify_only=True, in_place_hm=True))
            self.assertEqual(result["status"], "failed")
            self.assertTrue(result["original_preserved"])
            self.assertEqual(result["input_sha256_before"], before)
            self.assertEqual(result["input_sha256_after"], before)
            self.assertEqual(source.read_bytes(), b"original-hm")
            self.assertIsNone(result["final_model_path"])
            self.assertFalse(Path(result["work_dir"]).exists())

    def test_in_place_cancel_preserves_original(self):
        with tempfile.TemporaryDirectory() as folder:
            source = self._source(Path(folder))
            before = fingerprint(source)
            runner = WorkflowRunner(Config(), client_factory=FakeServices)
            runner.cancel()
            result = asyncio.run(runner.run(str(source), classify_only=True, in_place_hm=True))
            self.assertEqual(result["status"], "cancelled")
            self.assertTrue(result["original_preserved"])
            self.assertEqual(result["input_sha256_after"], before)
            self.assertEqual(source.read_bytes(), b"original-hm")
            self.assertFalse(Path(result["work_dir"]).exists())

    def test_in_place_cancel_during_commit_preserves_original(self):
        with tempfile.TemporaryDirectory() as folder:
            source = self._source(Path(folder))
            before = fingerprint(source)
            runner = WorkflowRunner(Config(), client_factory=FakeServices)
            original_commit = WorkContext.commit_in_place

            def cancel_then_commit(context, *args, **kwargs):
                runner.cancel()
                return original_commit(context, *args, **kwargs)

            with patch.object(WorkContext, "commit_in_place", cancel_then_commit):
                result = asyncio.run(runner.run(str(source), classify_only=True, in_place_hm=True))
            self.assertEqual(result["status"], "cancelled")
            self.assertTrue(result["original_preserved"])
            self.assertEqual(result["input_sha256_after"], before)
            self.assertEqual(source.read_bytes(), b"original-hm")
            self.assertIsNone(result["final_model_path"])
            self.assertFalse(Path(result["work_dir"]).exists())

    def test_in_place_rejects_step_before_creating_a_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            source = self._source(Path(folder), name="part.stp", content=b"step-bytes")
            result = asyncio.run(WorkflowRunner(Config(), client_factory=FakeServices).run(
                str(source), in_place_hm=True))
            self.assertEqual(result["status"], "failed")
            self.assertIn("only accepts .hm", result["errors"][0]["message"])
            self.assertEqual(source.read_bytes(), b"step-bytes")
            self.assertIsNone(result["final_model_path"])


class DefectSignatureTests(unittest.TestCase):
    def test_gap_signature_ignores_content_bound_defect_id(self):
        first = gap([5, 4, 3, 2], "aaa")
        second = gap([2, 3, 4, 5], "bbb")
        self.assertEqual(defect_signature(first), defect_signature(second))

    def test_rehashed_existing_defects_are_not_new(self):
        before = {"defects": [gap([1, 2, 3, 4], "a"), surplus(9, "s")]}
        after = {"defects": [gap([1, 2, 3, 4], "b"), surplus(9, "s2")]}
        self.assertFalse(introduces_defect(before, after))

    def test_a_different_gap_or_surface_is_new(self):
        before = {"defects": [gap([1, 2, 3, 4], "a")]}
        after = {"defects": [gap([1, 2, 3, 4], "b"), gap([7, 8, 9, 10], "c", component_id=61)]}
        self.assertTrue(introduces_defect(before, after))


if __name__ == "__main__":
    unittest.main()
