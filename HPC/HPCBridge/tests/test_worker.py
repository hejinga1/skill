"""Monitor is independent of Feishu and never submits jobs."""
import json
from pathlib import Path
from unittest.mock import patch

from hpcbridge import store, worker
from test_api import service, prepare, submit


def test_all_personal_batches_are_monitored_without_feishu(service):
    api, backend, _, _ = service
    submitted = submit(api, prepare(api))
    for remote in backend.remotes.values():
        remote.status = "COMPLETED"
    assert worker.poll_once(api)["settled_batches"] == 1
    result = api.call("hpc_submission_result", {"submission_id": submitted["data"]["submission_id"]})
    assert result["status"] == "finished" and result["data"]["solver_status"] == "unknown"
    assert api.call("hpc_notification_status")["data"]["events"][0]["delivered"] is False
    assert backend.submissions == 1
    assert worker.poll_once(api)["settled_batches"] == 0


def test_failed_job_exposes_bounded_failure_evidence(service):
    api, backend, _, _ = service
    submitted = submit(api, prepare(api))
    sid = submitted["data"]["submission_id"]
    current = api.call("hpc_submission_result", {"submission_id": sid})["data"]["jobs"][0]
    job_id, directory = current["job_id"], current["submission_directory"]
    for remote in backend.remotes.values():
        remote.status = "FAILED"
    backend.artifacts[(directory, "slurm-" + job_id + ".out")] = (
        b"/var/spool/slurm/d/job" + job_id.encode() + b"/slurm_script: line 6: abaqus: command not found\n")
    assert worker.poll_once(api)["settled_batches"] == 1
    result = api.call("hpc_submission_result", {"submission_id": sid})
    evidence = result["data"]["failure_evidence"][current["item_id"]]
    assert evidence["categories"] == ["environment_command"]
    assert result["next_action"]["type"] == "resolve_absolute_executable"
    assert result["data"]["jobs"][0]["log_plan"]["output"] == "slurm-%j.out"


def test_unknown_submission_keeps_monitor_open(service):
    api, backend, _, _ = service
    backend.network_mode = "before_receipt"
    uncertain = submit(api, prepare(api))
    assert worker.poll_once(api)["settled_batches"] == 0
    assert not list((api.config.state / "outbox").glob("*.json"))
    assert backend.submissions == 1


def test_notify_retry_reuses_event_id_and_not_solver_success(service):
    api, backend, _, _ = service
    submit(api, prepare(api))
    for remote in backend.remotes.values():
        remote.status = "COMPLETED"
    worker.poll_once(api)
    calls = []
    def failed(principal, identifier, payload):
        calls.append(identifier)
        raise OSError("delivery unconfirmed")
    assert worker.dispatch_outbox(api, failed) == 0
    path = next((api.config.state / "outbox").glob("*.json"))
    event = json.loads(path.read_text()); event["next_attempt"] = 0
    path.write_text(json.dumps(event))
    def sent(principal, identifier, payload):
        assert payload["data"]["solver_status"] == "unknown"
        calls.append(identifier)
        return True
    assert worker.dispatch_outbox(api, sent) == 1
    assert calls[0] == calls[1]
    assert worker.dispatch_outbox(api, sent) == 0
