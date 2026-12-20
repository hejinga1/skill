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
from .delivery import apply_delivery_contract, cleanup_job, finish_terminal_job, delivery_plan, recover_completed_result
from .executor import RESOURCES, NativeError, code_digest, recover_native
from .store import Store, TERMINAL, startup_lease_expired
from .util import atomic_json, digest, file_lock, hidden_process, process_identity
from .software_discovery import discover_hypermesh, discover_simlab, software_report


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
        discovery = {}
        candidates = {"hypermesh_path": discover_hypermesh(), "simlab_path": discover_simlab()}
        for key in ("hypermesh_path", "simlab_path"):
            path = getattr(self.config, key)
            paths[key] = {"configured": bool(path), "path": path, "file_exists": bool(path and Path(path).is_file())}
            discovery[key] = software_report(path, candidates[key], key.removesuffix("_path"))
        warnings = []
        if not paths["simlab_path"]["configured"]:
            warnings.append(f"首次使用及迁移设备后必须配置 SimLab 启动路径：{self.config.config_path} 的 software.simlab_path，或传 simlab_path / --simlab-path。")
        return {"success": True, "status": "ready" if all(p["file_exists"] for p in paths.values()) and os.name == "nt" else "needs_configuration",
            "configuration": self.config.dump(), "software": paths, "software_discovery": discovery, "warnings": warnings,
            "platform": sys.platform, "native_platform": "windows", "units": "mm", "corner_frame": "global_xy",
            "code_sha256": code_digest(), "provenance": json.loads((RESOURCES / "provenance.json").read_text(encoding="utf-8")),
            "availability_scope": "file existence only; native execution is validated separately",
            "scope": "mesh_only", "input_formats": [".hm", ".stp", ".step"], "output_contract": "single_hm",
            "output_mode": "hm_in_place_or_stp_mesh", "gui_allowed": False,
            "default_refine_corners": False, "default_auto_optimize": True,
            "failure_contract": "previous_trusted_hm_or_input", "license_check": False,
            "rejected_tasks": ["geometry_repair", "material", "property", "contact", "friction", "binding",
                               "load", "solver", "hpc", "postprocess", "cad_semantic_repair"]}

    def submit(self, operation, args, retry_of=None, resume=None):
        config = self.config
        source = Path(args["input_model_path"]).expanduser().resolve(strict=True)
        input_format = source.suffix.lower()
        if not source.is_file() or input_format not in {".hm", ".stp", ".step"} or not source.stat().st_size:
            raise InputError("Input must be a nonempty .hm or STP/STEP file")
        if operation in {"optimize", "check"} and input_format != ".hm":
            raise InputError("Existing mesh optimization/check requires an HM input")
        parameters = native_parameters(args, config)
        if operation == "preview_corners":
            parameters["refine_corners"] = True
            parameters = native_parameters(parameters, config)
        software = config.preflight(operation in {"generate", "optimize"}, args)
        sha = digest(source)
        if args.get("expected_model_sha256") and sha != args["expected_model_sha256"].lower():
            raise InputError("Model SHA-256 changed; query component IDs again")
        destination = None
        in_place_hm = input_format == ".hm" and operation in {"generate", "optimize"}
        if operation in {"generate", "optimize"}:
            requested = args.get("output_directory")
            output_directory = Path(requested).expanduser().resolve() if requested else source.parent
            if not output_directory.is_dir():
                raise InputError("output_directory must be an existing directory")
            if in_place_hm:
                if output_directory != source.parent:
                    raise InputError("HM input is committed in place; output_directory cannot redirect it")
                destination = source
            else:
                destination = output_directory / (source.stem + "-mesh.hm")
                if destination.exists() or destination.is_symlink():
                    raise InputError(f"Output path already exists: {destination}")
        # Opaque 96-bit job token: ample uniqueness without long native scratch paths.
        job_id = uuid.uuid4().hex[:24]
        directory = Path(config.runtime_directory) / "jobs" / job_id
        directory.mkdir(parents=True, exist_ok=False)
        frozen = directory / ("input" + input_format)
        try:
            shutil.copy2(source, frozen)
            if digest(frozen) != sha or digest(source) != sha:
                raise InputError("Input changed while freezing the model")
            request = {"operation": operation, "arguments": args, "parameters": {**parameters, **software},
                "input_model_path": str(source), "input_sha256": sha, "frozen_input": str(frozen),
                "input_format": input_format, "in_place_hm": in_place_hm,
                "output_hm_path": str(destination) if destination else None, "code_sha256": code_digest(),
                "job_directory": str(directory), "resume": resume}
            atomic_json(directory / "request.json", request)
        except BaseException:
            cleanup_job(directory)
            raise
        store = self.store
        store.create(job_id, operation, request, config.dump(), retry_of)
        try:
            environment = os.environ.copy()
            package_root = str(Path(__file__).resolve().parent.parent)
            environment["PYTHONPATH"] = package_root + os.pathsep + environment.get("PYTHONPATH", "")
            process = subprocess.Popen([sys.executable, "-B", "-m", "tet_mesh_opt.worker", "--runtime", config.runtime_directory, "--job-id", job_id],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                cwd=Path(__file__).resolve().parent.parent, env=environment, **hidden_process(detached=True))
            identity = process_identity(process.pid)
            if identity:
                store.set_owner(job_id, process.pid, identity)
        except OSError as exc:
            plan = delivery_plan(request)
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
                plan = delivery_plan(job["request"])
                try:
                    result = json.loads(receipt.read_text(encoding="utf-8"))
                    if not isinstance(result, dict) or result.get("job_id") != job_id or result.get("status") not in TERMINAL:
                        raise ValueError("Invalid worker receipt")
                except (OSError, ValueError):
                    result = recover_completed_result(job_id, plan, directory)
                    if result is None:
                        result = envelope(success=False, status="interrupted", job_id=job_id,
                            error_code="WORKER_INTERRUPTED", error="Worker exited without committed acceptance; owned process cleanup is required before retry/new native execution.",
                            cleanup_required=True)
                job = {**job, "status": result["status"], "result": result}
                job["result"] = finish_terminal_job(store, job, plan, directory)
                job["status"] = job["result"]["status"]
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
        if job["status"] in TERMINAL:
            request = job["request"]
            plan = delivery_plan(request)
            if (job["result"] or {}).get("cleanup_required"):
                try:
                    with file_lock(Path(self.config.runtime_directory) / "native.lock", self.config.lock_timeout_seconds):
                        recover_native(Path(request["job_directory"]))
                    job["result"]["cleanup_required"] = False
                except (NativeError, OSError, TimeoutError) as exc:
                    job["result"].update(cleanup_required=True, error_code="PROCESS_CLEANUP_FAILED", error=str(exc))
            job["result"] = finish_terminal_job(self.store, job, plan, request["job_directory"])
            job["status"] = job["result"]["status"]
        return {"success": True, "job_id": job_id, "status": job["status"], "result": job["result"]}

    def log(self, job_id, lines):
        job = self.store.get(job_id)
        directory = Path(job["request"]["job_directory"])
        logs = {}
        for path in directory.glob("*/native.log"):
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
        if requested and job["status"] == "cancelled":
            result = finish_terminal_job(store, job, delivery_plan(job["request"]), job["request"]["job_directory"])
            job["status"] = result["status"]
        elif requested:
            try:
                (Path(job["request"]["job_directory"]) / "cancel.flag").write_text("cancel\n", encoding="utf-8")
            except FileNotFoundError:
                job = store.get(job_id)
                if job["status"] not in TERMINAL:
                    raise
        return {"success": True, "job_id": job_id, "status": job["status"], "cancel_requested": requested}

    def retry(self, job_id):
        job = self.observe(job_id)
        if job["status"] not in TERMINAL or job["status"] == "completed":
            raise InputError("Retry requires a terminal non-successful job")
        request = job["request"]
        if request["code_sha256"] != code_digest():
            raise InputError("Packaged code/algorithm changed; start a new explicitly inspected job")
        if digest(request["input_model_path"]) != request["input_sha256"]:
            raise InputError("Original model changed; retry is refused")
        config = Config(**job["config"])
        if job["result"] and job["result"].get("cleanup_required"):
            try:
                with file_lock(Path(config.runtime_directory) / "native.lock", config.lock_timeout_seconds):
                    recover_native(Path(request["job_directory"]))
            except (NativeError, OSError, TimeoutError) as exc:
                return {"success": False, "status": "failed", "job_id": job_id,
                        "error_code": getattr(exc, "code", "PROCESS_CLEANUP_FAILED"),
                        "error": str(exc), "cleanup_required": True}
            cleanup_job(request["job_directory"])
            cleaned = {**job["result"], "cleanup_required": False, "intermediate_files": "cleaned"}
            self.store.finish(job_id, cleaned)
        args = dict(request["arguments"])
        args["expected_model_sha256"] = request["input_sha256"]
        retry_api = API.__new__(API)
        retry_api.config = config
        return retry_api.submit(job["operation"], args, retry_of=job_id)
