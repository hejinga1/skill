from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import sysconfig
from dataclasses import dataclass
from importlib import metadata, resources
from pathlib import Path
from typing import Mapping


class ToolkitError(RuntimeError):
    """A user-facing toolkit error."""


@dataclass(frozen=True)
class CommandResult:
    command: list[str]
    returncode: int
    stdout: str = ""
    stderr: str = ""


def data_dir() -> Path:
    override = os.environ.get("CAE_TOOLKIT_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "CAEToolkit"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "cae-toolkit"


def runtime_root() -> Path:
    override = os.environ.get("CAE_TOOLKIT_HOME")
    if override:
        return Path(override).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


MACHINE_ENV_ALLOWLIST = frozenset({
    "THREEBAR_CONFIG", "THREEBAR_HMBATCH_PATH", "THREEBAR_TEMPLATE_PATH", "THREEBAR_BUNDLE",
    "HPCBRIDGE_CONFIG",
    "STIFFNESS_POST_CONFIG", "STIFFNESS_POST_ABAQUS_EXECUTABLE",
    "HYPERMESH_EXPERT_CONFIG",
    "HYPERMESH_BATCH_EXE", "GEOM_CLEAN_ROOT",
    "TET_MESH_OPT_HYPERMESH_PATH", "TET_MESH_OPT_SIMLAB_PATH", "TET_MESH_OPT_CONFIG",
    "GLASSMESH_HYPERMESH_PATH", "GLASSMESH_CONFIG",
    "PINGBIGAIMESH_HYPERMESH_PATH", "PINGBIGAIMESH_CONFIG",
    "ENVELOPEMESH_HYPERMESH_PATH", "ENVELOPEMESH_CONFIG",
    "SCREWMESH_HYPERMESH_PATH", "SCREWMESH_CONFIG",
    "PCBMESH_HYPERMESH_PATH", "PCBMESH_CONFIG",
    "FPCMESH_HYPERMESH_PATH", "FPCMESH_CONFIG",
})


def load_machine_env() -> dict[str, str]:
    """Load allowlisted non-secret local machine path defaults next to this venv or unified root."""
    if os.environ.get("CAE_TOOLKIT_DISABLE_MACHINE_ENV"):
        return {}
    candidates = [
        Path(sys.prefix).resolve().parent / "config" / "machine_env.json",
        data_dir() / "current" / "config" / "machine_env.json",
    ]
    seen: set[str] = set()
    for path in candidates:
        key = str(path).casefold()
        if key in seen:
            continue
        seen.add(key)
        if not path.is_file():
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        return {
            str(k): str(v)
            for k, v in raw.items()
            if k in MACHINE_ENV_ALLOWLIST and isinstance(v, str) and v.strip()
        }
    return {}


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ToolkitError(f"Cannot read registry {path}: {exc}") from exc


def load_registry(extra: Mapping[str, str] | None = None) -> dict:
    """Load bundled projects and optional external project registrations."""
    registries = [_read_json(resources.files("cae_toolkit").joinpath("resources/projects.json"))]
    if extra is None:
        extra = {"CAE_TOOLKIT_REGISTRY": os.environ.get("CAE_TOOLKIT_REGISTRY", "")}
    for variable in extra:
        value = os.environ.get(variable, "").strip()
        if value:
            registries.append(_read_json(Path(value).expanduser()))
    projects: dict[str, dict] = {}
    for registry in registries:
        if registry.get("schema_version") != 1:
            raise ToolkitError("Project registry schema_version must be 1")
        entries = registry.get("projects", [])
        if isinstance(entries, dict):
            entries = [{"id": key, **value} for key, value in entries.items()]
        for project in entries:
            project_id = project.get("id")
            command = project.get("command")
            if not isinstance(project_id, str) or not project_id or project_id in projects:
                raise ToolkitError(f"Invalid or duplicate project id: {project_id!r}")
            if not isinstance(command, str) or not command:
                raise ToolkitError(f"Project {project_id} has no command")
            projects[project_id] = {**project, "command": command.split()}
    return {"schema_version": 1, "projects": projects}


def find_command(project: Mapping[str, object]) -> str | None:
    override = os.environ.get(str(project.get("command_env", "")), "")
    if override:
        resolved = shutil.which(override)
        if resolved:
            return resolved
    configured = project.get("command_path")
    if configured:
        candidate = Path(str(configured)).expanduser()
        if candidate.is_file():
            return str(candidate)
    command = str(project["command"][0])
    if os.path.dirname(command):
        return shutil.which(command)
    # Absolute candidates avoid Windows' implicit current-directory search.
    local_command = str(Path(sysconfig.get_path("scripts")) / command)
    suffixes = [""]
    if os.name == "nt":
        extensions = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD")
        suffixes += [extension for extension in extensions.split(os.pathsep) if extension]
    for suffix in suffixes:
        local = shutil.which(local_command + suffix)
        if local:
            return local
    return shutil.which(command)


def installed_version(project: Mapping[str, object]) -> str | None:
    package = project.get("package")
    if not package:
        return None
    try:
        return metadata.version(str(package))
    except metadata.PackageNotFoundError:
        return None


def capabilities(registry: dict | None = None) -> dict:
    registry = registry or load_registry()
    result = []
    for project_id, project in sorted(registry["projects"].items()):
        executable = find_command(project)
        result.append({
            "id": project_id,
            "description": project.get("description", ""),
            "version": installed_version(project),
            "expected_version": project.get("version"),
            "available": executable is not None,
            "command": project["command"],
            "resolved_command": executable,
        })
    return {"schema_version": 1, "projects": result}


def run_project(project_id: str, arguments: list[str], registry: dict | None = None) -> CommandResult:
    registry = registry or load_registry()
    project = registry["projects"].get(project_id)
    if project is None:
        raise ToolkitError(f"Unknown project {project_id!r}; run 'cae capabilities'")
    executable = find_command(project)
    if executable is None:
        raise ToolkitError(f"Command for {project_id} is not installed: {project['command'][0]}")
    command = [executable, *project["command"][1:], *arguments]
    env = os.environ.copy()
    if os.name == "nt":
        # MCP stdio clients on Windows often filter inherited env vars and omit ProgramData/WINDIR,
        # which breaks System32 OpenSSH (exit 255) and other Windows system tools.
        lower_map = {k.lower(): k for k in env}
        def _win_get(name: str) -> str:
            k = lower_map.get(name.lower())
            return env.get(k, "") if k else ""
        def _win_default(name: str, value: str) -> None:
            if not _win_get(name) and value:
                env[name] = value
                lower_map[name.lower()] = name
        drive = _win_get("SystemDrive") or "C:"
        _win_default("SystemDrive", drive)
        sys_root = _win_get("SystemRoot") or _win_get("WINDIR") or f"{drive}\\Windows"
        _win_default("SystemRoot", sys_root)
        _win_default("WINDIR", sys_root)
        prog_data = _win_get("ProgramData") or _win_get("ALLUSERSPROFILE") or f"{drive}\\ProgramData"
        _win_default("ProgramData", prog_data)
        _win_default("ALLUSERSPROFILE", prog_data)
        _win_default("ComSpec", f"{sys_root}\\System32\\cmd.exe")
    for key, value in load_machine_env().items():
        env.setdefault(key, value)
    scripts = sysconfig.get_path("scripts")
    parent_path = env.get("PATH", "")
    env["PATH"] = scripts + (os.pathsep + parent_path if parent_path else "")
    env["CAE_TOOLKIT_HOME"] = str(runtime_root())
    env["CAE_TOOLKIT_DATA_DIR"] = str(data_dir())
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(command, text=True, encoding="utf-8", errors="replace",
                               capture_output=True, env=env, stdin=subprocess.DEVNULL, check=False)
    return CommandResult(command, completed.returncode, completed.stdout, completed.stderr)
