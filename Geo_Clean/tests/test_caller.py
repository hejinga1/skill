"""Caller identity and workspace confinement; no HyperMesh process is started."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from geom_clean.caller import AUDIT_FILE, Caller, CallerError


class CallerCreationTests(unittest.TestCase):
    def test_rejects_missing_or_malformed_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for bad in ("", "  ", "a" * 65, "has space", "sla/sh", "-lead", ".hidden", "id\0"):
                with self.assertRaises(CallerError):
                    Caller.create(bad, root)
            with self.assertRaises(CallerError):
                Caller.create("user-a", root / "missing")

    def test_accepts_a_directory_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            caller = Caller.create("user-a", folder)
            self.assertEqual(caller.caller_id, "user-a")
            self.assertEqual(caller.workspace_root, Path(folder).resolve())


class ConfinementTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name).resolve()
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.caller = Caller.create("user-a", self.workspace)
        self.model = self.workspace / "part.hm"
        self.model.write_bytes(b"hm")
        self.outside = self.root / "outside.hm"
        self.outside.write_bytes(b"hm")

    def tearDown(self):
        self.folder.cleanup()

    def test_accepts_paths_inside_the_workspace(self):
        self.assertEqual(self.caller.resolve_model(str(self.model)), self.model)
        step = self.workspace / "part.stp"
        step.write_bytes(b"step")
        self.assertEqual(self.caller.resolve_input(str(step)), step)

    def test_refuses_paths_outside_the_workspace(self):
        for raw in (str(self.outside), str(self.root / ".." / "ws" / "part.hm")):
            with self.assertRaises(CallerError):
                self.caller.resolve_model(raw)

    def test_refuses_relative_paths(self):
        with self.assertRaises(CallerError):
            self.caller.resolve_model("part.hm")

    def test_refuses_symlink_escaping_the_workspace(self):
        link = self.workspace / "escape.hm"
        try:
            link.symlink_to(self.outside)
        except OSError as error:
            self.skipTest(f"symlink creation unavailable: {error}")
        with self.assertRaises(CallerError):
            self.caller.resolve_model(str(link))

    def test_refuses_wrong_suffixes_and_missing_or_empty_files(self):
        step = self.workspace / "part.stp"
        step.write_bytes(b"step")
        with self.assertRaises(CallerError):
            self.caller.resolve_model(str(step))
        with self.assertRaises(CallerError):
            self.caller.resolve_model(str(self.workspace / "missing.hm"))
        empty = self.workspace / "empty.hm"
        empty.write_bytes(b"")
        with self.assertRaises(CallerError):
            self.caller.resolve_model(str(empty))

    def test_output_stays_inside_and_never_overwrites_the_input(self):
        target = self.caller.resolve_output(str(self.workspace / "out.hm"))
        self.assertEqual(target, self.workspace / "out.hm")
        with self.assertRaises(CallerError):
            self.caller.resolve_output(str(self.workspace / "out.hm"), not_equal_to=target)
        with self.assertRaises(CallerError):
            self.caller.resolve_output(str(self.outside))
        nested = self.caller.resolve_output(str(self.workspace / "nested" / "deep" / "out.hm"))
        self.assertTrue(nested.parent.is_dir())

    def test_output_rejects_an_existing_file(self):
        existing = self.workspace / "existing.hm"
        existing.write_bytes(b"old")
        with self.assertRaisesRegex(CallerError, "already exists"):
            self.caller.resolve_output(str(existing))
        self.assertEqual(existing.read_bytes(), b"old")

    def test_relative_reporting_never_leaves_the_workspace(self):
        self.assertEqual(self.caller.relative(self.model), "part.hm")
        self.assertEqual(self.caller.relative(self.outside), "<outside-workspace>")


class AuditTests(unittest.TestCase):
    def test_records_are_appended_as_bounded_jsonl(self):
        with tempfile.TemporaryDirectory() as folder:
            caller = Caller.create("user-a", folder)
            caller.record({"operation": "scan_geometry", "status": "succeeded", "input": "part.hm",
                           "model_sha256": "a" * 64, "duration_ms": 12})
            caller.record({"operation": "apply_repair_plan", "status": "failed",
                           "error": {"stage": "queue", "message": "x" * 500}})
            lines = (Path(folder) / "audit" / AUDIT_FILE).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        first = json.loads(lines[0])
        self.assertEqual(first["caller_id"], "user-a")
        self.assertEqual(first["operation"], "scan_geometry")
        self.assertNotIn("error", first)
        second = json.loads(lines[1])
        self.assertEqual(len(second["error"]["message"]), 200)
        self.assertEqual(second["error"]["stage"], "queue")


if __name__ == "__main__":
    unittest.main()
