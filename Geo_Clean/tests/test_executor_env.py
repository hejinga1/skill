"""Executor environment and cancellation; no HyperMesh subprocess is started."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from geom_clean.config import Config
from geom_clean.hypermesh_executor import (
    BOOTSTRAP_MARKER,
    HyperMeshError,
    HyperMeshExecutor,
    file_contains_marker,
    hmbatch_environment,
    transient_startup_failure,
)


class CancelTests(unittest.TestCase):
    def test_cancel_file_stops_the_operation(self):
        with tempfile.TemporaryDirectory() as folder:
            cancel = Path(folder) / "cancel"
            cancel.write_text("cancel", encoding="ascii")
            with patch.dict(os.environ, {"GEOM_CLEAN_CANCEL_FILE": str(cancel)}):
                with self.assertRaises(HyperMeshError) as raised:
                    HyperMeshExecutor.check_cancelled("scan")
            self.assertTrue(raised.exception.detail.get("cancelled"))

    def test_no_cancel_file_means_no_cancellation(self):
        with patch.dict(os.environ, {"GEOM_CLEAN_CANCEL_FILE": ""}):
            HyperMeshExecutor.check_cancelled("scan")


class EnvironmentTests(unittest.TestCase):
    def test_environment_points_at_the_hwdesktop_installation(self):
        with tempfile.TemporaryDirectory() as folder:
            desktop = Path(folder) / "hwdesktop"
            exe = desktop / "hm" / "bin" / "win64" / "hmbatch.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"exe")
            library = desktop / "hw" / "tcl" / "tcl8.6" / "win64" / "lib" / "tcl8.6"
            library.mkdir(parents=True)
            scratch = Path(folder) / "scratch"
            scratch.mkdir()
            env = hmbatch_environment(exe, scratch)
        self.assertEqual(env["ALTAIR_HOME"], str(desktop))
        self.assertEqual(env["HW_ROOTDIR"], str(desktop))
        self.assertTrue(env["PATH"].startswith(str(desktop / "hm/bin/win64")))
        self.assertEqual(env["TCL_LIBRARY"], str(library))
        for key in ("TMP", "TEMP", "TMPDIR"):
            self.assertEqual(env[key], str(scratch))


class StagingTests(unittest.TestCase):
    def test_batch_directory_removes_itself(self):
        executor = HyperMeshExecutor(Config.load())
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with executor.batch_directory(root, "scan") as name:
                self.assertTrue(Path(name).is_dir())
            self.assertFalse(Path(name).exists())

    def test_native_lock_is_exclusive_within_the_process(self):
        config = Config.load().model_copy(update={"lock_timeout_seconds": 1})
        executor = HyperMeshExecutor(config)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with executor.native_lock(root):
                other = HyperMeshExecutor(config)
                with self.assertRaises(HyperMeshError):
                    with other.native_lock(root):
                        pass

    def test_native_lock_serializes_sequential_holders(self):
        executor = HyperMeshExecutor(Config.load())
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with executor.native_lock(root):
                pass
            with executor.native_lock(root):
                pass


class StartupRetryTests(unittest.TestCase):
    def test_only_banner_only_nonzero_exits_are_retried(self):
        self.assertTrue(transient_startup_failure(1, False, False))
        self.assertFalse(transient_startup_failure(1, True, False))
        self.assertFalse(transient_startup_failure(0, False, False))
        self.assertFalse(transient_startup_failure(1, False, True))

    def test_marker_scan_finds_bootstrap_before_a_long_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "native.log"
            log.write_bytes(BOOTSTRAP_MARKER.encode("ascii") + b"\n" + b"x" * 20000)
            self.assertTrue(file_contains_marker(log, BOOTSTRAP_MARKER))

    def test_marker_scan_handles_a_marker_split_across_chunks(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "native.log"
            marker = BOOTSTRAP_MARKER.encode("ascii")
            log.write_bytes(b"x" * (64 * 1024 - 5) + marker + b"tail")
            self.assertTrue(file_contains_marker(log, BOOTSTRAP_MARKER))


class HiddenProcessTests(unittest.TestCase):
    def test_windows_spawns_hidden_without_a_console_window(self):
        from geom_clean.hypermesh_executor import hidden_process

        flags = hidden_process()
        if os.name == "nt":
            self.assertIn("startupinfo", flags)
            self.assertIn("creationflags", flags)
        else:
            self.assertEqual(flags, {"start_new_session": True})


if __name__ == "__main__":
    unittest.main()
