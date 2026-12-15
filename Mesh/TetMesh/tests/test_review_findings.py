"""Regression tests for the 2026-11-16 review findings.

Fully offline: process identity, native launches and entity queries use
controlled stand-ins; no CAE software is started. See docs/REVIEW-2026-11-16.md.
"""
import json
import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from tet_mesh_opt import executor, worker
from tet_mesh_opt.api import API
from tet_mesh_opt.config import Config
from tet_mesh_opt.contracts import native_parameters
from tet_mesh_opt.store import Store
from tet_mesh_opt.util import digest

try:
    import tkinter
except ImportError:
    tkinter = None


@contextmanager
def isolated_env():
    """Strip TET_MESH_OPT_* so each test resolves paths from its own temp home."""
    tempfile.gettempdir()  # prime the cache before the environment is stripped
    with patch.dict(os.environ, {key: value for key, value in os.environ.items()
                     if not key.startswith("TET_MESH_OPT_")}, clear=True):
        yield


class OrphanRecovery(unittest.TestCase):
    def test_failed_job_with_pending_cleanup_is_recovered(self):
        with tempfile.TemporaryDirectory() as folder, isolated_env():
            root = Path(folder)
            store = Store(root)
            store.create("failed_cleanup", "generate", {"job_directory": str(root)}, {})
            store.finish("failed_cleanup", {"status": "failed", "cleanup_required": True})
            with patch.object(worker, "recover_native") as recover:
                worker.reap_orphans(store, "new_job")
                self.assertEqual(recover.call_count, 1)
            job = store.get("failed_cleanup")
            self.assertFalse(job["result"]["cleanup_required"])

    def test_completed_jobs_are_never_recovered(self):
        with tempfile.TemporaryDirectory() as folder, isolated_env():
            root = Path(folder)
            store = Store(root)
            store.create("done", "generate", {"job_directory": str(root)}, {})
            store.finish("done", {"status": "completed"})
            with patch.object(worker, "recover_native") as recover:
                worker.reap_orphans(store, "new_job")
                self.assertEqual(recover.call_count, 0)


class DeadMonitorRecovery(unittest.TestCase):
    def test_dead_monitor_terminates_recorded_owned_child(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "n").mkdir()
            (root / "n/native-process.json").write_text(json.dumps({"pid": 300, "identity": "3000"}))
            (root / "runner_processes.log").write_text(
                "root=100 job=owned\nowned=200 name=hwx.exe birth=504911232000012345\n")
            original = executor.stop_monitors
            with patch.object(executor, "process_identity",
                    side_effect=lambda pid: "12345" if pid == 200 else None), \
                 patch.object(executor, "terminate_owned") as terminate, \
                 patch.object(executor, "stop_monitors",
                    side_effect=lambda directory: original(directory, timeout=0.01)):
                error = None
                try:
                    executor.recover_native(root)
                except executor.NativeError as exc:
                    error = exc
            # The recorded live child must be terminated directly instead of being
            # stranded until the STOPPED timeout. The stub cannot die, so a residual
            # PROCESS_CLEANUP_FAILED is expected; direct termination is the fix.
            terminated = [call.args[0] for call in terminate.call_args_list]
            self.assertIn(200, terminated)
            if error is not None:
                self.assertEqual(error.code, "PROCESS_CLEANUP_FAILED")


class OwnerlessStartupLease(unittest.TestCase):
    def test_expired_lease_ownerless_job_is_recovered(self):
        with tempfile.TemporaryDirectory() as folder, isolated_env():
            config = Config.load(folder)
            root = Path(config.runtime_directory)
            store = Store(root)
            store.create("no_owner", "generate", {"job_directory": str(root)}, config.dump())
            with store.connection() as conn:
                conn.execute("UPDATE jobs SET created='2000-01-01T00:00:00+00:00',"
                             "updated='2000-01-01T00:00:00+00:00' WHERE id='no_owner'")
            observed = API(folder).observe("no_owner")
            self.assertEqual(observed["status"], "interrupted")
            with patch.object(worker, "recover_native") as recover:
                worker.reap_orphans(store, "new_job")
                self.assertEqual(recover.call_count, 1)

    def test_fresh_ownerless_job_is_left_alone(self):
        # A worker may still be claiming the job inside the startup lease.
        with tempfile.TemporaryDirectory() as folder, isolated_env():
            config = Config.load(folder)
            root = Path(config.runtime_directory)
            store = Store(root)
            store.create("starting", "generate", {"job_directory": str(root)}, config.dump())
            observed = API(folder).observe("starting")
            self.assertEqual(observed["status"], "queued")
            with patch.object(worker, "recover_native") as recover:
                worker.reap_orphans(store, "new_job")
                self.assertEqual(recover.call_count, 0)


class LockTimeUpgrade(unittest.TestCase):
    def test_code_upgrade_while_waiting_for_lock_is_refused(self):
        with tempfile.TemporaryDirectory() as folder, isolated_env():
            config = Config.load(folder)
            store = Store(config.runtime_directory)
            root = Path(folder)
            source = root / "input.hm"
            source.write_bytes(b"isolated review placeholder")
            request = {"code_sha256": "old", "frozen_input": str(source),
                "input_sha256": digest(source), "job_directory": str(root),
                "input_model_path": str(source), "parameters": native_parameters({}, config),
                "arguments": {}, "output_hm_path": None}
            job = {"id": "queued_version", "operation": "generate", "request": request,
                "config": config.dump()}
            store.create(job["id"], job["operation"], request, config.dump())
            state = {"hash": "old", "native_called": False}

            @contextmanager
            def lock_after_upgrade(*args):
                state["hash"] = "new"
                yield

            class RecordedExecutor:
                def __init__(self, *args):
                    pass

                def execute(self, *args):
                    state["native_called"] = True
                    return {"status": "failed", "saved": False}

            with patch.object(worker, "code_digest", side_effect=lambda: state["hash"]), \
                 patch.object(worker, "file_lock", lock_after_upgrade), \
                 patch.object(worker, "reap_orphans"), \
                 patch.object(worker, "Executor", RecordedExecutor):
                with self.assertRaises(worker.NativeError) as failed:
                    worker.execute_job(store, job)
            self.assertEqual(failed.exception.code, "CODE_VERSION_CHANGED")
            self.assertFalse(state["native_called"])


class NativeCleanupFailure(unittest.TestCase):
    def test_cleanup_failure_blocks_acceptance_and_marks_cleanup(self):
        with tempfile.TemporaryDirectory() as folder, isolated_env():
            config = Config.load(folder)
            store = Store(config.runtime_directory)
            root = Path(folder)
            source = root / "input.hm"
            source.write_bytes(b"isolated review placeholder")
            (root / "n").mkdir()
            (root / "n/working.hm").write_bytes(b"checkpoint placeholder")
            (root / "baseline.tcldict").write_bytes(b"baseline placeholder")
            request = {"code_sha256": "fixed", "frozen_input": str(source),
                "input_sha256": digest(source), "job_directory": str(root),
                "input_model_path": str(source), "parameters": native_parameters({}, config),
                "arguments": {"component_ids": [1]}, "output_hm_path": None}
            job = {"id": "native_cleanup", "operation": "generate", "request": request,
                "config": config.dump()}
            store.create(job["id"], job["operation"], request, config.dump())
            calls = []

            class CleanupFailureExecutor:
                def __init__(self, *args):
                    pass

                def execute(self, operation, *args):
                    calls.append(operation)
                    if operation == "generate":
                        return {"status": "partial", "success": False, "saved": True,
                            "generation_status": "failed", "optimization_status": "not_requested",
                            "effective_components": [1], "error_code": "NEWTETMESH CLEANUP_FAILED"}
                    return {"status": "completed", "success": True, "preservation_passed": True,
                        "quality_passed": True, "log_path": "isolated-review-log"}

            with patch.object(worker, "code_digest", return_value="fixed"), \
                 patch.object(worker, "reap_orphans"), \
                 patch.object(worker, "Executor", CleanupFailureExecutor):
                result = worker.execute_job(store, job)
            self.assertEqual(calls, ["generate"])
            self.assertEqual(result["status"], "failed")
            self.assertTrue(result["cleanup_required"])
            self.assertEqual(result["error_code"], "PROCESS_CLEANUP_FAILED")


class CancelClaimRace(unittest.TestCase):
    def test_cancel_after_claim_marks_running_cancellation(self):
        with tempfile.TemporaryDirectory() as folder, isolated_env():
            store = Store(folder)
            store.create("cancel_race", "inspect", {}, {})
            original = store.connection
            triggered = [False]

            class Row:
                def __init__(self, row):
                    self.row = row

                def fetchone(self):
                    return self.row

            class Connection:
                def __init__(self, connection):
                    self.connection = connection

                def execute(self, sql, args=()):
                    cursor = self.connection.execute(sql, args)
                    if sql.startswith("SELECT status FROM jobs") and not triggered[0]:
                        snapshot = cursor.fetchone()
                        triggered[0] = True
                        Store(folder).claim("cancel_race", 123, "owner")
                        return Row(snapshot)
                    return cursor

            @contextmanager
            def racing_connection():
                with original() as connection:
                    yield Connection(connection)

            with patch.object(store, "connection", racing_connection):
                requested = store.cancel("cancel_race")
            row = Store(folder).get("cancel_race")
            self.assertTrue(requested)
            self.assertEqual(row["status"], "running")
            self.assertEqual(row["cancel"], 1)


@unittest.skipIf(tkinter is None, "Optional Tcl interpreter is unavailable")
class DuplicateTetRejection(unittest.TestCase):
    def test_duplicate_tet4_is_not_a_valid_mesh(self):
        tcl = tkinter.Tcl()
        tcl.call("source", "-encoding", "utf-8", str(executor.RESOURCES / "codec.tcl"))
        tcl.call("source", "-encoding", "utf-8", str(executor.RESOURCES / "model.tcl"))
        tcl.eval("""
            namespace eval ::NewTetmesh {}
            proc ::NewTetmesh::CheckCancelled {} {return}
            proc ::TetMeshOpt::ComponentIds {type id} {return {1 2}}
            proc ::*createmark {args} {return}
            proc ::hm_getelemcheckelems {args} {return {}}
            proc ::hm_getvalue {type selector field} {
                set id [string range $selector 3 end]
                set data [string range $field 9 end]
                if {$type eq "elems"} {
                    switch $data {
                        nodes {return {1 2 3 4}}
                        config {return 204}
                        shortestaltitude {return 0.5773502691896257}
                        shortestside {return 1.0}
                        largestfacearea {return 0.8660254037844386}
                        volume {return 0.16666666666666666}
                    }
                }
                set positions {{0 0 0} {1 0 0} {0 1 0} {0 0 1}}
                return [lindex $positions [expr {$id-1}] [lsearch {x y z} $data]]
            }
            set ::TetMeshOpt::Args {minimum_size 0.025 minimum_collapse 0.1 maximum_size 2.5 jacobian 0.7 volume_tolerance 0.02 element_size 0.5}
            set duplicate_result [::TetMeshOpt::Quality 1]
        """)
        self.assertEqual(tcl.eval("dict get $duplicate_result passed"), "0")
        self.assertEqual(tcl.eval("dict get $duplicate_result element_count"), "2")
        self.assertEqual(tcl.eval("dict get $duplicate_result duplicate_elements"), "1")
        self.assertEqual(tcl.eval("dict get $duplicate_result nonmanifold_faces"), "0")


if __name__ == "__main__":
    unittest.main()
