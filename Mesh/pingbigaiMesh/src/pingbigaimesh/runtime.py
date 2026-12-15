"""Vendored standard-library runtime. No dependency on other mesh projects."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import tomllib
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from . import ENV_PREFIX, TOOL_PREFIX
from .contracts import TOOLS, envelope, validate
from .core import component_names, digest, make_plan, native_values, parameters, validate_plan

RESOURCES = Path(__file__).with_name("native")
TERMINAL = {"completed", "partial", "failed", "cancelled", "interrupted"}


class ConfigurationError(ValueError):
    code = "NEEDS_CONFIGURATION"


class NativeError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def code_digest():
    root, value = Path(__file__).parent, hashlib.sha256()
    for path in sorted([*root.glob("*.py"), *RESOURCES.glob("*.tcl"), *RESOURCES.glob("*.json")]):
        value.update(path.relative_to(root).as_posix().encode())
        value.update(path.read_bytes())
    return value.hexdigest()


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def short_path(value):
    path = Path(value)
    if os.name != "nt":
        return path
    existing = path
    tail = []
    while not existing.exists() and existing != existing.parent:
        tail.insert(0, existing.name)
        existing = existing.parent
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(existing), buffer, len(buffer))
    return Path(buffer.value).joinpath(*tail) if 0 < size < len(buffer) else path


@dataclass(frozen=True)
class Config:
    home: str
    config_path: str
    runtime_directory: str
    hypermesh_path: str = ""
    timeout_seconds: int = 14400
    lock_timeout_seconds: int = 14400

    @classmethod
    def load(cls, home=None, config_path=None):
        project = Path(__file__).resolve().parents[2]
        fallback = project if (project / "pyproject.toml").is_file() else Path.home() / ("." + TOOL_PREFIX)
        root = Path(home or os.environ.get(ENV_PREFIX + "_HOME") or fallback).expanduser().resolve()
        path = Path(config_path or os.environ.get(ENV_PREFIX + "_CONFIG") or root / "config.toml").expanduser().resolve()
        data = tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        def resolve(value):
            p = Path(os.path.expandvars(value)).expanduser()
            return str((p if p.is_absolute() else path.parent / p).resolve()) if value else ""
        execution = data.get("execution", {})
        times = [execution.get(k, 14400) for k in ("timeout_seconds", "lock_timeout_seconds")]
        if any(type(v) is not int or not 1 <= v <= 86400 for v in times):
            raise ConfigurationError("execution timeouts must be integers in 1..86400")
        return cls(str(root), str(path), resolve(os.environ.get(ENV_PREFIX + "_RUNTIME") or
                   data.get("storage", {}).get("runtime_directory") or str(root / ".runtime")),
                   resolve(os.environ.get(ENV_PREFIX + "_HYPERMESH_PATH") or data.get("software", {}).get("hypermesh_path", "")), *times)

    def dump(self):
        return asdict(self)

    def preflight(self, override=None):
        exe = Path(override).expanduser().resolve() if override else Path(self.hypermesh_path)
        if not self.hypermesh_path and not override:
            raise ConfigurationError(f"Configure software.hypermesh_path in {self.config_path} or {ENV_PREFIX}_HYPERMESH_PATH")
        if not exe.is_file() or exe.name.lower() != "hmbatch.exe":
            raise ConfigurationError("hypermesh_path must point to the licensed hmbatch.exe")
        if os.name != "nt":
            raise ConfigurationError("Native execution requires Windows HyperMesh 2020")
        if not str(short_path(self.runtime_directory)).isascii():
            raise ConfigurationError("Use an ASCII runtime directory or a usable Windows 8.3 alias")
        return Config(**{**self.dump(), "hypermesh_path": str(exe)})


def identity(pid):
    if not pid:
        return None
    if os.name != "nt":
        try:
            text = Path(f"/proc/{pid}/stat").read_text()
            fields = text[text.rfind(")") + 2:].split()
            return None if fields[0] == "Z" else fields[19]
        except (OSError, IndexError):
            return None
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        status, stamps = wintypes.DWORD(), [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(status)) or status.value != 259:
            return None
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(s) for s in stamps)):
            return None
        return str((stamps[0].dwHighDateTime << 32) | stamps[0].dwLowDateTime)
    finally:
        kernel.CloseHandle(handle)


def process_options():
    return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}


def terminate_owned(pid, birth):
    if not birth:
        if identity(pid):
            raise NativeError("PROCESS_CLEANUP_FAILED", "Process identity missing; retained recovery manifest")
        return
    if identity(pid) != birth:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=20, **process_options())
    else:
        import signal
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 20
    while identity(pid) == birth and time.monotonic() < deadline:
        time.sleep(0.05)
    if identity(pid) == birth:
        raise NativeError("PROCESS_CLEANUP_FAILED", "Owned process exit not confirmed")


@contextmanager
def file_lock(path, timeout, cancelled=lambda: False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if stream.seek(0, 2) == 0:
            stream.write(b"0")
            stream.flush()
        started, acquired = time.monotonic(), False
        try:
            while not acquired:
                if cancelled():
                    raise InterruptedError("Cancelled while waiting for native lock")
                stream.seek(0)
                try:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                except OSError:
                    if time.monotonic() - started >= timeout:
                        raise TimeoutError("Native lock timed out")
                    time.sleep(0.05)
            yield
        finally:
            if acquired:
                stream.seek(0)
                if os.name == "nt":
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream, fcntl.LOCK_UN)


def tcl_data(value):
    if isinstance(value, dict):
        value = [item for pair in value.items() for item in pair]
    if isinstance(value, (list, tuple)):
        return " ".join(tcl_word(tcl_data(item)) for item in value)
    return "1" if value is True else "0" if value is False else str(value)


def tcl_word(value):
    if not value:
        return "{}"
    return "".join("\\" + c if c in " \\{}[]$;\"\t\r\n" else c for c in value)


def tcl_literal(value):
    return "[encoding convertfrom utf-8 [binary format H* {" + tcl_data(value).encode("utf-8").hex() + "}]]"


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "jobs.sqlite3"
        with self.connection() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, operation TEXT, status TEXT, created REAL, cancel INTEGER DEFAULT 0, pid INTEGER DEFAULT 0, birth TEXT, request TEXT, config TEXT, result TEXT, retry_of TEXT)")

    @contextmanager
    def connection(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def create(self, job_id, operation, request, config, retry_of=None):
        with self.connection() as c:
            c.execute("INSERT INTO jobs(id,operation,status,created,request,config,retry_of) VALUES(?,?,?,?,?,?,?)",
                      (job_id, operation, "queued", time.time(), json.dumps(request, allow_nan=False), json.dumps(config), retry_of))

    def get(self, job_id):
        with self.connection() as c:
            row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown job_id")
        job = dict(row)
        for key in ("request", "config", "result"):
            job[key] = json.loads(job[key]) if job[key] else None
        return job

    def list(self, limit=200):
        with self.connection() as c:
            ids = [r[0] for r in c.execute("SELECT id FROM jobs ORDER BY created DESC LIMIT ?", (limit,))]
        return [self.get(i) for i in ids]

    def owner(self, job_id, pid, birth):
        with self.connection() as c:
            c.execute("UPDATE jobs SET pid=?,birth=? WHERE id=? AND status='queued' AND pid=0", (pid, birth, job_id))

    def claim(self, job_id):
        with self.connection() as c:
            return bool(c.execute("UPDATE jobs SET status='running',pid=?,birth=? WHERE id=? AND status='queued' AND cancel=0",
                                  (os.getpid(), identity(os.getpid()), job_id)).rowcount)

    def finish(self, job_id, result):
        if result["status"] not in TERMINAL:
            raise ValueError("Terminal status required")
        with self.connection() as c:
            c.execute("UPDATE jobs SET status=?,result=? WHERE id=?", (result["status"], json.dumps(result, allow_nan=False), job_id))

    def cancel(self, job_id):
        self.get(job_id)
        with self.connection() as c:
            result = json.dumps(envelope(success=False, status="cancelled", job_id=job_id, error_code="CANCELLED"))
            if c.execute("UPDATE jobs SET status='cancelled',cancel=1,result=? WHERE id=? AND status='queued'", (result, job_id)).rowcount:
                return True
            return bool(c.execute("UPDATE jobs SET cancel=1 WHERE id=? AND status='running'", (job_id,)).rowcount)


def native_environment(exe, folder):
    env = os.environ.copy()
    desktop = next((p for p in exe.parents if p.name.lower() == "hwdesktop"), exe.parent)
    env.update(ALTAIR_HOME=str(desktop), HW_ROOTDIR=str(desktop), TMP=str(folder), TEMP=str(folder), TMPDIR=str(folder))
    bins = [desktop / "hm/bin/win64", desktop / "hw/bin/win64"]
    env["PATH"] = os.pathsep.join([*(str(p) for p in bins if p.is_dir()), env.get("PATH", "")])
    libraries = sorted((desktop / "hw/tcl").glob("tcl*/win64/lib/tcl*"))
    if libraries:
        env["TCL_LIBRARY"] = str(libraries[0])
    return env


def run_native(config, directory, operation, source, plan, cancelled):
    directory = Path(directory)
    folder = directory / operation
    folder.mkdir(parents=True, exist_ok=True)
    resources = directory / "resources"
    if not resources.exists():
        shutil.copytree(RESOURCES, resources)
    if any(not (resources / p.name).is_file() or digest(resources / p.name) != digest(p) for p in RESOURCES.iterdir() if p.is_file()):
        raise NativeError("CODE_VERSION_CHANGED", "Copied native assets differ from packaged assets")
    report, script = folder / "report.json", folder / "bootstrap.tcl"
    values = {**native_values(plan), "operation": operation, "input": str(short_path(source)),
              "output": str(short_path(directory / "working.hm")), "baseline": str(short_path(directory / "baseline.tcldict")),
              "report": str(short_path(report)), "progress": str(short_path(directory / "progress.json"))}
    words = " ".join(tcl_literal(item) for pair in values.items() for item in pair)
    script.write_text("namespace eval ::MeshBridge {}\nset ::MeshBridge::Request [dict create " + words + "]\nsource -encoding utf-8 " +
                      tcl_literal(str(short_path(resources / "driver.tcl"))) + "\n::MeshBridge::Dispatch\n", encoding="ascii")
    report.unlink(missing_ok=True)
    exe = Path(config.hypermesh_path)
    with (folder / "native.log").open("wb") as log:
        proc = subprocess.Popen([str(exe), "-tcl", str(short_path(script))], cwd=short_path(folder), env=native_environment(exe, short_path(folder)),
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **process_options())
        birth = identity(proc.pid)
        try:
            atomic_json(folder / "native-process.json", {"pid": proc.pid, "birth": birth})
            if not birth:
                proc.kill()
                proc.wait(timeout=20)
                raise NativeError("PROCESS_CLEANUP_FAILED", "Could not record native process identity")
            started = time.monotonic()
            while proc.poll() is None:
                reason = "CANCELLED" if cancelled() else "NATIVE_TIMEOUT" if time.monotonic() - started >= config.timeout_seconds else None
                if reason:
                    terminate_owned(proc.pid, birth)
                    proc.wait(timeout=20)
                    raise NativeError(reason, "Native execution stopped; output not published")
                time.sleep(0.05)
        except BaseException:
            if proc.poll() is None:
                terminate_owned(proc.pid, birth)
                proc.wait(timeout=20)
            raise
    if cancelled():
        raise NativeError("CANCELLED", "Cancelled before native acceptance")
    if not report.is_file():
        raise NativeError("NATIVE_RECEIPT_MISSING", f"HyperMesh exit {proc.returncode} returned no structured report; inspect native.log")
    result = json.loads(report.read_text(encoding="utf-8-sig"))
    if type(result) is not dict or proc.returncode or result.get("success") is not True:
        raise NativeError("NATIVE_STAGE_FAILED", str(result.get("error", "Native stage failed")) if isinstance(result, dict) else "Invalid report")
    return result


def publish_model(source, destination):
    destination = Path(destination)
    temporary = destination.with_name(destination.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as out, Path(source).open("rb") as inp:
            shutil.copyfileobj(inp, out)
            out.flush()
            os.fsync(out.fileno())
        if os.name == "nt":
            os.rename(temporary, destination)
        else:
            os.link(temporary, destination)
            temporary.unlink()
    finally:
        temporary.unlink(missing_ok=True)
    return digest(destination)


def recover_native(directory):
    for path in Path(directory).glob("*/native-process.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        terminate_owned(record["pid"], record.get("birth"))


def execute_job(store, job, executor=run_native):
    request, config = job["request"], Config(**job["config"])
    plan, directory = request["plan"], Path(request["directory"])
    def cancelled():
        return bool(store.get(job["id"])["cancel"])
    def check():
        if code_digest() != plan["code_sha256"] or digest(request["frozen_input"]) != plan["input_sha256"] or digest(plan["input_path"]) != plan["input_sha256"]:
            raise NativeError("INPUT_OR_CODE_CHANGED", "Input or code changed after submission")
        if cancelled():
            raise NativeError("CANCELLED", "Job cancelled")
    check()
    with file_lock(Path(config.runtime_directory) / "native.lock", config.lock_timeout_seconds, cancelled):
        for other in store.list(2147483647):
            if other["id"] == job["id"]:
                continue
            dead = bool(other["pid"]) and identity(other["pid"]) != other["birth"]
            abandoned = not other["pid"] and time.time() - other["created"] >= 300
            if (other["result"] or {}).get("cleanup_required") or (other["status"] in {"queued", "running", "interrupted"} and (dead or abandoned)):
                recover_native(other["request"]["directory"])
                store.finish(other["id"], envelope(success=False, status="interrupted", job_id=other["id"], cleanup_required=False))
        check()
        native = executor(config, directory, job["operation"], Path(request["frozen_input"]), plan, cancelled)
        check()
        if job["operation"] in {"inspect", "check"}:
            return envelope(success=True, status="completed", job_id=job["id"], operation=job["operation"],
                            model_path=plan["input_path"], model_sha256=plan["input_sha256"], code_sha256=plan["code_sha256"],
                            inspection=native, validation_status="passed" if job["operation"] == "check" else "not_requested",
                            validation_passed=job["operation"] == "check", solver_ready=False)
        working, baseline = directory / "working.hm", directory / "baseline.tcldict"
        pending = native.get("meshing_status") == "surface_pending"
        if native.get("saved") is not True or not working.is_file() or not baseline.is_file():
            raise NativeError("NATIVE_STAGE_FAILED", "No accepted saved working model/baseline")
        if not pending and native.get("meshing_status") != "passed":
            raise NativeError("NATIVE_STAGE_FAILED", "Meshing did not pass; no independent validation or publication")
        if pending and (plan.get("stage") != "surface" or plan.get("allow_surface_pending") is not True):
            raise NativeError("NATIVE_STAGE_FAILED", "Unrequested surface_pending output")
        hashes = digest(working), digest(baseline)
        receipt = executor(config, directory, "validate", working, plan, cancelled)
        check()
        if hashes != (digest(working), digest(baseline)):
            raise NativeError("VALIDATION_FAILED", "Checkpoint or baseline changed during independent reload")
        required = ["success", "preservation_passed", "reload_passed"]
        if not pending:
            required.append("quality_passed")
        if any(receipt.get(k) is not True for k in required):
            raise NativeError("VALIDATION_FAILED", "Independent reload/quality/preservation failed")
        output_sha = publish_model(working, plan["output_path"])
        if pending:
            return envelope(success=True, status="partial", job_id=job["id"], stage=plan["stage"],
                            meshing_status="surface_pending", validation_status="not_passed", validation_passed=False,
                            pending=True, resume_stage="volume", output_path=plan["output_path"], output_sha256=output_sha,
                            input_sha256=plan["input_sha256"], code_sha256=plan["code_sha256"], native=native,
                            validation=receipt, solver_ready=False)
        return envelope(success=True, status="completed", job_id=job["id"], stage=plan["stage"], meshing_status="passed",
                        validation_status="passed", validation_passed=True, output_path=plan["output_path"], output_sha256=output_sha,
                        input_sha256=plan["input_sha256"], code_sha256=plan["code_sha256"], native=native, validation=receipt, solver_ready=False)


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
            action = name.removeprefix(TOOL_PREFIX + "_")
            if action == "runtime_info":
                result = {"success": True, "status": "ready" if self.config.hypermesh_path and Path(self.config.hypermesh_path).is_file() and os.name == "nt" else "needs_configuration",
                          "configuration": self.config.dump(), "code_sha256": code_digest(),
                          "provenance": json.loads((RESOURCES / "provenance.json").read_text(encoding="utf-8")),
                          "native_verified": json.loads((RESOURCES / "provenance.json").read_text(encoding="utf-8")).get("native_end_to_end_verified", False),
                          "availability_scope": "configuration/file existence only", "units": "model_units", "tool_count": len(TOOLS)}
            elif action == "plan":
                result = {"success": True, "status": "planned", "plan": make_plan(**args)}
            elif action == "run":
                result = self.submit("run", validate_plan(args["plan"], args["confirmed"]), args["hypermesh_path"])
            elif action in {"inspect", "check"}:
                source = Path(args["input_path"]).expanduser().resolve(strict=True)
                if not source.is_file() or source.suffix.lower() != ".hm" or not source.stat().st_size:
                    raise ValueError("input_path must be a nonempty HM file")
                plan = {"input_path": str(source), "input_sha256": digest(source), "code_sha256": code_digest(),
                        "component_names": component_names(args["component_names"]), "parameters": parameters(args.get("parameters", {}))}
                result = self.submit(action, plan, args["hypermesh_path"])
            elif action in {"job_status", "job_result"}:
                job = self.observe(args["job_id"])
                result = {"success": True, "job_id": job["id"], "status": job["status"], "operation": job["operation"]}
                if action == "job_result":
                    result["result"] = job["result"]
                else:
                    path = Path(job["request"]["directory"]) / "progress.json"
                    try:
                        result["progress"] = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else None
                    except ValueError:
                        result["progress"] = None
            elif action == "job_log":
                directory = Path(self.store.get(args["job_id"])["request"]["directory"])
                logs = {}
                for path in [directory / "worker.log", *directory.glob("*/native.log")]:
                    if path.is_file():
                        with path.open("rb") as stream:
                            stream.seek(max(0, path.stat().st_size - 512000))
                            logs[path.relative_to(directory).as_posix()] = "\n".join(stream.read().decode("utf-8", errors="replace").splitlines()[-args["lines"]:])
                result = {"success": True, "logs": logs, "job_id": args["job_id"]}
            elif action == "cancel_job":
                result = {"success": True, "job_id": args["job_id"], "cancel_requested": self.store.cancel(args["job_id"])}
            elif action == "retry_job":
                if args["confirmed"] is not True:
                    raise ValueError("explicit confirmation required for retry")
                job = self.observe(args["job_id"])
                if job["status"] not in TERMINAL or job["status"] in {"completed", "partial"}:
                    raise ValueError("Retry requires a terminal failed job")
                plan = job["request"]["plan"]
                if job["operation"] == "run":
                    validate_plan(plan, True)
                if code_digest() != plan["code_sha256"] or digest(plan["input_path"]) != plan["input_sha256"] or digest(job["request"]["frozen_input"]) != plan["input_sha256"]:
                    raise ValueError("Input/code changed; create a new plan")
                result = self.submit(job["operation"], plan, config=Config(**job["config"]), retry_of=job["id"])
            else:
                result = {"success": True, "jobs": [{k: j[k] for k in ("id", "operation", "status", "created", "retry_of")} for j in self.store.list(args["limit"])]}
            return envelope(tool=name, **result)
        except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
            return envelope(tool=name, success=False, status="needs_configuration" if isinstance(exc, ConfigurationError) else "failed",
                            error_code=getattr(exc, "code", "REQUEST_FAILED"), error=str(exc))

    def submit(self, operation, plan, override=None, config=None, retry_of=None):
        config = (config or self.config).preflight(override)
        job_id = uuid.uuid4().hex[:24]
        directory = Path(config.runtime_directory) / "jobs" / job_id
        directory.mkdir(parents=True, exist_ok=False)
        frozen = directory / "input.hm"
        try:
            shutil.copy2(plan["input_path"], frozen)
            if digest(frozen) != plan["input_sha256"] or digest(plan["input_path"]) != plan["input_sha256"]:
                raise ValueError("Input changed while freezing")
            request = {"plan": plan, "frozen_input": str(frozen), "directory": str(directory)}
            atomic_json(directory / "request.json", request)
        except BaseException:
            shutil.rmtree(directory)
            raise
        store = Store(config.runtime_directory)
        store.create(job_id, operation, request, config.dump(), retry_of)
        try:
            env = os.environ.copy()
            env["PYTHONPATH"] = str(Path(__file__).parent.parent) + os.pathsep + env.get("PYTHONPATH", "")
            with (directory / "worker.log").open("ab") as log:
                proc = subprocess.Popen([sys.executable, "-m", __package__ + ".worker", "--runtime", config.runtime_directory, "--job-id", job_id],
                                        cwd=directory, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                        **({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else process_options()))
            birth = identity(proc.pid)
            if birth:
                store.owner(job_id, proc.pid, birth)
        except OSError as exc:
            store.finish(job_id, envelope(success=False, status="failed", job_id=job_id, error_code="WORKER_START_FAILED", error=str(exc)))
            raise
        return {"success": True, "status": "queued", "job_id": job_id, "input_sha256": plan["input_sha256"]}

    def observe(self, job_id):
        job = self.store.get(job_id)
        dead = bool(job["pid"]) and identity(job["pid"]) != job["birth"]
        abandoned = not job["pid"] and time.time() - job["created"] >= 300
        if job["status"] in {"queued", "running"} and (dead or abandoned):
            try:
                result = json.loads((Path(job["request"]["directory"]) / "result.json").read_text(encoding="utf-8"))
                if type(result) is not dict or result.get("job_id") != job_id or result.get("status") not in TERMINAL:
                    raise ValueError("Invalid receipt")
            except (OSError, ValueError):
                result = envelope(success=False, status="interrupted", job_id=job_id, cleanup_required=True, error_code="WORKER_INTERRUPTED")
            self.store.finish(job_id, result)
            job = self.store.get(job_id)
        return job


def worker_main(argv=None):
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--job-id", required=True)
    args = parser.parse_args(argv)
    store = Store(args.runtime)
    if not store.claim(args.job_id):
        return
    job = store.get(args.job_id)
    try:
        result = execute_job(store, job)
    except BaseException as exc:
        code = "CANCELLED" if isinstance(exc, InterruptedError) else getattr(exc, "code", "JOB_FAILED")
        result = envelope(success=False, status="cancelled" if code == "CANCELLED" else "failed", job_id=job["id"],
                          operation=job["operation"], error_code=code, error=str(exc), meshing_status="not_completed",
                          validation_status="not_passed", validation_passed=False, solver_ready=False,
                          artifacts={"job_directory": job["request"]["directory"], "frozen_input": job["request"]["frozen_input"],
                                     "diagnostic_model": str(Path(job["request"]["directory"]) / "working.hm") if (Path(job["request"]["directory"]) / "working.hm").is_file() else None},
                          cleanup_required=code == "PROCESS_CLEANUP_FAILED")
        print(f"{code}: {exc}", flush=True)
    atomic_json(Path(job["request"]["directory"]) / "result.json", result)
    store.finish(job["id"], result)
