"""Offline regression: all CAE execution uses explicit stand-ins."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from screwmesh.api import API
from screwmesh.config import Config
from screwmesh.core import ScrewMesh, digest, plan_digest
from screwmesh.executor import NativeError, publish_model
from screwmesh.store import Store
from screwmesh.util import file_lock, process_identity
from screwmesh.worker import execute_job


def job_fixture(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"offline placeholder")
    plan = ScrewMesh().plan(source, tmp_path / "out.hm", screw_component_names=["SCREW_A"])
    directory = tmp_path / "job"
    directory.mkdir()
    frozen = directory / "input.hm"
    frozen.write_bytes(source.read_bytes())
    config = Config.load(tmp_path)
    request = {"plan": plan, "frozen_input": str(frozen), "job_directory": str(directory)}
    store = Store(config.runtime_directory)
    job_id = "a" * 24
    store.create(job_id, "run", request, config.dump())
    return store, store.get(job_id)


class FakeExecutor:
    passed = True
    calls = []
    def __init__(self, config, directory, cancelled):
        pass

    def execute(self, operation, source, values, folder):
        self.calls.append(operation)
        if operation == "run":
            output = Path(values["output_path"])
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"fake meshed model")
            Path(values["baseline_path"]).write_text("fake baseline")
            return {"success": True, "saved": True, "meshing_status": "passed"}
        return {"success": True, "reload_passed": self.passed, "structure_passed": True,
                "preservation_passed": True, "quality_passed": True}


def test_structure_tet_worker_requires_independent_reload(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"offline placeholder")
    plan = ScrewMesh().plan(source, tmp_path / "out.hm", structure_component_names=["PLATE"], stage="structure_tet")
    directory = tmp_path / "job"
    directory.mkdir()
    frozen = directory / "input.hm"
    frozen.write_bytes(source.read_bytes())
    config = Config.load(tmp_path)
    request = {"operation": "run", "plan": plan, "frozen_input": str(frozen), "job_directory": str(directory)}
    store = Store(config.runtime_directory)
    store.create("b" * 24, "run", request, config.dump())
    job = store.get("b" * 24)
    plan["external_runtime"] = config.dump()
    plan["plan_id"] = plan_digest(plan)
    request["plan"] = plan
    with store.connection() as conn:
        conn.execute("UPDATE jobs SET request=? WHERE id=?", (json.dumps(request), job["id"]))

    class StructureExecutor(FakeExecutor):
        passed = True
        calls = []
        def execute(self, operation, source, values, folder):
            self.calls.append(operation)
            if operation == "structure_tet":
                output = Path(values["output_path"])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(b"fake optimized model")
                baseline = Path(values["baseline_path"])
                baseline.parent.mkdir(parents=True, exist_ok=True)
                baseline.write_text("fake structure baseline")
                return {"success": True, "saved": True, "meshing_status": "passed", "stage": "structure_tet"}
            return {"success": True, "quality_passed": self.passed, "structure_passed": True,
                    "preservation_passed": True, "reload_passed": True}

    result = execute_job(store, job, StructureExecutor)
    assert StructureExecutor.calls == ["structure_tet", "validate_structure_tet"]
    assert result["success"] and result["validation_status"] == "passed"
    assert result["solver_ready"] is False
    assert Path(result["output_path"]).read_bytes() == b"fake optimized model"


def test_two_process_contract_before_publication(tmp_path):
    store, job = job_fixture(tmp_path)
    FakeExecutor.calls, FakeExecutor.passed = [], True
    result = execute_job(store, job, FakeExecutor)
    assert FakeExecutor.calls == ["run", "validate"]
    assert result["success"] and result["validation_status"] == "passed"
    assert result["solver_ready"] is False
    assert Path(result["output_path"]).read_bytes() == b"fake meshed model"
    assert digest(job["request"]["plan"]["input_path"]) == job["request"]["plan"]["input_sha256"]


def test_validation_failure_never_publishes(tmp_path):
    store, job = job_fixture(tmp_path)
    FakeExecutor.calls, FakeExecutor.passed = [], False
    result = execute_job(store, job, FakeExecutor)
    assert result["status"] == "failed"
    assert not Path(job["request"]["plan"]["output_path"]).exists()
    FakeExecutor.passed = True


def test_explicit_confirmation_before_configuration_or_spawn(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"model")
    plan = ScrewMesh().plan(source, tmp_path / "out.hm", screw_component_names=["SCREW_A"])
    with patch("screwmesh.api.subprocess.Popen") as spawn:
        result = API(tmp_path).call("screwmesh_run", {"plan": plan})
    assert not result["success"] and "confirmation" in result["error"]
    spawn.assert_not_called()
    assert not (tmp_path / ".runtime").exists()


def test_runtime_info_and_plan_are_read_only(tmp_path):
    api = API(tmp_path)
    result = api.call("screwmesh_runtime_info")
    assert result["status"] == "needs_configuration"
    assert len(api.tools()) == 10
    assert not (tmp_path / ".runtime").exists()


def test_atomic_claim_cancel_and_lock(tmp_path):
    store = Store(tmp_path)
    store.create("a" * 24, "run", {}, {})
    assert store.claim("a" * 24, 1, "identity")
    assert not store.claim("a" * 24, 2, "other")
    assert store.cancel("a" * 24)
    assert store.get("a" * 24)["cancel"] == 1
    path = tmp_path / "native.lock"
    with file_lock(path, 1):
        with pytest.raises(TimeoutError):
            with file_lock(path, 0.01):
                pass
    assert process_identity(__import__("os").getpid())


def test_existing_destination_is_not_overwritten(tmp_path):
    source, dest = tmp_path / "source", tmp_path / "out.hm"
    source.write_bytes(b"new")
    dest.write_bytes(b"old")
    with pytest.raises(FileExistsError):
        publish_model(source, dest)
    assert dest.read_bytes() == b"old"


def test_code_upgrade_under_lock_refused(tmp_path):
    store, job = job_fixture(tmp_path)
    with patch("screwmesh.worker.code_digest", side_effect=[job["request"]["plan"]["code_sha256"], "upgraded"]):
        with pytest.raises(NativeError, match="Code changed"):
            execute_job(store, job, FakeExecutor)


def test_invalid_objects_and_job_ids(tmp_path):
    api = API(tmp_path)
    for value in ([], False, ""):
        assert not api.call("screwmesh_runtime_info", value)["success"]
    assert not api.call("screwmesh_job_result", {"job_id": "../../other"})["success"]
    assert not api.call("screwmesh_plan", {"arbitrary_tcl": "exec"})["success"]


def test_publication_temp_collision_preserves_user_file(tmp_path):
    import os
    source = tmp_path / "source"
    source.write_bytes(b"model")
    destination = tmp_path / "out.hm"
    temporary = tmp_path / f"out.hm.{os.getpid()}.tmp"
    temporary.write_bytes(b"owned by somebody else")
    with pytest.raises(FileExistsError):
        publish_model(source, destination)
    assert temporary.read_bytes() == b"owned by somebody else"
    assert not destination.exists()


def test_running_cancel_blocks_native_calls(tmp_path):
    store, job = job_fixture(tmp_path)
    assert store.claim(job["id"], 1, "fake")
    assert store.cancel(job["id"])
    FakeExecutor.calls = []
    with pytest.raises(InterruptedError):
        execute_job(store, job, FakeExecutor)
    assert FakeExecutor.calls == []


def test_cleanup_failure_blocks_validation(tmp_path):
    store, job = job_fixture(tmp_path)
    class BadCleanup(FakeExecutor):
        def execute(self, operation, *args):
            result = super().execute(operation, *args)
            result["cleanup_required"] = True
            return result
    FakeExecutor.calls = []
    with pytest.raises(NativeError) as failure:
        execute_job(store, job, BadCleanup)
    assert failure.value.code == "PROCESS_CLEANUP_FAILED"
    assert FakeExecutor.calls == ["run"]


def test_worker_interruption_after_startup_lease(tmp_path):
    store, job = job_fixture(tmp_path)
    with store.connection() as conn:
        conn.execute("UPDATE jobs SET created='2000-01-01T00:00:00+00:00' WHERE id=?", (job["id"],))
    observed = API(tmp_path).observe(job["id"])
    assert observed["status"] == "interrupted"
    assert observed["result"]["cleanup_required"]


def test_retry_needs_confirmation_and_same_input(tmp_path):
    store, job = job_fixture(tmp_path)
    store.finish(job["id"], {"status": "failed", "success": False})
    api = API(tmp_path)
    assert "confirmation" in api.call("screwmesh_retry_job", {"job_id": job["id"]})["error"]
    Path(job["request"]["plan"]["input_path"]).write_bytes(b"changed")
    result = api.call("screwmesh_retry_job", {"job_id": job["id"], "confirmed": True})
    assert not result["success"] and "changed" in result["error"]


def test_job_submission_freezes_configuration_and_input(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"model")
    api = API(tmp_path)
    plan = ScrewMesh().plan(source, tmp_path / "out.hm", screw_component_names=["SCREW_A"])
    frozen_config = Config(**{**api.config.dump(), "hypermesh_path": "isolated.exe"})
    with patch.object(Config, "preflight", return_value=frozen_config), patch("screwmesh.api.subprocess.Popen") as spawn:
        spawn.return_value.pid = 0
        queued = api.call("screwmesh_run", {"plan": plan, "confirmed": True})
    assert queued["status"] == "queued"
    job = api.store.get(queued["job_id"])
    assert job["config"]["hypermesh_path"] == "isolated.exe"
    assert Path(job["request"]["frozen_input"]).read_bytes() == b"model"
    assert not (tmp_path / "out.hm").exists()
    assert "-m" in spawn.call_args.args[0]
    assert job["owner_pid"] == 0


def test_corrupt_receipt_becomes_interrupted(tmp_path):
    store, job = job_fixture(tmp_path)
    with store.connection() as conn:
        conn.execute("UPDATE jobs SET created='2000-01-01T00:00:00+00:00' WHERE id=?", (job["id"],))
    (Path(job["request"]["job_directory"]) / "result.json").write_text("truncated{")
    assert API(tmp_path).observe(job["id"])["status"] == "interrupted"


def test_real_worker_process_persists_failure_without_native_launch(tmp_path):
    import os
    import subprocess
    import sys
    store, job = job_fixture(tmp_path)
    job["request"]["plan"]["code_sha256"] = "outdated"
    with store.connection() as conn:
        conn.execute("UPDATE jobs SET request=? WHERE id=?", (json.dumps(job["request"]), job["id"]))
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).parents[1] / "src")
    done = subprocess.run([sys.executable, "-m", "screwmesh.worker", "--runtime", str(store.root), "--job-id", job["id"]],
                          env=environment, capture_output=True, text=True, timeout=20)
    assert done.returncode == 0, done.stderr
    reopened = Store(store.root).get(job["id"])
    assert reopened["status"] == "failed"
    assert reopened["result"]["error_code"] == "CODE_VERSION_CHANGED"
    assert (Path(job["request"]["job_directory"]) / "result.json").is_file()
