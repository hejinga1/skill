"""Filesystem guards: fingerprinting, atomic copy, and workspace confinement."""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from geom_clean.paths import WorkContext, atomic_copy, fingerprint


class FingerprintTests(unittest.TestCase):
    def test_same_content_same_hash_and_detects_change(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model.hm"
            path.write_bytes(b"hypermesh-bytes")
            first = fingerprint(path)
            self.assertEqual(first, fingerprint(path))
            path.write_bytes(b"hypermesh-bytes!")
            self.assertNotEqual(first, fingerprint(path))


class AtomicCopyTests(unittest.TestCase):
    def test_replaces_destination(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.hm"
            source.write_bytes(b"data")
            destination = root / "out.hm"
            atomic_copy(source, destination)
            self.assertEqual(destination.read_bytes(), b"data")

    def test_rejects_symlink_destination(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.hm"
            source.write_bytes(b"data")
            destination = root / "out.hm"
            destination.write_bytes(b"old")
            link = root / "link.hm"
            try:
                link.symlink_to(destination)
            except OSError as error:  # Windows without developer mode cannot create links.
                self.skipTest(f"symlink creation unavailable: {error}")
            with self.assertRaises(ValueError):
                atomic_copy(source, link)

    def test_same_source_and_destination_is_a_noop(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "same.hm"
            path.write_bytes(b"keep")
            atomic_copy(path, path)
            self.assertEqual(path.read_bytes(), b"keep")


class WorkContextTests(unittest.TestCase):
    def _source(self, folder: Path, name: str = "part.stp") -> Path:
        path = folder / name
        path.write_bytes(b"step-bytes")
        return path

    def test_create_requires_supported_nonempty_input(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root)
            context = WorkContext.create(source, output_root=root / "out")
            self.assertTrue(context.work_dir.is_dir())
            self.assertEqual(context.final_path.name, "part.hm")
            bad = root / "notes.txt"
            bad.write_bytes(b"x")
            with self.assertRaises(ValueError):
                WorkContext.create(bad)

    def test_default_task_directory_is_source_sibling_with_mmdd_hhmm(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root)
            context = WorkContext.create(source, now=datetime(2026, 11, 22, 17, 40))
            self.assertEqual(context.work_dir.parent, root)
            self.assertEqual(context.work_dir.name, "part_1122_1740")
            self.assertEqual(context.final_path, context.work_dir / "part.hm")
            again = WorkContext.create(source, now=datetime(2026, 11, 22, 17, 40))
            self.assertEqual(again.work_dir.name, "part_1122_1740_01")

    def test_path_rejects_artifacts_outside_the_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root)
            context = WorkContext.create(source, output_root=root / "out")
            with self.assertRaises(ValueError):
                context.path("../escape.hm")
            with self.assertRaises(ValueError):
                context.path(str(source))

    def test_accept_only_takes_a_nonempty_hm_inside_the_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root)
            context = WorkContext.create(source, output_root=root / "out")
            outside = root / "elsewhere.hm"
            outside.write_bytes(b"hm")
            with self.assertRaises(ValueError):
                context.accept(outside)
            empty = context.path("empty.hm")
            empty.write_bytes(b"")
            with self.assertRaises(ValueError):
                context.accept(empty)
            good = context.path("step.hm")
            good.write_bytes(b"hm-bytes")
            context.accept(good)
            self.assertEqual(context.current, good)

    def test_finalize_moves_the_last_model_and_cleanup_verifies_the_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root)
            context = WorkContext.create(source, output_root=root / "out")
            saved = context.path("step.hm")
            saved.write_bytes(b"hm-bytes")
            context.accept(saved)
            context.finalize()
            self.assertTrue(context.final_path.is_file())
            errors = context.cleanup()
            self.assertEqual(errors, [])

    def test_cleanup_reports_a_changed_original_input(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root)
            context = WorkContext.create(source, output_root=root / "out")
            saved = context.path("step.hm")
            saved.write_bytes(b"hm-bytes")
            context.accept(saved)
            context.finalize()
            source.write_bytes(b"tampered")
            errors = context.cleanup()
            self.assertTrue(any("Original input content changed" in error for error in errors))

    def test_cleanup_removes_audit_and_unexpected_workspace_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root)
            context = WorkContext.create(source, output_root=root / "out")
            saved = context.path("step.hm")
            saved.write_bytes(b"hm-bytes")
            context.accept(saved)
            context.finalize()
            audit = context.work_dir / "audit"
            audit.mkdir()
            (audit / "operations.jsonl").write_text("{}\n", encoding="utf-8")
            leftover = context.work_dir / "unexpected.txt"
            leftover.write_bytes(b"x")
            errors = context.cleanup()
            self.assertEqual(errors, [])
            self.assertFalse(audit.exists())
            self.assertFalse(leftover.exists())
            self.assertTrue(context.final_path.is_file())

    def test_in_place_requires_hm_and_rejects_an_output_root(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            step = self._source(root, "part.stp")
            with self.assertRaisesRegex(ValueError, "only accepts .hm"):
                WorkContext.create(step, in_place_hm=True)
            hm = self._source(root, "part.hm")
            with self.assertRaisesRegex(ValueError, "alternate output root"):
                WorkContext.create(hm, output_root=root / "out", in_place_hm=True)

    def test_in_place_commit_replaces_original_and_removes_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root, "part.hm")
            source.write_bytes(b"original-hm")
            context = WorkContext.create(source, now=datetime(2026, 12, 14, 10, 0), in_place_hm=True)
            saved = context.path("part.hm")
            saved.write_bytes(b"validated-hm")
            context.accept(saved)
            context.finalize()
            original_sha256 = context.source_sha256
            before, after = context.commit_in_place()
            self.assertEqual(before, original_sha256)
            self.assertEqual(after, fingerprint(source))
            self.assertEqual(source.read_bytes(), b"validated-hm")
            self.assertTrue(context.in_place_committed)
            self.assertFalse(context.work_dir.exists())

    def test_in_place_cleanup_failure_keeps_original_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root, "part.hm")
            source.write_bytes(b"original-hm")
            context = WorkContext.create(source, in_place_hm=True)
            saved = context.path("part.hm")
            saved.write_bytes(b"validated-hm")
            context.accept(saved)
            context.finalize()
            with patch.object(context, "cleanup", return_value=["simulated cleanup failure"]):
                with self.assertRaisesRegex(OSError, "simulated cleanup failure"):
                    context.commit_in_place()
            self.assertEqual(source.read_bytes(), b"original-hm")
            self.assertFalse(context.in_place_committed)
            self.assertFalse(list(root.glob(".geom-clean-inplace-*.tmp")))

    def test_in_place_cancel_after_cleanup_keeps_original_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root, "part.hm")
            source.write_bytes(b"original-hm")
            context = WorkContext.create(source, in_place_hm=True)
            saved = context.path("part.hm")
            saved.write_bytes(b"validated-hm")
            context.accept(saved)
            context.finalize()
            original_cleanup = context.cleanup
            state = {"cleaned": False}

            def cleanup(*args, **kwargs):
                errors = original_cleanup(*args, **kwargs)
                state["cleaned"] = True
                return errors

            def cancel_check():
                if state["cleaned"]:
                    raise RuntimeError("cancelled")

            with patch.object(context, "cleanup", side_effect=cleanup):
                with self.assertRaisesRegex(RuntimeError, "cancelled"):
                    context.commit_in_place(cancel_check=cancel_check)
            self.assertEqual(source.read_bytes(), b"original-hm")
            self.assertFalse(context.in_place_committed)
            self.assertFalse(context.work_dir.exists())
            self.assertFalse(list(root.glob(".geom-clean-inplace-*.tmp")))

    def test_in_place_failure_cleanup_removes_generated_hm(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root, "part.hm")
            source.write_bytes(b"original-hm")
            context = WorkContext.create(source, in_place_hm=True)
            saved = context.path("part.hm")
            saved.write_bytes(b"validated-hm")
            context.accept(saved)
            context.finalize()
            self.assertEqual(context.cleanup(keep_final=False), [])
            self.assertEqual(source.read_bytes(), b"original-hm")
            self.assertFalse(context.work_dir.exists())

    def test_preserve_keeps_a_registered_artifact_silent(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root)
            context = WorkContext.create(source, output_root=root / "out")
            saved = context.path("step.hm")
            saved.write_bytes(b"hm-bytes")
            context.accept(saved)
            context.finalize()
            audit = context.work_dir / "audit"
            audit.mkdir()
            (audit / "operations.jsonl").write_text("{}\n", encoding="utf-8")
            context.preserve(audit)
            self.assertEqual(context.cleanup(), [])
            self.assertTrue((audit / "operations.jsonl").is_file())

    def test_preserve_rejects_non_workspace_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._source(root)
            context = WorkContext.create(source, output_root=root / "out")
            with self.assertRaises(ValueError):
                context.preserve(source)
            with self.assertRaises(ValueError):
                context.preserve(root / "elsewhere.txt")


if __name__ == "__main__":
    unittest.main()
