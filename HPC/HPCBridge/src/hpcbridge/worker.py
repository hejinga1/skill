"""Independent monitor/outbox. Never submits or uploads; unknown jobs remain unresolved."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import time

from .api import API
from . import artifacts, policy, store
from .kernel import executor

TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "NODE_FAIL", "BOOT_FAIL", "OUT_OF_MEMORY", "DEADLINE", "PREEMPTED", "REVOKED"}


def final(value):
    try:
        result = json.loads(value or "null")
        return result if isinstance(result, dict) and result.get("state") in TERMINAL else None
    except ValueError:
        return None


def event_id(record, jobs):
    return hashlib.sha256((record["id"] + ":" + ",".join(job["job_id"] for job in jobs if job["job_id"])).encode()).hexdigest()


def poll_once(api):
    closed = 0
    with store.bind_database(api.config.state / "jobs.sqlite3"):
        for record in store.pending_notifications():
            if record["owner"] != api.context.principal_id:
                continue
            try:
                with store.claim(record["id"], ttl=300):
                    metadata = json.loads(record["inputs"])
                    jobs = store.jobs_for(record["id"])
                    if not jobs:
                        continue
                    unfinished = [job for job in jobs if not final(job["final"]) and (job["job_id"] or job["submission_state"] in {"unknown", "submitting", "uploading"})]
                    if unfinished:
                        profile = api._profile(metadata["profile"])
                        if api._binding(profile) != metadata["binding"]:
                            raise ValueError("Approved connection changed; no cross-account monitor")
                        with api._connected(profile):
                            for job in unfinished:
                                if not job["job_id"]:
                                    path = executor._resolve_remote_root(profile.ssh_alias, job["remote_path"])
                                    identifier = executor.read_submission_receipt(profile.ssh_alias, path)
                                    if not identifier:
                                        continue
                                    api._query_owned(profile, identifier)
                                    store.save_job(record["id"], job["item_id"], job["job_name"], identifier, path)
                                    job = next(value for value in store.jobs_for(record["id"]) if value["item_id"] == job["item_id"])
                                status = api._query_owned(profile, job["job_id"])
                                state = status["scheduler_status"].split()[0].rstrip("+")
                                if state not in TERMINAL:
                                    continue
                                case = next(case for case in metadata["cases"] if case["semantic"]["item_id"] == job["item_id"])
                                diagnosis = {"solver_status": "unknown", "result_validation": "not_run"}
                                log_plan = case["semantic"]["log_plan"]
                                if log_plan["working_directory"]["kind"] == "relative" and not log_plan["output"].startswith("/"):
                                    log = str(PurePosixPath(log_plan["working_directory"]["path"]) / log_plan["output"])
                                    log = log.replace("%j", job["job_id"]).replace("%x", job["job_name"])
                                    if "%" not in log:
                                        try:
                                            text = artifacts.read(profile, job["remote_path"], log)["text"]
                                            diagnosis = artifacts.diagnose(text, case["solver_rules"], status)
                                        except Exception:
                                            pass  # A missing/unverifiable log is UNKNOWN, not solver success.
                                store.save_final(record["id"], job["item_id"], {**status, "state": state, **diagnosis})
                    jobs = store.jobs_for(record["id"])
                    if any(not job["job_id"] and job["submission_state"] not in {"prepared", "not_submitted"} for job in jobs):
                        continue
                    active = [job for job in jobs if job["job_id"]]
                    if not all(final(job["final"]) for job in active):
                        continue
                    if active:
                        directory = api.config.state / "outbox"
                        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
                        identifier = event_id(record, jobs)
                        path = directory / (identifier + ".json")
                        if not path.exists():
                            payload = api._result(record)
                            value = {"event_id": identifier, "principal": api.context.principal_id,
                                     "submission_id": record["id"], "payload": payload, "delivered": False,
                                     "attempts": 0, "next_attempt": 0}
                            with path.open("x", encoding="utf-8") as stream:
                                json.dump(value, stream, ensure_ascii=False)
                    store.mark_notified(record["id"])
                    closed += 1
            except store.SubmissionBusy:
                continue
            except Exception as exc:
                store.notification_error(record["id"], policy.redact(str(exc)))
    return {"settled_batches": closed, "native_submission": False}


def dispatch_outbox(api, send):
    delivered = 0
    with store.bind_database(api.config.state / "jobs.sqlite3"):
        for path in (api.config.state / "outbox").glob("*.json"):
            event = json.loads(path.read_text(encoding="utf-8"))
            if event["principal"] != api.context.principal_id or event["delivered"] or event["next_attempt"] > time.time():
                continue
            try:
                with store.claim(event["submission_id"], ttl=300):
                    event = json.loads(path.read_text(encoding="utf-8"))
                    if event["delivered"] or event["next_attempt"] > time.time():
                        continue
                    record = api._record(event["submission_id"])
                    if event_id(record, store.jobs_for(record["id"])) != event["event_id"]:
                        continue
                    try:
                        confirmed = send(api.context.principal_id, event["event_id"], api._result(record))
                        if confirmed is not True:
                            raise ValueError("Notification delivery not confirmed")
                        event["delivered"] = True
                        delivered += 1
                    except Exception:
                        event["attempts"] += 1
                        event["next_attempt"] = time.time() + min(3600, 30 * 2 ** min(event["attempts"], 7))
                    temporary = path.with_suffix(".tmp")
                    temporary.write_text(json.dumps(event, ensure_ascii=False), encoding="utf-8")
                    temporary.replace(path)
            except store.SubmissionBusy:
                continue
    return delivered


@contextmanager
def monitor_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if stream.seek(0, os.SEEK_END) == 0:
            stream.write(b"0"); stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    api = API(args.config)
    if api.config.mode != "local":
        raise SystemExit("Shared monitor must be hosted with its trusted identity/credential adapters")
    api.config.ensure_state()
    with monitor_lock(api.config.state / "monitor.lock"):
        import psutil
        process = psutil.Process()
        status = api.config.state / "monitor.json"
        status.write_text(json.dumps({"pid": process.pid, "created": process.create_time(), "principal": api.context.principal_id}), encoding="utf-8")
        try:
            while True:
                result = poll_once(api)
                if args.once:
                    print(json.dumps(result)); break
                time.sleep(30)
        finally:
            status.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
