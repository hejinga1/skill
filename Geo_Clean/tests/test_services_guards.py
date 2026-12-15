"""Services guards: every mutation requires checked IDs, a matching model hash, and a caller workspace."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from geom_clean.caller import AUDIT_FILE, Caller, CallerError
from geom_clean.config import Config
from geom_clean.services import Services, positive_ids


class FakeExecutor:
    """Records native operations; never starts HyperMesh."""

    def __init__(self, result=None):
        self.calls = []
        self.result = result or {"success": True, "model_sha256": "c" * 64, "data": {
            "counts": {"surfs": 3},
            "components": [], "assemblies": [], "assembly_checks": [],
            "summary": {"components": [], "assemblies": []}}}

    def execute(self, operation, model_path=None, arguments=None, output_path=None, expected_sha256=None):
        self.calls.append({"operation": operation, "model_path": str(model_path) if model_path else None,
                           "arguments": arguments, "output_path": str(output_path) if output_path else None,
                           "expected_sha256": expected_sha256})
        return dict(self.result)


class ServiceCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name).resolve()
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.caller = Caller.create("user-a", self.workspace)
        self.config = Config.load()
        self.executor = FakeExecutor()
        self.services = Services(self.config, executor=self.executor, caller=self.caller)
        self.outside = self.root / "outside.hm"
        self.outside.write_bytes(b"hm")

    def tearDown(self):
        self.folder.cleanup()

    def model(self, name: str = "part.hm") -> Path:
        path = self.workspace / name
        path.write_bytes(b"hm-bytes")
        return path

    def output(self, name: str = "out.hm") -> str:
        return str(self.workspace / name)

    def audit_lines(self) -> list[dict]:
        path = self.workspace / "audit" / AUDIT_FILE
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


class NoCallerTests(unittest.TestCase):
    def test_services_refuse_to_run_without_a_verified_caller(self):
        with self.assertRaises(CallerError):
            Services(Config.load(), executor=FakeExecutor())


class ConfinementTests(ServiceCase):
    def test_paths_outside_the_workspace_never_reach_the_executor(self):
        model = self.model()
        for call in (
            lambda: self.services.load_model(str(self.outside)),
            lambda: self.services.save_model(str(model), str(self.outside)),
            lambda: self.services.apply_repair_plan(str(model), str(self.outside), {"delete_surface_ids": [1], "model_sha256": "a" * 64}),
        ):
            with self.assertRaises(CallerError):
                call()
        self.assertEqual(self.executor.calls, [])
        # Refused attempts are audited as failures, never executed.
        self.assertEqual([line["status"] for line in self.audit_lines()], ["failed", "failed", "failed"])
        self.assertEqual({line["operation"] for line in self.audit_lines()},
                         {"load_model", "save_model", "apply_repair_plan"})

    def test_output_may_not_overwrite_the_checked_input(self):
        model = self.model()
        with self.assertRaises(CallerError):
            self.services.save_model(str(model), str(model))
        self.assertEqual(self.executor.calls, [])

    def test_existing_output_is_rejected_before_the_executor(self):
        model = self.model()
        existing = self.workspace / "existing.hm"
        existing.write_bytes(b"old")
        with self.assertRaisesRegex(CallerError, "already exists"):
            self.services.save_model(str(model), str(existing))
        self.assertEqual(self.executor.calls, [])
        self.assertEqual(existing.read_bytes(), b"old")

    def test_every_operation_is_audited_with_caller_and_relative_paths(self):
        model = self.model()
        self.services.save_model(str(model), self.output())
        lines = self.audit_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["caller_id"], "user-a")
        self.assertEqual(lines[0]["operation"], "save_model")
        self.assertEqual(lines[0]["status"], "succeeded")
        self.assertEqual(lines[0]["input"], "part.hm")
        self.assertEqual(lines[0]["output"], "out.hm")
        self.assertNotIn(str(self.root), lines[0]["input"])

    def test_failed_operations_are_audited_and_reraised(self):
        model = self.model()
        with self.assertRaises(ValueError):
            self.services.apply_repair_plan(str(model), self.output(), {"model_sha256": "a" * 64})
        lines = self.audit_lines()
        self.assertEqual(lines[-1]["status"], "failed")
        self.assertIn("error", lines[-1])
        self.assertLessEqual(len(lines[-1]["error"]["message"]), 200)


class PositiveIdTests(unittest.TestCase):
    def test_accepts_unique_positive_integers_only(self):
        self.assertEqual(positive_ids([1, 2, 3]), [1, 2, 3])
        for bad in ([0], [-1], [1, 1], ["1"], [1.0], [True]):
            with self.assertRaises(ValueError):
                positive_ids(bad)


class RepairGuardTests(ServiceCase):
    def test_deletion_and_patching_cannot_be_combined(self):
        model = self.model()
        plan = {"delete_surface_ids": [1], "gap_groups": [{"component_id": 2, "line_ids": [3]}], "model_sha256": "a" * 64}
        with self.assertRaises(ValueError):
            self.services.apply_repair_plan(str(model), self.output(), plan)

    def test_empty_plan_is_rejected(self):
        with self.assertRaises(ValueError):
            self.services.apply_repair_plan(str(self.model()), self.output(), {"model_sha256": "a" * 64})

    def test_gap_groups_may_not_share_boundaries(self):
        plan = {"gap_groups": [{"component_id": 2, "line_ids": [3]}, {"component_id": 2, "line_ids": [3]}], "model_sha256": "a" * 64}
        with self.assertRaises(ValueError):
            self.services.apply_repair_plan(str(self.model()), self.output(), plan)

    def test_only_one_gap_per_saved_model(self):
        plan = {"gap_groups": [{"component_id": 2, "line_ids": [3]}, {"component_id": 4, "line_ids": [5]}], "model_sha256": "a" * 64}
        with self.assertRaises(ValueError):
            self.services.apply_repair_plan(str(self.model()), self.output(), plan)

    def test_plan_requires_the_checked_model_hash(self):
        with self.assertRaises(ValueError):
            self.services.apply_repair_plan(str(self.model()), self.output(), {"delete_surface_ids": [1]})

    def test_valid_single_gap_plan_reaches_the_executor_with_the_hash(self):
        plan = {"gap_groups": [{"component_id": 2, "line_ids": [3]}], "model_sha256": "a" * 64}
        self.services.apply_repair_plan(str(self.model()), self.output(), plan)
        self.assertEqual(self.executor.calls[-1]["operation"], "apply_repair_plan")
        self.assertEqual(self.executor.calls[-1]["expected_sha256"], "a" * 64)
        self.assertEqual(self.executor.calls[-1]["arguments"]["delete_surface_ids"], [])
        self.assertEqual(self.executor.calls[-1]["arguments"]["patch_method"], self.config.repair_policy.patch_method)
        self.assertEqual(self.executor.calls[-1]["arguments"]["stitch_tolerance"], self.config.repair_policy.stitch_tolerance)


class SolidGuardTests(ServiceCase):
    def test_requires_groups_hash_and_single_group(self):
        with self.assertRaises(ValueError):
            self.services.create_solids(str(self.model()), self.output(), [], "a" * 64)
        with self.assertRaises(ValueError):
            self.services.create_solids(str(self.model()), self.output(), [{"component_id": 1, "surface_ids": [2]}], "")
        two = [{"component_id": 1, "surface_ids": [2]}, {"component_id": 3, "surface_ids": [4]}]
        with self.assertRaises(ValueError):
            self.services.create_solids(str(self.model()), self.output(), two, "a" * 64)

    def test_valid_group_reaches_the_executor(self):
        self.services.create_solids(str(self.model()), self.output(), [{"component_id": 1, "surface_ids": [2]}], "b" * 64)
        self.assertEqual(self.executor.calls[-1]["operation"], "create_solids")
        self.assertEqual(self.executor.calls[-1]["expected_sha256"], "b" * 64)


class ImportGuardTests(ServiceCase):
    def test_import_step_rejects_other_suffixes_before_any_native_call(self):
        source = self.workspace / "part.igs"
        source.write_bytes(b"iges")
        with self.assertRaises(CallerError):
            self.services.import_step(str(source), self.output())
        self.assertEqual(self.executor.calls, [])

    def test_import_step_rejects_a_missing_input(self):
        with self.assertRaises(CallerError):
            self.services.import_step(str(self.workspace / "missing.stp"), self.output())


if __name__ == "__main__":
    unittest.main()
