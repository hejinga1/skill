"""Local monitor lifecycle, scoped by its private state path and PID birth identity."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil
from .config import Context, RequestError
from .transport import _openssh_env


def status(config):
    path = config.state / "monitor.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        process = psutil.Process(value["pid"])
        active = process.is_running() and abs(process.create_time() - value["created"]) < 0.01
        return {"active": active, "pid": value["pid"] if active else None}
    except (OSError, ValueError, KeyError, psutil.Error):
        return {"active": False, "pid": None}


def start(config):
    if config.mode != "local":
        raise RequestError("IDENTITY_PROVIDER_REQUIRED", "Shared monitoring must use its trusted hosted identity adapters")
    config.ensure_state()
    current = status(config)
    if current["active"]:
        return current
    environment = _openssh_env()
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent) + os.pathsep + environment.get("PYTHONPATH", "")
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else None
    options = {"creationflags": flags} if flags is not None else {"start_new_session": True}
    with (config.state / "monitor.log").open("ab") as log:
        subprocess.Popen([sys.executable, "-m", "hpcbridge.worker", "--config", str(config.path)],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=environment, **options)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        current = status(config)
        if current["active"]:
            return current
        time.sleep(0.1)
    raise RequestError("MONITOR_START_UNCONFIRMED", "Monitor start was not confirmed; inspect the private monitor log")


def stop(config):
    current = status(config)
    if not current["active"]:
        return {"active": False, "stopped": False}
    manifest = json.loads((config.state / "monitor.json").read_text())
    if manifest.get("principal") != Context.local().principal_id:
        raise RequestError("FORBIDDEN", "Monitor belongs to another local principal")
    process = psutil.Process(current["pid"])
    if abs(process.create_time() - manifest["created"]) >= 0.01:
        raise RequestError("MONITOR_CHANGED", "PID identity changed; no process was stopped")
    process.terminate()
    process.wait(timeout=15)
    return {"active": False, "stopped": True, "slurm_jobs_cancelled": False}
