"""Allowlisted native actions with durable diagnostics and isolated script copies."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import tomllib
from typing import Any

from .catalog import bundle_path, check_bundle
from .discovery import resolve_runtime_paths


class RuntimeError3Bar(RuntimeError):
    cleanup_required = False


ACTIONS = frozenset({"inspect", "build_case", "export_inp", "import_step"})
SEP = "\x1f"
TIMEOUT = {"inspect": 1800, "import_step": 3600, "build_case": 14400, "export_inp": 7200}


def find_config_path(path: str | Path | None = None) -> tuple[Path | None, bool]:
    explicit = path if path is not None else os.environ.get("THREEBAR_CONFIG", "")
    if explicit and str(explicit).strip():
        return Path(explicit).expanduser(), True
    repo_local = Path(__file__).resolve().parents[2] / "config" / "local.toml"
    if repo_local.is_file():
        return repo_local, False
    user_local = Path.home() / ".threebar" / "local.toml"
    if user_local.is_file():
        return user_local, False
    return None, False


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    config_path, is_explicit = find_config_path(path)
    if config_path is None:
        return {}
    if not config_path.is_file():
        if is_explicit:
            raise RuntimeError3Bar(f"local runtime configuration missing: {config_path}; copy config/config.example.toml")
        return {}
    data = tomllib.loads(config_path.read_text(encoding="utf-8-sig"))
    data["_config_dir"] = str(config_path.resolve().parent)
    data["_config_path"] = str(config_path.resolve())
    return data


def ensure_runtime(cfg: dict) -> dict:
    resolved = resolve_runtime_paths(cfg)
    paths = {}
    if not resolved["hmbatch_path"]:
        if resolved["hmbatch_selection"] == "needs_confirmation":
            listed = ", ".join(item["path"] for item in resolved["candidates"])
            raise RuntimeError3Bar(
                f"multiple local HyperMesh installations found; configure hmbatch_path in THREEBAR_CONFIG "
                f"or set HYPERMESH_BATCH_EXE: {listed}"
            )
        if resolved["hmbatch_selection"] == "invalid":
            raise RuntimeError3Bar(
                f"hmbatch_path executable/template file missing or empty: {resolved['hmbatch_configured_path']}"
            )
        raise RuntimeError3Bar(
            "hmbatch_path must be configured as a nonempty path (no local HyperMesh installation auto-discovered)"
        )
    paths["hmbatch_path"] = resolved["hmbatch_path"]

    if not resolved["template_path"]:
        if resolved["template_selection"] == "invalid":
            raise RuntimeError3Bar(
                f"template_path executable/template file missing or empty: {resolved['template_configured_path']}"
            )
        raise RuntimeError3Bar(
            "template_path must be configured as a nonempty path (Abaqus explicit template not found next to hmbatch.exe)"
        )
    paths["template_path"] = resolved["template_path"]
    simlab = cfg.get("simlab_path")
    if simlab is not None and str(simlab).strip():
        path = Path(simlab).expanduser()
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError3Bar(f"simlab_path executable missing or empty: {path}")
        paths["simlab_path"] = str(path.resolve())
    supplied = cfg.get("timeouts", {})
    if not isinstance(supplied, dict) or set(supplied) - ACTIONS:
        raise RuntimeError3Bar("timeouts must contain only known native actions")
    timeouts = {**TIMEOUT, **supplied}
    for action, value in timeouts.items():
        if type(value) is not int or value <= 0:
            raise RuntimeError3Bar(f"timeout for {action} must be a positive integer")
    resources = Path(cfg.get("scripts_dir") or bundle_path()).resolve()
    report = check_bundle(resources)
    if not report["ok"]:
        absent = [name for name, row in report["files"].items() if row["status"] != "present"]
        raise RuntimeError3Bar("script bundle incomplete: " + ", ".join(absent or ["Mat/ExplicitMat/*.inp"]))
    diagnostics = Path(cfg.get("diagnostics_dir") or Path(tempfile.gettempdir()) / "threebar-diagnostics").expanduser()
    if not diagnostics.is_absolute():
        diagnostics = Path(cfg.get("_config_dir", Path.cwd())) / diagnostics
    diagnostics = diagnostics.resolve()
    if diagnostics.is_relative_to(resources):
        raise RuntimeError3Bar("diagnostics directory must be outside the source script bundle")
    return {**paths, "scripts_dir": str(resources), "bundle": report,
            "timeouts": timeouts, "diagnostics_dir": str(diagnostics)}


def _encode(params: dict) -> str:
    rows = []
    for key, value in params.items():
        if not isinstance(key, str) or not key.replace("_", "").isalnum():
            raise RuntimeError3Bar("invalid parameter key")
        if value is None:
            continue
        values = value if isinstance(value, (list, tuple)) else [value]
        parts = []
        for item in values:
            text = "true" if item is True else "false" if item is False else str(item)
            if any(char in text for char in "\r\n=\x1f"):
                raise RuntimeError3Bar("invalid parameter value for " + key)
            parts.append(text)
        rows.append(key + "=" + SEP.join(parts))
    return "\n".join(rows) + "\n"


def _decode(text: str) -> dict[str, str]:
    rows = {}
    for raw in text.splitlines():
        if "=" in raw:
            key, _, value = raw.partition("=")
            rows[key.strip()] = value.strip()
    return rows


def _kill(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        done = subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=25)
        if done.returncode:
            raise RuntimeError3Bar("owned native process-tree termination failed")
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait(timeout=20)
    if proc.poll() is None:
        raise RuntimeError3Bar("owned native process exit was not confirmed")


def _write_outcome(root, value):
    (root / "outcome.json").write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _claim_path(path: Path) -> None:
    (path / ".threebar-owned").write_text(str(os.getpid()), encoding="ascii")


def _claimed_paths(cfg: dict) -> set[Path]:
    base = Path(ensure_runtime(cfg)["diagnostics_dir"])
    if not base.is_dir():
        return set()
    owned = set()
    for path in base.glob("threebar_*"):
        if not path.is_dir() or path.is_symlink():
            continue
        claim = path / ".threebar-owned"
        if claim.is_file() and claim.read_text(encoding="ascii").strip() == str(os.getpid()):
            owned.add(path.resolve())
    return owned


def create_workspace(cfg: dict) -> Path:
    """Create an owned temporary workspace under the configured diagnostics root."""
    config = ensure_runtime(cfg)
    base = Path(config["diagnostics_dir"])
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = Path(tempfile.mkdtemp(prefix="threebar_work_", dir=base))
    _claim_path(path)
    return path


def cleanup_diagnostics(cfg: dict, paths) -> list[str]:
    """Delete only diagnostics roots created by this ThreeBar runtime."""
    config = ensure_runtime(cfg)
    base = Path(config["diagnostics_dir"]).resolve()
    owned = []
    for raw in paths:
        if not raw:
            continue
        path = Path(raw)
        if path.is_symlink():
            raise RuntimeError3Bar("refusing to clean symlinked diagnostics path: " + str(path))
        try:
            resolved = path.resolve()
        except OSError as exc:
            raise RuntimeError3Bar("cannot resolve diagnostics path: " + str(path)) from exc
        if resolved.parent != base or not resolved.name.startswith("threebar_") or resolved not in _claimed_paths(cfg):
            raise RuntimeError3Bar("refusing to clean unowned diagnostics path: " + str(path))
        owned.append(resolved)
    for path in owned:
        if path.exists() and (path.is_symlink() or not path.is_dir()):
            raise RuntimeError3Bar("diagnostics path is not a directory: " + str(path))
    removed = []
    for path in owned:
        if not path.exists():
            continue
        shutil.rmtree(path)
        removed.append(str(path))
    try:
        base.rmdir()
    except OSError:
        pass
    return removed


class NativeRunner:
    def __init__(self, cfg: dict):
        self.cfg = cfg

    def __call__(self, action: str, params: dict) -> dict:
        if action not in ACTIONS:
            raise RuntimeError3Bar("unsupported native action: " + str(action))
        config = ensure_runtime(self.cfg)
        base = Path(config["diagnostics_dir"])
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
        root = Path(tempfile.mkdtemp(prefix=f"threebar_{action}_", dir=base))
        _claim_path(root)
        scripts = root / "scripts"
        proc = None
        stopped = False
        cleanup_required = False
        try:
            shutil.copytree(config["scripts_dir"], scripts)
            driver = scripts / "3bar_batch.tcl"
            original = driver.read_text(encoding="utf-8")
            prior = "        ::Batch::LoadWizard\n        ::Batch::NeutralizeWizardUi\n        ::Batch::BuildTrees\n\n        set action"
            if original.count(prior) != 1:
                raise RuntimeError3Bar("unsupported 3bar_batch.tcl version; refuse native execution")
            driver.write_text(original.replace(prior, "        set action", 1), encoding="utf-8")
            (scripts / "hypermesh.ini").write_text(config["template_path"].replace("\\", "/") + "\n", encoding="utf-8")
            env = dict(os.environ)
            hm_exe = Path(config["hmbatch_path"]).resolve()
            hwdesktop = next((p for p in hm_exe.parents if p.name.lower() == "hwdesktop"), None)
            if hwdesktop is not None:
                env["ALTAIR_HOME"] = str(hwdesktop)
                env["HW_ROOTDIR"] = str(hwdesktop)
            hm_tmp = root / "hm_tmp"
            hm_tmp.mkdir(parents=True, exist_ok=True)
            env.update(TEMP=str(hm_tmp), TMP=str(hm_tmp), TMPDIR=str(hm_tmp),
                       BATCH_SCRIPT_DIR=str(scripts), NEWTETMESH_SIMLAB_PATH=config.get("simlab_path", ""),
                       NEWTETMESH_TASK_DIR=str(root / "newtetmesh"),
                       THREEBAR_INP_EXPORT_DIR=str(root / "inp-export"),
                       BATCH_INPUT=str(root / "request.txt"), BATCH_OUTPUT=str(root / "response.txt"),
                       BATCH_LOG=str(root / "native.log"))
            payload = {**params, "action": action, "material_mapping_csv": str(scripts / "Mat/MaterialMapping.csv"),
                       "material_library_dir": str(scripts / "Mat/ExplicitMat")}
            (root / "request.txt").write_text(_encode(payload), encoding="utf-8")
            options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
            response = root / "response.txt"
            native_log = root / "native.log"
            max_startup_retries = 4
            for attempt in range(max_startup_retries + 1):
                stopped = False
                with (root / "stdout.log").open("wb") as log:
                    proc = subprocess.Popen([config["hmbatch_path"], "-tcl", str(driver)],
                                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                            cwd=root, env=env, **options)
                    try:
                        out, _ = proc.communicate(timeout=config["timeouts"][action])
                        stopped = True
                        if out:
                            log.write(out if isinstance(out, bytes) else str(out).encode("utf-8"))
                    except BaseException as exc:
                        try:
                            _kill(proc)
                            stopped = True
                        except BaseException as cleanup:
                            cleanup_required = True
                            error = RuntimeError3Bar("native process cleanup unconfirmed; do not retry until manually checked")
                            error.cleanup_required = True
                            raise error from cleanup
                        if isinstance(exc, subprocess.TimeoutExpired):
                            raise RuntimeError3Bar(f"{action} native process timed out; output was not accepted") from exc
                        raise
                # Retry only transient pre-TCL hmbatch startup exits (e.g. exit 104 banner-only)
                if proc.returncode != 0 and not response.is_file() and not native_log.is_file() and attempt < max_startup_retries:
                    time.sleep(attempt + 1)
                    continue
                break
            if not response.is_file():
                raise RuntimeError3Bar(f"{action} returned without response (exit {proc.returncode})")
            data = _decode(response.read_text(encoding="utf-8-sig"))
            data["_returncode"] = proc.returncode
            if proc.returncode != 0 and data.get("status") == "ok":
                raise RuntimeError3Bar(f"{action} reported success but process failed")
            self._decode_fields(action, data)
            data["diagnostics_dir"] = str(root)
            if data.get("status") != "ok":
                data["error"] = str(data.get("error", "native action failed")) + f"; diagnostics: {root}"
            _write_outcome(root, {"action": action, "status": data.get("status"),
                                  "returncode": proc.returncode, "cleanup_required": False})
            return data
        except BaseException as exc:
            # No environment or credential/configuration dump is stored in the receipt.
            try:
                _write_outcome(root, {"action": action, "status": "failed", "error": str(exc),
                                      "cleanup_required": cleanup_required})
            except OSError:
                pass
            if isinstance(exc, Exception):
                error = exc if isinstance(exc, RuntimeError3Bar) else RuntimeError3Bar(str(exc))
                error.args = (str(error) + f"; diagnostics: {root}",)
                error.diagnostics_dir = str(root)
                error.cleanup_required = cleanup_required
                if error is exc:
                    raise
                raise error from exc
            exc.add_note(f"diagnostics: {root}; cleanup_required={cleanup_required}")
            raise
        finally:
            # A failed cleanup keeps scripts too: live native processes may still need them.
            if stopped or proc is None:
                shutil.rmtree(scripts, ignore_errors=True)

    @staticmethod
    def _decode_fields(action, data):
        for key in ("check_details", "final_components", "undeleted_components", "inp_files",
                    "metal_candidates", "plastic_candidates", "other_candidates", "metal_solid_ids", "plastic_solid_ids"):
            if key in data:
                data[key] = [part for part in data[key].split(SEP) if part]
        if action not in {"inspect", "import_step"}:
            return
        count = int(data.get("component_count", "0"))
        data["components"] = []
        for index in range(count):
            prefix = f"comp.{index}."
            row = {"name": data.get(prefix + "name", ""),
                   "solids": int(data.get(prefix + "solids", "0"))}
            if action == "inspect":
                row["solid_ids"] = [part for part in data.get(prefix + "solid_ids", "").split(SEP) if part]
                row["has_mesh"] = data.get(prefix + "has_mesh") == "1"
            else:
                row.update(elems=int(data.get(prefix + "elems", "0")),
                           **{"class": data.get(prefix + "class", "other")})
            data["components"].append(row)


def run_action(action: str, params: dict, config: dict) -> dict:
    return NativeRunner(config)(action, params)
