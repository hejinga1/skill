from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from .config import Config, ConfigurationError
from .contracts import TOOLS, envelope, validate
from .core import (MeshError, ScrewMesh, digest, external_script_hashes, plan_digest,
                   validate_external_script_hashes)
from .delivery import apply_delivery_contract, cleanup_job, finish_terminal_job, recover_completed_result
from .executor import NativeError, code_digest, recover_native
from .store import Store, TERMINAL, startup_expired
from .util import atomic_json, file_lock, hidden_process, process_identity
from .software_discovery import discover_hypermesh, discover_simlab, software_report


class API:
    def __init__(self, home=None, config_path=None):
        self.config = Config.load(home, config_path)

    @property
    def store(self):
        return Store(self.config.runtime_directory)

    def tools(self):
        return json.loads(json.dumps(TOOLS))

    def call(self, name, arguments=None):
        try:
            args = validate(name, {} if arguments is None else arguments)
            operation = name.removeprefix("screwmesh_")
            if operation == "runtime_info":
                result = self.runtime_info()
            elif operation == "plan":
                plan = ScrewMesh().plan(**args)
                if plan.get("stage") == "structure_tet":
                    config = self.config.simlab_preflight()
                    plan["external_runtime"] = config.dump()
                    plan["external_runtime_sha256"] = external_script_hashes(plan["external_runtime"])
                    plan["plan_id"] = plan_digest(plan)
                result = {"success": True, "status": "planned", "plan": plan}
            elif operation == "run":
                plan = ScrewMesh().validate_plan(args["plan"], confirmed=args["confirmed"])
                if plan.get("stage") == "structure_tet":
                    config = Config(**plan["external_runtime"])
                    for key in ("hypermesh_path", "simlab_path", "meshopt_script", "inpclean_script",
                                "runtime_directory", "timeout_seconds", "lock_timeout_seconds"):
                        expected = getattr(config, key)
                        actual = getattr(self.config, key)
                        if key.endswith("_path") or key.endswith("_script"):
                            if actual and Path(actual) != Path(expected):
                                raise MeshError("SimLab/HyperMesh runtime changed since plan; create a new plan")
                        elif actual != expected:
                            raise MeshError("Native runtime configuration changed since plan; create a new plan")
                    self.config = config
                result = self.submit("run", plan, args["hypermesh_path"])
            elif operation == "inspect":
                source = Path(args["input_path"]).expanduser().resolve(strict=True)
                if source.suffix.lower() != ".hm" or not source.is_file() or not source.stat().st_size:
                    raise MeshError("input_path must be a nonempty .hm file")
                request = {"input_path": str(source), "input_sha256": digest(source),
                           "component_names": args["component_names"] or [], "code_sha256": code_digest()}
                result = self.submit("inspect", request, args["hypermesh_path"])
            elif operation == "job_status":
                result = self.status(args["job_id"])
            elif operation == "job_result":
                job = self.observe(args["job_id"])
                if job["status"] in TERMINAL:
                    if (job["result"] or {}).get("cleanup_required"):
                        try:
                            with file_lock(Path(self.config.runtime_directory) / "native.lock", self.config.lock_timeout_seconds):
                                recover_native(Path(job["request"]["job_directory"]))
                            job["result"]["cleanup_required"] = False
                        except (NativeError, OSError, TimeoutError, subprocess.TimeoutExpired, ValueError, KeyError) as exc:
                            job["result"].update(cleanup_required=True, error_code="PROCESS_CLEANUP_FAILED", error=str(exc))
                    job["result"] = finish_terminal_job(self.store, job, job["request"]["plan"],
                                                        job["request"]["job_directory"])
                    job["status"] = job["result"]["status"]
                result = {"success": True, "status": job["status"], "job_id": job["id"], "result": job["result"]}
            elif operation == "job_log":
                result = self.log(args["job_id"], args["lines"])
            elif operation == "cancel_job":
                requested = self.store.cancel(args["job_id"])
                job = self.store.get(args["job_id"])
                if requested and job["status"] == "cancelled":
                    final = finish_terminal_job(self.store, job, job["request"]["plan"], job["request"]["job_directory"])
                    result = {"success": True, "job_id": args["job_id"], "status": final["status"],
                              "cancel_requested": requested, "result": final}
                else:
                    result = {"success": True, "job_id": args["job_id"], "status": job["status"],
                              "cancel_requested": requested}
            elif operation == "retry_job":
                result = self.retry(args["job_id"], args["confirmed"])
            else:
                result = {"success": True, "jobs": [self.brief(j) for j in self.store.list(args["limit"])]}
            return envelope(tool=name, **result)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            return envelope(tool=name, success=False,
                            status="needs_configuration" if isinstance(exc, ConfigurationError) else "failed",
                            error_code=getattr(exc, "code", "REQUEST_FAILED"), error=str(exc))

    def runtime_info(self):
        path = self.config.hypermesh_path
        exists = bool(path and Path(path).is_file())
        simlab = self.config.simlab_path
        hypermesh_candidates = discover_hypermesh()
        simlab_candidates = discover_simlab()
        scripts = {"meshopt_script": self.config.meshopt_script,
                   "inpclean_script": self.config.inpclean_script}
        return {"success": True, "status": "ready" if exists and os.name == "nt" else "needs_configuration",
                "configuration": self.config.dump(), "hypermesh": {"configured": bool(path), "file_exists": exists},
                "simlab": {"configured": bool(simlab), "file_exists": bool(simlab and Path(simlab).is_file()),
                           "scripts": {key: {"configured": bool(value), "file_exists": bool(value and Path(value).is_file())}
                                       for key, value in scripts.items()}},
                "software_discovery": {"hypermesh": software_report(path, hypermesh_candidates, "hypermesh"),
                                       "simlab": software_report(simlab, simlab_candidates, "simlab")},
                "warnings": [] if exists else ["Configure HyperMesh hmbatch.exe before inspection/execution."],
                "native_platform": "windows", "units": "model_units", "code_sha256": code_digest(),
                "availability_scope": "configuration/file existence only; not native acceptance",
                "native_verified": False, "scope": "mesh_only", "input_formats": [".hm"],
                "output_contract": "single_hm", "failure_contract": "previous_trusted_hm_or_input",
                "license_check": False,
                "rejected_tasks": ["geometry_repair", "material", "property", "contact", "friction", "binding",
                                   "load", "solver", "hpc", "postprocess", "cad_semantic_repair"]}

    def submit(self, operation, plan, override=None, retry_of=None, config=None):
        config = (config or self.config).preflight(override)
        if plan.get("stage") == "structure_tet":
            validate_external_script_hashes(config.dump(), plan.get("external_runtime_sha256"))
        job_id = uuid.uuid4().hex[:24]
        directory = Path(config.runtime_directory) / "jobs" / job_id
        directory.mkdir(parents=True, exist_ok=False)
        frozen = directory / "input.hm"
        try:
            shutil.copy2(plan["input_path"], frozen)
            if digest(frozen) != plan["input_sha256"] or digest(plan["input_path"]) != plan["input_sha256"]:
                raise MeshError("Input changed while freezing")
            request = {"operation": operation, "plan": plan, "frozen_input": str(frozen), "job_directory": str(directory)}
            atomic_json(directory / "request.json", request)
        except BaseException:
            cleanup_job(directory)
            raise
        store = Store(config.runtime_directory)
        store.create(job_id, operation, request, config.dump(), retry_of)
        try:
            env = os.environ.copy()
            env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent) + os.pathsep + env.get("PYTHONPATH", "")
            proc = subprocess.Popen([sys.executable, "-B", "-m", "screwmesh.worker", "--runtime", config.runtime_directory, "--job-id", job_id],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    cwd=Path(__file__).resolve().parent.parent, env=env, **hidden_process(detached=True))
            identity = process_identity(proc.pid)
            if identity:
                store.set_owner(job_id, proc.pid, identity)
        except OSError as exc:
            failure = apply_delivery_contract(envelope(success=False, status="failed", job_id=job_id,
                error_code="WORKER_START_FAILED", error=str(exc)), plan)
            store.finish(job_id, failure)
            try:
                cleanup_job(directory)
            except OSError as cleanup_exc:
                failure.update(cleanup_required=True, error_code="CLEANUP_FAILED",
                               error=f"Worker start failed: {exc}; cleanup failed: {cleanup_exc}",
                               intermediate_files="cleanup_required")
                store.finish(job_id, failure)
            else:
                failure["intermediate_files"] = "cleaned"
                store.finish(job_id, failure)
            return {"success": False, "status": "failed", "job_id": job_id,
                    "error_code": failure["error_code"], "error": failure["error"],
                    "fallback_path": failure.get("fallback_path"),
                    "fallback_sha256": failure.get("fallback_sha256"),
                    "intermediate_files": failure.get("intermediate_files")}
        return {"success": True, "status": "queued", "job_id": job_id, "input_sha256": plan["input_sha256"],
                "completion_requires": "job_result.result.success and validation_status=passed"}

    @staticmethod
    def brief(job):
        return {k: job[k] for k in ("id", "operation", "status", "created", "updated", "retry_of")}

    def observe(self, job_id):
        store = self.store
        job = store.get(job_id)
        dead = job["owner_pid"] and process_identity(job["owner_pid"]) != job["owner_identity"]
        abandoned = not job["owner_pid"] and startup_expired(job)
        if job["status"] in {"queued", "running"} and (dead or abandoned):
            receipt = Path(job["request"]["job_directory"]) / "result.json"
            result = None
            try:
                if receipt.is_file():
                    result = json.loads(receipt.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                pass
            if not isinstance(result, dict) or result.get("job_id") != job_id or result.get("status") not in TERMINAL:
                result = recover_completed_result(job_id, job["request"]["plan"], job["request"]["job_directory"])
                if result is None:
                    result = envelope(success=False, status="interrupted", job_id=job_id, error_code="WORKER_INTERRUPTED",
                                      error="Worker exited without a committed result", cleanup_required=True)
            job = {**job, "status": result["status"], "result": result}
            job["result"] = finish_terminal_job(store, job, job["request"]["plan"], job["request"]["job_directory"])
            job["status"] = job["result"]["status"]
        return job

    def status(self, job_id):
        job = self.observe(job_id)
        progress = None
        path = Path(job["request"]["job_directory"]) / "progress.json"
        try:
            if path.is_file():
                progress = json.loads(path.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            pass
        return {"success": True, **self.brief(job), "job_id": job_id, "progress": progress}

    def log(self, job_id, lines):
        directory = Path(self.store.get(job_id)["request"]["job_directory"])
        logs = {}
        for path in directory.glob("*/native.log"):
            if path.is_file():
                with path.open("rb") as stream:
                    stream.seek(max(0, path.stat().st_size - 512000))
                    logs[path.relative_to(directory).as_posix()] = "\n".join(stream.read().decode("utf-8", errors="replace").splitlines()[-lines:])
        return {"success": True, "job_id": job_id, "logs": logs}

    def retry(self, job_id, confirmed):
        if confirmed is not True:
            raise MeshError("explicit confirmation required for retry")
        job = self.observe(job_id)
        if job["status"] not in TERMINAL or job["status"] == "completed":
            raise MeshError("Retry requires a terminal non-successful job")
        plan = job["request"]["plan"]
        if job["operation"] == "run":
            ScrewMesh().validate_plan(plan, confirmed=True)
        elif code_digest() != plan["code_sha256"] or digest(plan["input_path"]) != plan["input_sha256"]:
            raise MeshError("Input or code changed; inspect again")
        if job["result"] and job["result"].get("cleanup_required"):
            raise MeshError("Previous job still requires native process cleanup; retry refused")
        if plan.get("stage") == "structure_tet":
            Config(**plan["external_runtime"]).simlab_preflight()
        return self.submit(job["operation"], plan, retry_of=job_id, config=Config(**job["config"]))
