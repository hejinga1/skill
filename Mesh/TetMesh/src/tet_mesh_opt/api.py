from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from .config import Config, ConfigurationError
from .contracts import TOOL_MAP, TOOLS, InputError, envelope, native_parameters, validate
from .executor import RESOURCES, code_digest, recover_native
from .store import Store, TERMINAL, startup_lease_expired
from .util import atomic_json, digest, file_lock, hidden_process, process_identity


class API:
    def __init__(self, home: str | Path | None = None, config_path: str | Path | None = None):
        self.config = Config.load(home, config_path)

    @property
    def store(self):
        return Store(self.config.runtime_directory)

    def tools(self):
        return [envelope(**{key: value for key, value in tool.items() if key != "operation"}) for tool in TOOLS]

    def call(self, name: str, arguments: dict | None = None) -> dict:
        try:
            args = validate(name, {} if arguments is None else arguments)
            operation = TOOL_MAP[name]["operation"]
            if operation == "runtime_info":
                result = self.runtime_info()
            elif operation in {"inspect", "generate", "optimize", "check", "preview_corners"}:
                result = self.submit(operation, args)
            elif operation == "job_status":
                result = self.status(args["job_id"])
            elif operation == "job_result":
                result = self.result(args["job_id"])
            elif operation == "job_log":
                result = self.log(args["job_id"], args["lines"])
            elif operation == "cancel_job":
                result = self.cancel(args["job_id"])
            elif operation == "retry_job":
                result = self.retry(args["job_id"])
            else:
                result = {"success": True, "jobs": [self.brief(j) for j in self.store.list(args["limit"])]}
            return envelope(tool=name, **result)
        except (ConfigurationError, InputError, ValueError, OSError) as exc:
            return envelope(tool=name, success=False,
                status="needs_configuration" if isinstance(exc, ConfigurationError) else "failed",
                error_code=getattr(exc, "code", "REQUEST_FAILED"), error=str(exc))

    def runtime_info(self):
        paths = {}
        for key in ("hypermesh_path", "simlab_path"):
            path = getattr(self.config, key)
            paths[key] = {"configured": bool(path), "path": path, "file_exists": bool(path and Path(path).is_file())}
        warnings = []
        if not paths["simlab_path"]["configured"]:
            warnings.append(f"首次使用及迁移设备后必须配置 SimLab 启动路径：{self.config.config_path} 的 software.simlab_path，或传 simlab_path / --simlab-path。")
        return {"success": True, "status": "ready" if all(p["file_exists"] for p in paths.values()) and os.name == "nt" else "needs_configuration",
            "configuration": self.config.dump(), "software": paths, "warnings": warnings,
            "platform": sys.platform, "native_platform": "windows", "units": "mm", "corner_frame": "global_xy",
            "code_sha256": code_digest(), "provenance": json.loads((RESOURCES / "provenance.json").read_text(encoding="utf-8")),
            "availability_scope": "file existence only; native execution is validated separately"}

    def submit(self, operation, args, retry_of=None, resume=None):
        config = self.config
        parameters = native_parameters(args, config)
        if operation == "preview_corners":
            parameters["refine_corners"] = True
            parameters = native_parameters(parameters, config)
        software = config.preflight(operation in {"generate", "optimize"}, args)
        source = Path(args["input_model_path"]).expanduser().resolve(strict=True)
        allowed = {".hm", ".step", ".stp"} if operation in {"generate", "inspect", "preview_corners"} else {".hm"}
        if not source.is_file() or source.suffix.lower() not in allowed or not source.stat().st_size:
            raise InputError(f"Input must be a nonempty {'/'.join(sorted(allowed))} file")
        sha = digest(source)
        if args.get("expected_model_sha256") and sha != args["expected_model_sha256"].lower():
            raise InputError("Model SHA-256 changed; query component IDs again")
        destination = None
        if operation in {"generate", "optimize"} or (operation == "inspect" and source.suffix.lower() != ".hm"):
            requested = args.get("output_directory")
            if requested:
                output_directory = Path(requested).expanduser().resolve()
                if output_directory.exists() and not output_directory.is_dir():
                    raise InputError("output_directory must be a directory")
            else:
                output_directory = source.parent / "mesh"
            destination = output_directory / (source.stem + ".hm")
            if destination == source:
                raise InputError("output must not overwrite the input model")
        # Opaque 96-bit job token: ample uniqueness without long native scratch paths.
        job_id = uuid.uuid4().hex[:24]
        directory = Path(config.runtime_directory) / "jobs" / job_id
        directory.mkdir(parents=True, exist_ok=False)
        frozen = directory / ("input" + source.suffix.lower())
        shutil.copy2(source, frozen)
        if digest(frozen) != sha or digest(source) != sha:
            raise InputError("Input changed while freezing the model")
        request = {"operation": operation, "arguments": args, "parameters": {**parameters, **software},
            "input_model_path": str(source), "input_sha256": sha, "frozen_input": str(frozen),
            "output_hm_path": str(destination) if destination else None, "code_sha256": code_digest(),
            "job_directory": str(directory), "resume": resume}
        atomic_json(directory / "request.json", request)
        store = self.store
        store.create(job_id, operation, request, config.dump(), retry_of)
        try:
            environment = os.environ.copy()
            package_root = str(Path(__file__).resolve().parent.parent)
            environment["PYTHONPATH"] = package_root + os.pathsep + environment.get("PYTHONPATH", "")
            with (directory / "worker.log").open("ab") as log:
                process = subprocess.Popen([sys.executable, "-m", "tet_mesh_opt.worker", "--runtime", config.runtime_directory, "--job-id", job_id],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, cwd=directory,
                    env=environment, **hidden_process(detached=True))
            store.set_owner(job_id, process.pid, process_identity(process.pid))
        except OSError as exc:
            store.finish(job_id, envelope(success=False, status="failed", job_id=job_id,
                error_code="WORKER_START_FAILED", error=str(exc)))
            raise
        return {"success": True, "status": "queued", "job_id": job_id, "input_sha256": sha,
            "output_hm_path": request["output_hm_path"], "completion_requires": "tet_mesh_job_result.validation_status=passed"}

    @staticmethod
    def brief(job):
        return {key: job[key] for key in ("id", "operation", "status", "created", "updated", "cancel", "retry_of")}

    def observe(self, job_id):
        store = self.store
        job = store.get(job_id)
        if job["status"] in {"queued", "running"}:
            owner_dead = bool(job["owner_pid"]) and process_identity(job["owner_pid"]) != job["owner_identity"]
            # A missing owner only means an abandoned start once the lease expires;
            # a live worker is still claiming the job inside that window.
            owner_abandoned = not job["owner_pid"] and startup_lease_expired(job)
            if owner_dead or owner_abandoned:
                directory = Path(job["request"]["job_directory"])
                receipt = directory / "result.json"
                if receipt.is_file():
                    result = json.loads(receipt.read_text(encoding="utf-8"))
                    if result.get("job_id") == job_id and result.get("status") in TERMINAL:
                        store.finish(job_id, result)
                        return store.get(job_id)
                store.finish(job_id, envelope(success=False, status="interrupted", job_id=job_id,
                    error_code="WORKER_INTERRUPTED", error="Worker exited without committed acceptance; owned process cleanup is required before retry/new native execution.",
                    cleanup_required=True, artifacts={"job_directory": str(directory)}))
                job = store.get(job_id)
        return job

    def status(self, job_id):
        job = self.observe(job_id)
        progress_path = Path(job["request"]["job_directory"]) / "progress.json"
        progress = None
        try:
            if progress_path.is_file():
                progress = json.loads(progress_path.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            pass
        return {"success": True, "job_id": job_id, **self.brief(job), "progress": progress}

    def result(self, job_id):
        job = self.observe(job_id)
        payload = {"success": True, "job_id": job_id, "status": job["status"], "result": job["result"]}
        # The terminal result is served once, then the job record and its remaining
        # files are removed. Jobs still awaiting process recovery keep their receipt.
        if job["status"] in TERMINAL and not (job["result"] or {}).get("cleanup_required"):
            self.finalize(job)
        return payload

    def finalize(self, job):
        directory = Path(job["request"].get("job_directory") or "")
        if str(directory):
            # The worker may still be exiting and holding worker.log; retry briefly.
            for _ in range(20):
                if not directory.exists():
                    break
                shutil.rmtree(directory, ignore_errors=True)
                if not directory.exists():
                    break
                time.sleep(0.1)
        try:
            self.store.delete(job["id"])
        except ValueError:
            pass

    def log(self, job_id, lines):
        job = self.store.get(job_id)
        directory = Path(job["request"]["job_directory"])
        logs = {}
        for path in [directory / "worker.log", *directory.glob("*/native.log")]:
            if path.is_file():
                # Read a bounded tail, even for long native diagnostics.
                with path.open("rb") as stream:
                    stream.seek(max(0, path.stat().st_size - 512000))
                    logs[path.relative_to(directory).as_posix()] = "\n".join(stream.read().decode("utf-8", errors="replace").splitlines()[-lines:])
        return {"success": True, "job_id": job_id, "logs": logs}

    def cancel(self, job_id):
        store = self.store
        requested = store.cancel(job_id)
        job = store.get(job_id)
        if requested:
            (Path(job["request"]["job_directory"]) / "cancel.flag").write_text("cancel\n", encoding="utf-8")
        return {"success": True, "job_id": job_id, "status": job["status"], "cancel_requested": requested}

    def retry(self, job_id):
        job = self.observe(job_id)
        if job["status"] not in TERMINAL or job["status"] == "completed":
            raise InputError("Retry requires a terminal non-successful job")
        request = job["request"]
        if request["code_sha256"] != code_digest():
            raise InputError("Packaged code/algorithm changed; start a new explicitly inspected job")
        if digest(request["input_model_path"]) != request["input_sha256"] or digest(request["frozen_input"]) != request["input_sha256"]:
            raise InputError("Original/frozen model changed; checkpoint retry is refused")
        config = Config(**job["config"])
        if job["result"] and job["result"].get("cleanup_required"):
            with file_lock(Path(config.runtime_directory) / "native.lock", config.lock_timeout_seconds):
                recover_native(Path(request["job_directory"]))
            cleaned = {**job["result"], "cleanup_required": False}
            self.store.finish(job_id, cleaned)
        resume = None
        result = job["result"] or {}
        native = result.get("native", {})
        working = result.get("artifacts", {}).get("working_model")
        native_directory = native.get("native_task_directory")
        if job["operation"] == "generate" and working and native_directory and native.get("preservation_passed"):
            if Path(working).is_file() and Path(native_directory, "result.tcldict").is_file():
                if digest(working) != result["artifacts"].get("working_sha256"):
                    raise InputError("Generation checkpoint changed; cannot reuse it")
                resume = {"working_model": working, "working_sha256": digest(working), "task_directory": native_directory,
                    "task_sha256": digest(Path(native_directory) / "result.tcldict"),
                    "baseline": result["artifacts"]["baseline"], "baseline_sha256": result["artifacts"].get("baseline_sha256"),
                    "candidate_ids": native.get("candidate_ids", [])}
        args = dict(request["arguments"])
        args["expected_model_sha256"] = request["input_sha256"]
        retry_api = API.__new__(API)
        retry_api.config = config
        return retry_api.submit(job["operation"], args, retry_of=job_id, resume=resume)
