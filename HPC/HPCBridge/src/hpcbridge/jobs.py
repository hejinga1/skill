"""Owned-job queries, safe recovery and solver diagnosis (never equate Slurm completion with solver success)."""
import json
from pathlib import Path, PurePosixPath
import re
import time
import uuid
from types import SimpleNamespace

from .config import RequestError, normalize_path
from .contracts import envelope
from . import drafts, policy, software, store
from .kernel import executor, slurm, control


class JobMethods:
    def _check_job_access(self, profile, identifier, action):
        identifier, _ = control.validate_request(identifier, "pause")
        if self.config.mode != "shared" and self.context.provider == "local":
            return  # Private local deployment may query other jobs of its own SSH account.
        with store.connect() as conn:
            rows = conn.execute("SELECT s.inputs FROM submissions s JOIN jobs j ON s.id=j.submission_id WHERE s.owner=? AND j.job_id=?", (self.context.principal_id, identifier)).fetchall()
        if any(json.loads(row[0])["profile"] == profile.name for row in rows):
            return
        if self.job_authorizer is not None and self.job_authorizer(self.context, profile.name, identifier, action):
            return
        raise RequestError("FORBIDDEN", "Shared channels require a principal-owned job record or explicit trusted external-job grant")

    def _user_jobs(self, profile):
        import shlex
        with self._connected(profile):
            if self.config.mode == "shared" or self.context.provider != "local":
                with store.connect() as conn:
                    rows = conn.execute("SELECT j.job_id,s.inputs FROM jobs j JOIN submissions s ON j.submission_id=s.id WHERE s.owner=? AND j.job_id<>''", (self.context.principal_id,)).fetchall()
                values = [self._query_owned(profile, row[0]) for row in rows if json.loads(row[1])["profile"] == profile.name]
                return envelope("user_jobs", True, "queried", {"scope": "principal-owned bridge jobs", "jobs": values})
            user = shlex.quote(profile.linux_user)
            queue = executor.run_ssh(profile.ssh_alias, f"squeue -h -u {user} -o '%i|%100u|%T|%M|%j|%R'")
            failures = executor.run_ssh(profile.ssh_alias, f"sacct -X -u {user} --state=FAILED,CANCELLED,TIMEOUT,NODE_FAIL,BOOT_FAIL,OUT_OF_MEMORY,DEADLINE,PREEMPTED -S now-7days --format=JobIDRaw%20,User%100,State%40,Elapsed,JobName,ExitCode -Pn -n")
            if queue.returncode or failures.returncode:
                raise RequestError("QUERY_FAILED", "Personal queue/history query failed; not an empty queue")
            active, recent, unsupported = [], [], []
            for line in queue.stdout.strip().splitlines():
                row = line.split("|", 5)
                if len(row) != 6 or row[1].strip() != profile.linux_user:
                    raise RequestError("QUERY_FAILED", "Queue owner/format could not be verified")
                if not re.fullmatch(r"[1-9][0-9]*", row[0]):
                    unsupported.append(row[0]); continue
                active.append({"job_id": row[0], "scheduler_status": row[2], "elapsed": row[3], "job_name": row[4], "reason": row[5]})
            for line in failures.stdout.strip().splitlines():
                row = line.split("|")
                if len(row) < 6 or row[1].strip() != profile.linux_user:
                    raise RequestError("QUERY_FAILED", "History owner/format could not be verified")
                if not re.fullmatch(r"[1-9][0-9]*", row[0]):
                    unsupported.append(row[0]); continue
                recent.append({"job_id": row[0], "scheduler_status": row[2], "elapsed": row[3], "job_name": row[4], "exit_code": row[5]})
            return envelope("user_jobs", True, "queried", {"profile": profile.name, "queue": active,
                "recent_failures": recent, "unsupported_job_ids": unsupported, "queried_at": time.time()})

    def _query_owned(self, profile, identifier):
        identifier, _ = control.validate_request(identifier, "pause")
        reply = executor.run_ssh(profile.ssh_alias, f"squeue -h -j {identifier} -o '%i|%100u|%T|%M|%R'", profile.timeout("ssh", 120))
        if reply.returncode:
            raise RequestError("QUERY_FAILED", "Cannot verify the scheduler response")
        if reply.stdout.strip():
            rows = reply.stdout.strip().splitlines()
            fields = rows[0].split("|", 4)
            if len(rows) != 1 or len(fields) != 5 or fields[0] != identifier:
                raise RequestError("UNSUPPORTED_JOB", "Only one exact ordinary job can be queried")
            if fields[1].strip() != profile.linux_user:
                raise RequestError("FORBIDDEN", "Job belongs to another account")
            return {"job_id": identifier, "scheduler_status": fields[2], "elapsed": fields[3], "reason": fields[4], "exit_code": None}
        reply = executor.run_ssh(profile.ssh_alias, f"sacct -X -j {identifier} --format=JobIDRaw%20,User%100,State%40,Elapsed,ExitCode -Pn -n", profile.timeout("ssh", 120))
        rows = [line.split("|") for line in reply.stdout.strip().splitlines()]
        matches = [row for row in rows if len(row) >= 5 and row[0].strip() == identifier]
        if reply.returncode or len(matches) != 1:
            raise RequestError("QUERY_UNKNOWN", "No unique accounting record; queue disappearance is not success")
        row = matches[0]
        if row[1].strip() != profile.linux_user:
            raise RequestError("FORBIDDEN", "Accounting record belongs to another account")
        return {"job_id": identifier, "scheduler_status": row[2], "elapsed": row[3], "exit_code": row[4]}

    def _result(self, record):
        metadata = json.loads(record["inputs"])
        jobs = store.jobs_for(record["id"])
        count = len(metadata["cases"])
        accepted = [job for job in jobs if job["job_id"]]
        unresolved = any(not job["job_id"] and job["submission_state"] in {"submitting", "unknown", "uploading"} for job in jobs)
        status = "submitted" if len(accepted) == count else "partial" if accepted else "unknown" if unresolved else "not_submitted"
        scheduler_finished = bool(accepted) and not unresolved and all(job["final"] for job in accepted)
        solvers = [json.loads(job["final"]).get("solver_status", "unknown") for job in accepted if job["final"]]
        solver_status = "failed" if "failed" in solvers else "passed" if len(solvers) == count and all(value == "passed" for value in solvers) else "unknown"
        submission_status = status
        if len(accepted) == count and scheduler_finished:
            status = "finished"
        from .supervisor import status as monitor_status
        worker_active = monitor_status(self.config)["active"] if self.config.mode == "local" and self.context.provider == "local" else None
        terms = metadata.get("redaction_terms", ["", ""])
        redactor = SimpleNamespace(linux_user=terms[0], ssh_alias=terms[1])
        case_by_item = {case["semantic"]["item_id"]: case["semantic"] for case in metadata["cases"]}
        public, failure_evidence = [], {}
        for job in jobs:
            final = json.loads(job["final"]) if job["final"] else None
            case = case_by_item.get(job["item_id"], {})
            public.append({"item_id": job["item_id"], "job_id": job["job_id"] or None,
                           "submission_state": job["submission_state"],
                           "submission_directory": job["remote_path"], "error": job["error"] or None,
                           "log_plan": case.get("log_plan"),
                           "result": final or {"scheduler_status": "unknown", "solver_status": "unknown"}})
            evidence = (final or {}).get("failure_evidence")
            if isinstance(evidence, dict) and evidence.get("categories"):
                failure_evidence[job["item_id"]] = evidence
        data = {"submission_id": record["id"], "profile": metadata["profile"], "jobs": public,
                "unresolved": unresolved, "submission_status": submission_status,
                "scheduler_status": "finished" if scheduler_finished else "unknown", "solver_status": solver_status,
                "notification_registered": False, "monitoring": {"registered": bool(accepted), "active": worker_active}}
        if failure_evidence:
            data["failure_evidence"] = failure_evidence
        action = next((value.get("next_action") for value in failure_evidence.values()
                       if value.get("next_action")), None)
        return policy.redact(envelope("submission_result", len(accepted) == count, status, data,
                                      next_action=action), redactor)

    def _run(self, record):
        metadata = json.loads(record["inputs"])
        cases = metadata["cases"]
        existing = {job["item_id"]: job for job in store.jobs_for(record["id"])}
        if all(existing.get(case["semantic"]["item_id"], {}).get("job_id") for case in cases):
            return self._result(record)  # Never demand original inputs or credentials for cached IDs.
        profile = self._profile(metadata["profile"])
        if self._binding(profile) != metadata["binding"]:
            raise RequestError("CONNECTION_CHANGED", "Approved connection changed; do not restore under another account")
        with store.claim(record["id"]), self._connected(profile):
            for case in cases:
                semantic = case["semantic"]
                key, name = semantic["item_id"], semantic["job_name"]
                jobs = {job["item_id"]: job for job in store.jobs_for(record["id"])}
                job = jobs.get(key)
                if job and job["job_id"]:
                    continue
                remote = job["remote_path"] if job else record["remote_root"].rstrip("/") + "/" + name
                prior = job["submission_state"] if job else "prepared"
                store.save_job(record["id"], key, name, remote_path=remote, submission_state=prior)
                entered = False
                try:
                    resolved = executor._resolve_remote_root(profile.ssh_alias, remote)
                    receipt = executor.read_submission_receipt(profile.ssh_alias, resolved, timeout=profile.timeout("ssh", 120))
                    if receipt:
                        self._query_owned(profile, receipt)
                        store.save_job(record["id"], key, name, receipt, resolved)
                        continue
                    if prior in {"unknown", "submitting", "uploading"}:
                        raise RequestError("SUBMISSION_UNKNOWN", "No valid receipt; no blind resubmission")
                    if drafts.code_digest() != metadata["code"]:
                        raise RequestError("CODE_CHANGED", "Approved code changed; no new execution")
                    if semantic["software"] and self.config.digest(software.definition(self.config, semantic["software"])) != semantic["software_definition"]:
                        raise RequestError("SOFTWARE_CHANGED", "Approved software configuration changed")
                    probe_key = self.config.digest({"binding": metadata["binding"], "executables": semantic["required_executables"],
                                                    "modules": semantic["modules"], "software_definition": semantic["software_definition"]})
                    proof = self._probes().get(probe_key)
                    if not proof or not 0 <= time.time() - proof["checked_at"] <= 86400:
                        raise RequestError("ENVIRONMENT_CHECK_REQUIRED", "Refresh the same environment check before restoring")
                    frozen = drafts.verify_case(case)
                    store.save_job(record["id"], key, name, remote_path=resolved, submission_state="submitting")
                    entered = True
                    def save(value):
                        store.save_job(record["id"], key, name, value["job_id"], value["remote_path"])
                    slurm.submit_script(profile.ssh_alias, frozen, profile, record["remote_root"], name, on_submitted=save)
                except Exception as exc:
                    state = getattr(exc, "submission_state", "unknown" if entered else prior)
                    if getattr(exc, "receipt_evidence", False):
                        state = "unknown"
                    store.save_job(record["id"], key, name, remote_path=remote,
                                   error=policy.redact(str(exc), profile), submission_state=state)
        return self._result(record)

    def _artifact(self, operation, args):
        from . import artifacts
        import hashlib
        import os
        import tempfile
        record = self._record(args["submission_id"])
        metadata = json.loads(record["inputs"])
        job = next((value for value in store.jobs_for(record["id"]) if value["item_id"] == args["item_id"]), None)
        if not job or not job["job_id"]:
            raise RequestError("ARTIFACT_UNAVAILABLE", "No submitted job for this item")
        relative = artifacts.relative_path(args["relative_path"])
        if operation == "download_result" and args["confirmed"] is not True:
            return envelope(operation, True, "requires_confirmation", {"submission_id": record["id"], "item_id": job["item_id"], "relative_path": relative})
        profile = self._profile(metadata["profile"])
        if self._binding(profile) != metadata["binding"]:
            raise RequestError("CONNECTION_CHANGED", "Use the approved connection for this artifact")
        with self._connected(profile) as transport:
            scheduler = self._query_owned(profile, job["job_id"])
            if operation == "job_log":
                log = artifacts.read(profile, job["remote_path"], relative, args["lines"])
                case = next(value for value in metadata["cases"] if value["semantic"]["item_id"] == job["item_id"])
                diagnosis = artifacts.diagnose(log["text"], case["solver_rules"], scheduler)
                return policy.redact(envelope(operation, True, "read", {"relative_path": relative, "log": log, "solver": diagnosis}), profile)
            local_path, _ = normalize_path(args["local_path"], "local_path")
            destination = Path(local_path).expanduser().resolve()
            if not destination.is_relative_to(profile.workspace) or not destination.parent.is_dir() or destination.exists() or destination.is_symlink():
                raise RequestError("FORBIDDEN_FILE", "Download target must be a new file inside the caller-owned workspace")
            if not hasattr(transport, "download"):
                raise RequestError("UNSUPPORTED_TRANSPORT", "This authenticated transport does not support result downloads")
            expected = artifacts.read(profile, job["remote_path"], relative, metadata=True)
            temporary = destination.parent / (".hpcbridge-download-" + uuid.uuid4().hex)
            try:
                remote = job["remote_path"].rstrip("/") + "/" + relative
                result = transport.download(remote, temporary, profile.timeout("scp", 3600))
                if result.returncode or not temporary.is_file() or policy.digest(temporary) != expected["sha256"]:
                    raise RequestError("DOWNLOAD_UNCERTAIN", "Downloaded bytes do not match the verified result")
                if artifacts.read(profile, job["remote_path"], relative, metadata=True) != expected:
                    raise RequestError("DOWNLOAD_UNCERTAIN", "Remote result changed during download")
                try:
                    os.link(temporary, destination)
                except FileExistsError:
                    raise RequestError("DESTINATION_EXISTS", "Result target appeared; no overwrite")
            finally:
                temporary.unlink(missing_ok=True)
        return envelope(operation, True, "downloaded", {"file_name": destination.name,
            "local_path": str(destination), "local_path_posix": destination.as_posix(),
            "sha256": expected["sha256"], "size_bytes": expected["size_bytes"]})
