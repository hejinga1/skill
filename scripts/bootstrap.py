"""Agent-driven selective bootstrap for CAEToolkit projects and Skills."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import uuid
import zipfile

MCP_NAME = "cae-toolkit"
DEFAULT_SKILL = "hpcbridge"
SKILL_PROJECT_ALIASES = {"threebar": "threebar-assistant"}


def run(command, *, cwd=None, env=None, check=True, capture=True, input_text=None, timeout=None):
    result = subprocess.run(
        [str(item) for item in command], cwd=str(cwd) if cwd else None, env=env,
        text=True, capture_output=capture, encoding="utf-8", errors="replace", check=False,
        input=input_text, stdin=subprocess.DEVNULL if input_text is None else None, timeout=timeout,
    )
    if check and result.returncode:
        if input_text is not None:
            raise RuntimeError(f"command failed ({result.returncode}); stdin payload and output withheld")
        detail = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(map(str, command))}\n{detail}")
    return result


def find_python(explicit: str | None = None) -> str:
    if explicit:
        candidate = Path(explicit).expanduser()
        if not candidate.is_file():
            raise RuntimeError(f"Python not found: {candidate}")
        return str(candidate.absolute())
    launcher = shutil.which("py")
    if launcher:
        value = run([launcher, "-3", "-c", "import sys; print(sys.executable)"]).stdout.strip()
        if value and Path(value).is_file():
            return value
    python = shutil.which("python")
    if python:
        return python
    raise RuntimeError("Python 3.11+ was not found; install Python or pass --python")


def persistent_path(value: str | Path, label: str) -> Path:
    # Keep a venv launcher symlink as the command, but validate its resolved target too.
    path = Path(value).expanduser().absolute()
    transient = {"temp", "tmp", ".tmp", ".test-tmp", "__pycache__"}
    roots = [os.environ[key] for key in ("TEMP", "TMP", "TMPDIR") if os.environ.get(key)]
    if os.name != "nt":
        roots.extend(("/tmp", "/var/tmp", "/private/tmp"))
    for candidate in (path, path.resolve()):
        parts = [part.rstrip(" .").casefold() for part in candidate.parts]
        if any(part in transient or part.startswith(("multica-task-", "pytest-of-", "step-run-")) for part in parts):
            raise RuntimeError(f"{label} must be persistent, outside task/temporary directories: {path}")
        for root in roots:
            if candidate.is_relative_to(Path(root).expanduser().resolve()):
                raise RuntimeError(f"{label} cannot be inside a temporary root: {path}")
    return path


def default_install_root(skills: list[str], agent_id: str | None, profile: str | None = None) -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "CAEToolkit"
    owner = hashlib.sha256(agent_id.encode()).hexdigest()[:12] if agent_id else "local"
    selection = hashlib.sha256(json.dumps([profile, sorted(set(skills))]).encode()).hexdigest()[:12]
    return base / "deployments" / owner / selection


def validate_python(python: Path) -> dict:
    python = persistent_path(python, "Python executable")
    if not python.is_file():
        raise RuntimeError(f"Python executable is missing: {python}")
    code = ("import sys,json; print(json.dumps({'executable':sys.executable,"
            "'prefix':sys.prefix,'base_prefix':sys.base_prefix,'version':list(sys.version_info[:3])}))")
    info = json.loads(run([python, "-I", "-c", code], timeout=20).stdout)
    if tuple(info["version"]) < (3, 11):
        raise RuntimeError("Python 3.11+ is required")
    for key in ("executable", "prefix", "base_prefix"):
        persistent_path(info[key], "Python " + key)
    if Path(info["executable"]).resolve() != python.resolve():
        raise RuntimeError("Selected Python does not match the executed interpreter")
    return info


def ensure_venv(install_root: Path, python: str) -> Path:
    environment = install_root / "venv"
    if not environment.exists():
        run([python, "-I", "-m", "venv", environment])
    executable = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not executable.is_file():
        raise RuntimeError(f"Virtual environment Python is missing: {executable}")
    return executable


def configure_temporary_directory(install_root: Path, build_root: Path | None = None) -> Path:
    directory = (build_root or install_root / ".tmp").expanduser().resolve()
    if install_root.resolve().is_relative_to(directory):
        raise RuntimeError("BuildRoot must not contain InstallRoot; only build scratch may be temporary")
    if directory.is_relative_to((install_root / "venv").resolve()):
        raise RuntimeError("BuildRoot cannot be placed inside the runtime virtual environment")
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(prefix="cae-bootstrap-", dir=directory):
            pass
    except OSError as exc:
        raise RuntimeError(f"Bootstrap temporary directory is not writable: {directory}") from exc
    os.environ.update(TEMP=str(directory), TMP=str(directory), TMPDIR=str(directory),
                      PIP_CACHE_DIR=str(directory / "pip-cache"))
    tempfile.tempdir = str(directory)
    return directory


def build_requirements(source: Path) -> list[str]:
    metadata = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))
    return metadata.get("build-system", {}).get("requires", [])


def build_dependency_status(python: Path, requirements: list[str]) -> dict[str, bool]:
    code = ("import importlib.metadata as m, json, sys; "
            "from pip._vendor.packaging.requirements import Requirement; "
            "reqs=json.loads(sys.argv[1]); "
            "result={}; "
            "\nfor text in reqs:\n"
            " r=Requirement(text)\n"
            " if r.marker is not None and not r.marker.evaluate():\n"
            "  result[text]=True; continue\n"
            " try: version=m.version(r.name)\n"
            " except m.PackageNotFoundError:\n"
            "  result[text]=False; continue\n"
            " result[text]=r.specifier.contains(version, prereleases=True)\n"
            "print(json.dumps(result))")
    result = run([python, "-I", "-c", code, json.dumps(requirements)])
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Target Python returned invalid build dependency status") from exc


def prepare_build_requirements(python: Path, source: Path, wheelhouse: Path | None) -> None:
    requirements = build_requirements(source)
    if not requirements:
        return
    status = build_dependency_status(python, requirements)
    if all(status.values()):
        return
    pending = [item for item in requirements if not status[item]]
    command = [python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input"]
    if wheelhouse is not None:
        command += ["--no-index", "--find-links", str(wheelhouse)]
    run([*command, *pending])
    if not all(build_dependency_status(python, requirements).values()):
        raise RuntimeError("Target Python still does not satisfy the declared build requirements")


def install_local(python: Path, source: Path, extras: str = "", no_deps: bool = False,
                  wheelhouse: Path | None = None) -> None:
    if source.is_dir():
        prepare_build_requirements(python, source, wheelhouse)
    command = [python, "-m", "pip", "install", "--disable-pip-version-check", "--no-build-isolation"]
    if no_deps:
        command.append("--no-deps")
    if wheelhouse:
        command += ["--no-index", "--find-links", str(wheelhouse)]
    if source.is_dir():
        build_root = Path(tempfile.mkdtemp(prefix="cae-build-"))
        target = build_root / source.name
        try:
            shutil.copytree(source, target, ignore=shutil.ignore_patterns(
                ".git", ".venv", "venv", "build", "dist", ".tmp", "state", "__pycache__", "*.egg-info"))
            command.append(str(target) + extras)
            run(command)
        finally:
            shutil.rmtree(build_root, ignore_errors=True)
    else:
        command.append(str(source) + extras)
        run(command)


def locate_repo(source_root: str | None, repo_url: str | None, ref: str | None, workspace: Path) -> Path:
    if source_root and repo_url:
        raise RuntimeError("--source-root and --repo-url are mutually exclusive")
    if ref and not repo_url:
        raise RuntimeError("--ref requires --repo-url; use a pre-checked-out directory for --source-root")
    if source_root:
        root = Path(source_root).expanduser().resolve()
    elif repo_url:
        destination = workspace / "source" / "CAE-Agent-Toolkit"
        if destination.exists():
            run(["git", "-C", destination, "fetch", "--tags", "--force"])
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            run(["git", "clone", repo_url, destination])
        if ref:
            run(["git", "-C", destination, "checkout", "--detach", ref])
        root = destination.resolve()
    else:
        root = Path(__file__).resolve().parents[1]
    if not (root / "CAEToolkit" / "pyproject.toml").is_file():
        raise RuntimeError(f"Not a CAE Agent Toolkit repository root: {root}")
    return root


def load_projects(repo: Path) -> dict[str, dict]:
    data = tomllib.loads((repo / "projects.toml").read_text(encoding="utf-8"))
    return {item["id"]: item for item in data.get("projects", [])}


def load_registry(repo: Path) -> dict[str, dict]:
    path = repo / "CAEToolkit" / "src" / "cae_toolkit" / "resources" / "projects.json"
    return json.loads(path.read_text(encoding="utf-8"))["projects"]


def discover_skills(repo: Path) -> dict[str, dict]:
    root = repo / "CAEToolkit" / "skills"
    skills = {}
    for directory in sorted(root.iterdir()):
        manifest = directory / "skill.toml"
        if not manifest.is_file():
            continue
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        skills[data["id"]] = {**data, "path": directory}
    return skills


def build_skill_map(repo: Path) -> dict[str, str | None]:
    projects = load_projects(repo)
    registry = load_registry(repo)
    result = {}
    for skill_id in discover_skills(repo):
        if skill_id == "cae-orchestrator":
            result[skill_id] = None
            continue
        project_id = SKILL_PROJECT_ALIASES.get(skill_id, skill_id)
        if project_id not in projects and skill_id in registry:
            registered = registry[skill_id]
            for candidate in projects.values():
                if (candidate.get("package") == registered.get("package")
                        or candidate.get("cli") == registered.get("command")):
                    project_id = candidate["id"]
                    break
        if project_id not in projects:
            raise RuntimeError(f"No project mapping for Skill: {skill_id}")
        result[skill_id] = project_id
    return result


def select_skills(repo: Path, requested: list[str] | None, profile: str | None) -> list[str]:
    available = discover_skills(repo)
    if profile == "full":
        selected = sorted(available)
    elif profile == "hpc":
        selected = [DEFAULT_SKILL]
    elif requested:
        selected = requested
    else:
        selected = [DEFAULT_SKILL]
    unknown = sorted(set(selected) - set(available))
    if unknown:
        raise RuntimeError(f"Unknown Skill(s): {', '.join(unknown)}")
    return list(dict.fromkeys(selected))


def registry_id_for_project(project: dict, registry: dict[str, dict]) -> str:
    for registry_id, item in registry.items():
        if (item.get("package") == project.get("package")
                or item.get("command") == project.get("cli")):
            return registry_id
    return project["id"]


def build_selected_skill(repo: Path, python: Path, skill_id: str, output: Path) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    code = (
        "from pathlib import Path; from cae_toolkit.skills import build_skill; "
        f"print(build_skill(Path({str(repo / 'CAEToolkit' / 'skills' / skill_id)!r}), Path({str(output)!r})))"
    )
    result = run([python, "-I", "-c", code], cwd=repo / "CAEToolkit")
    skill = Path(result.stdout.strip())
    if not skill.is_file():
        raise RuntimeError(f"Skill build did not produce a ZIP: {skill_id}")
    return skill


def render_hpc_config(repo: Path, install_root: Path, destination: Path) -> None:
    template = repo / "HPC" / "HPCBridge" / "deploy" / "ehpc" / "hpcbridge.toml.example"
    if not template.is_file():
        template = repo / "HPC" / "HPCBridge" / "config.example.toml"
    text = template.read_text(encoding="utf-8")
    state = (install_root / "state" / "hpcbridge").as_posix().replace("\\", "/")
    line = f'state_directory = "{state}"'
    if "state_directory" in text:
        text = "\n".join(line if item.strip().startswith("state_directory") else item
                         for item in text.splitlines()) + "\n"
    else:
        text = text.replace("[storage]\n", f"[storage]\n{line}\n", 1)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        destination.write_text(text, encoding="utf-8")


def write_mcp_config(python: Path, destination: Path, hpc_config: Path | None = None) -> None:
    python = persistent_path(python, "MCP Python")
    if not python.is_file():
        raise RuntimeError(f"MCP Python is missing: {python}")
    environment = {"HPCBRIDGE_CONFIG": str(hpc_config)} if hpc_config else {}
    payload = {"mcpServers": {MCP_NAME: {
        "command": str(python), "args": ["-I", "-m", "cae_toolkit.mcp_server"], "env": environment,
    }}}
    if destination.exists() and json.loads(destination.read_text(encoding="utf-8")) != payload:
        raise RuntimeError("Existing MCP configuration differs; choose a separate InstallRoot")
    write_receipt(destination, payload)


def multica_json(multica: str, arguments: list[str], *, input_text=None) -> object:
    result = run([multica, *arguments, "--output", "json"], input_text=input_text, timeout=60, check=False)
    if result.returncode:
        raise RuntimeError(f"TeamX {' '.join(arguments[:2])} failed ({result.returncode}); output withheld to protect configuration")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("TeamX returned invalid JSON; response contents withheld") from exc


def teamx_snapshot(multica: str, agent_id: str) -> tuple[dict, list]:
    agent = multica_json(multica, ["agent", "get", agent_id])
    if agent.get("id") != agent_id or agent.get("archived_at"):
        raise RuntimeError("Target Agent is missing or archived")
    if agent.get("mcp_config_redacted"):
        raise RuntimeError("Agent MCP configuration is redacted; refusing to overwrite unknown entries")
    config = agent.get("mcp_config") or {}
    if isinstance(config, str):
        config = json.loads(config)
    if not isinstance(config, dict) or not isinstance(config.get("mcpServers", {}), dict):
        raise RuntimeError("Invalid Agent MCP configuration; existing settings were preserved")
    assigned = multica_json(multica, ["agent", "skills", "list", agent_id])
    if not isinstance(assigned, list):
        raise RuntimeError("Invalid Agent Skill assignment response")
    return config, assigned


def assignment_state(rows: list) -> list:
    return sorted((row["id"], row.get("source"), row.get("enabled", True)) for row in rows)


def skill_manifest(detail: dict) -> dict:
    text = next((item.get("content") for item in detail.get("files", []) if item.get("path") == "skill.toml"), None)
    try:
        return tomllib.loads(text) if isinstance(text, str) else {}
    except tomllib.TOMLDecodeError:
        return {}


def skill_matches(detail: dict, archive: Path) -> bool:
    def normalized(text):
        return text.replace("\r\n", "\n").strip()
    def body(text):
        text = normalized(text)
        if text.startswith("---\n"):
            _, separator, text = text[4:].partition("\n---")
            if not separator:
                return None
        return text.strip()
    with zipfile.ZipFile(archive) as bundle:
        expected = {name.split("/", 1)[1]: normalized(bundle.read(name).decode("utf-8"))
                    for name in bundle.namelist() if not name.endswith("/")}
    markdown = expected.pop("SKILL.md")
    actual = {item["path"]: normalized(item["content"]) for item in detail.get("files", [])}
    return actual == expected and body(detail.get("content", "")) == body(markdown)


def resolve_agent_id(multica: str, agent_id: str | None, agent_name: str | None) -> str | None:
    if agent_id:
        return agent_id
    for key in ("MULTICA_AGENT_ID", "TEAMX_AGENT_ID", "CAE_AGENT_ID"):
        if os.environ.get(key):
            return os.environ[key].strip()
    if not agent_name:
        return None
    agents = multica_json(multica, ["agent", "list"])
    matches = [item for item in agents if item.get("name") == agent_name and not item.get("archived_at")]
    if len(matches) != 1:
        raise RuntimeError(f"Agent name did not resolve uniquely: {agent_name}")
    return matches[0]["id"]


def register_teamx(multica: str, agent_id: str, skill_zips: dict[str, Path], mcp_config: Path,
                    work: Path, replace_legacy_direct_hpc: bool = False, progress: dict | None = None) -> dict:
    if replace_legacy_direct_hpc:
        raise RuntimeError("Destructive legacy migration is disabled; existing Skills and MCPs must be preserved")
    state = progress if progress is not None else {}
    state.update(agent_id=agent_id, status="preflight", skill_ids={}, shared_mcp_updated=False,
                 deleted_skills=[], removed_mcp_bindings=[])
    config, assigned = teamx_snapshot(multica, agent_id)
    original_assignments = assignment_state(assigned)
    by_id = {row["id"]: row for row in assigned}
    details = {row["id"]: multica_json(multica, ["skill", "get", row["id"], "--with-content"]) for row in assigned}
    selected_old = set()
    for row in assigned:
        detail = details[row["id"]]
        source_id = skill_manifest(detail).get("id") or row.get("name")
        if source_id not in skill_zips:
            continue
        selected_old.add(row["id"])
        matches = skill_matches(detail, skill_zips[source_id])
        if row.get("source") == "agent" and (not matches or not row.get("enabled", True)):
            raise RuntimeError(f"Private Skill conflict for {source_id}; preserve it and resolve non-destructively before retrying")
        chosen = state["skill_ids"].get(source_id)
        if chosen:
            raise RuntimeError(f"Multiple Skills match {source_id}; existing bindings were preserved")
        if matches and row.get("enabled", True) and (not chosen or row.get("source") == "agent"):
            state["skill_ids"][source_id] = row["id"]
    if any(not row.get("enabled", True) for row in assigned):
        raise RuntimeError("Existing disabled Skill assignments cannot be safely preserved by set; no bindings changed")
    entry = json.loads(mcp_config.read_text(encoding="utf-8"))["mcpServers"][MCP_NAME]
    persistent_path(entry["command"], "Registered MCP Python")
    if not Path(entry["command"]).is_file():
        raise RuntimeError("Registered MCP Python does not exist")
    suffix = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:12]
    server_name = MCP_NAME + "-" + suffix
    servers = dict(config.get("mcpServers", {}))
    if server_name in servers and servers[server_name] != entry:
        raise RuntimeError("Private MCP name collision; refusing to overwrite it")
    servers[server_name] = entry
    merged_config = {**config, "mcpServers": servers}
    state.update(mcp_name=server_name, mcp_scope="agent_private", status="importing_skills")
    for skill_id, skill_zip in skill_zips.items():
        if skill_id in state["skill_ids"]:
            continue
        imported = multica_json(multica, ["skill", "import", "--file", str(skill_zip), "--on-conflict", "rename"])
        imported_id = imported.get("skill", {}).get("id") or imported.get("id")
        if not imported_id:
            raise RuntimeError(f"TeamX did not return a Skill ID: {skill_id}")
        state["skill_ids"][skill_id] = imported_id
        detail = multica_json(multica, ["skill", "get", imported_id, "--with-content"])
        if not skill_matches(detail, skill_zip):
            raise RuntimeError(f"Imported Skill differs from the selected artifact: {skill_id}")
    latest_config, latest_assigned = teamx_snapshot(multica, agent_id)
    if latest_config != config or assignment_state(latest_assigned) != original_assignments:
        raise RuntimeError("Agent settings changed during import; refusing to overwrite concurrent changes")
    state["status"] = "assigning_skills"
    preserved = {row["id"] for row in assigned if row["id"] not in selected_old}
    desired = preserved | set(state["skill_ids"].values())
    private = {row["id"] for row in assigned if row.get("source") == "agent"}
    workspace_ids = sorted(desired - private)
    if desired != {row["id"] for row in assigned}:
        if not workspace_ids:
            raise RuntimeError("Refusing to clear all Skill assignments")
        multica_json(multica, ["agent", "skills", "set", agent_id, "--skill-ids", ",".join(workspace_ids)])
    current_config, current_assigned = teamx_snapshot(multica, agent_id)
    if {row["id"] for row in current_assigned} != desired or not all(row.get("enabled", True) for row in current_assigned):
        raise RuntimeError("Skill assignment verification failed; no reset or deletion fallback is allowed")
    if current_config != config:
        raise RuntimeError("Agent MCP configuration changed concurrently; update refused")
    state["status"] = "assigning_mcp"
    if merged_config != config:
        multica_json(multica, ["agent", "update", agent_id, "--mcp-config-stdin"],
                     input_text=json.dumps(merged_config, ensure_ascii=False))
    final_config, final_assigned = teamx_snapshot(multica, agent_id)
    if (final_config != merged_config or {row["id"] for row in final_assigned} != desired
            or not all(row.get("enabled", True) for row in final_assigned)):
        raise RuntimeError("TeamX binding verification failed")
    state.update(status="verified", bindings_verified=True, preserved_skill_ids=sorted(preserved))
    return state


SOURCE_EXCLUDED_DIRECTORIES = {
    ".git", ".venv", "venv", "build", "dist", ".tmp", "state", "__pycache__", ".pytest_cache",
}
SOURCE_EXCLUDED_SUFFIXES = {".pyc", ".pyo"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_manifest(repo: Path, source: Path, skill_zip: Path) -> dict:
    """Record the actual source tree, not merely the revision it resembles."""
    repo = repo.resolve()
    source = source.resolve()
    try:
        prefix = source.relative_to(repo).as_posix()
    except ValueError:
        prefix = source.name
    files = {}
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if (any(part in SOURCE_EXCLUDED_DIRECTORIES or part.endswith(".egg-info") for part in relative.parts)
                or path.suffix in SOURCE_EXCLUDED_SUFFIXES or not path.is_file()):
            continue
        files[(path.relative_to(repo).as_posix() if prefix == "." else f"{prefix}/{relative.as_posix()}")] = sha256_file(path)
    tree_sha256 = hashlib.sha256(
        json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    git_check = run(["git", "-C", repo, "rev-parse", "--is-inside-work-tree"], check=False)
    if git_check.returncode == 0 and git_check.stdout.strip() == "true":
        head = run(["git", "-C", repo, "rev-parse", "HEAD"], check=False).stdout.strip() or None
        status_result = run(["git", "-C", repo, "status", "--porcelain", "--untracked-files=all"], check=False)
        if status_result.returncode:
            raise RuntimeError(f"Unable to determine source Git state: {status_result.stderr.strip()}")
        status = status_result.stdout.splitlines()
        git = {"is_repository": True, "head": head, "dirty": bool(status),
               "status": status, "state": "dirty" if status else "clean"}
    else:
        git = {"is_repository": False, "head": None, "dirty": None,
               "status": [], "state": "non-git"}
    return {"source": str(source), "git": git, "files": files,
            "tree_sha256": tree_sha256,
            "skill_zip": {"path": str(skill_zip), "sha256": sha256_file(skill_zip)}}


def verify(python: Path, project_ids: list[str], projects: dict[str, dict], registry: dict[str, dict],
           repo: Path | None = None) -> dict:
    python_info = validate_python(python)
    python_prefix = Path(python_info["prefix"]).resolve()
    environment = os.environ.copy()
    result = run([python, "-I", "-m", "cae_toolkit.cli", "capabilities"], env=environment, check=False, timeout=30)
    if result.returncode not in (0, 2) or not result.stdout.strip():
        raise RuntimeError("cae capabilities failed or returned no data")
    report = json.loads(result.stdout)
    available = {item["id"]: item for item in report["projects"]}
    checks = {}
    for project_id in project_ids:
        registry_id = registry_id_for_project(projects[project_id], registry)
        item = available.get(registry_id, {})
        checks[project_id] = {"registry_id": registry_id, "available": bool(item.get("available"))}
        if not checks[project_id]["available"]:
            raise RuntimeError(f"cae capabilities does not report {registry_id} available")
        command = item.get("resolved_command")
        if not command or not persistent_path(command, "Project command " + project_id).is_file():
            raise RuntimeError(f"Project command is missing or transient: {project_id}")
        if not Path(command).resolve().is_relative_to(python_prefix):
            raise RuntimeError(f"Project command is outside the selected Python environment: {project_id}")
        checks[project_id]["resolved_command"] = command
    installed_versions = {}
    if repo is not None:
        packages = list(dict.fromkeys(projects[item]["package"] for item in project_ids))
        code = ("import importlib.metadata as m, json, sys; "
                "names=json.loads(sys.argv[1]); versions={}; "
                "\nfor name in names:\n"
                " try: versions[name]=m.version(name)\n"
                " except m.PackageNotFoundError: versions[name]=None\n"
                "print(json.dumps(versions))")
        version_result = run([python, "-I", "-c", code, json.dumps(packages)], env=environment)
        try:
            found = json.loads(version_result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Target Python returned invalid distribution versions") from exc
        for project_id in project_ids:
            package = projects[project_id]["package"]
            source_metadata = repo / projects[project_id]["path"] / "pyproject.toml"
            expected = tomllib.loads(source_metadata.read_text(encoding="utf-8"))["project"]["version"]
            actual = found.get(package)
            if actual != expected:
                raise RuntimeError(f"Installed version mismatch for {package}: expected {expected}, found {actual}")
            installed_versions[project_id] = actual
    modules = ["cae_toolkit", *(projects[item]["module"] for item in project_ids)]
    code = ("import importlib.util,json,sys; "
            "print(json.dumps({m:importlib.util.find_spec(m).origin for m in json.loads(sys.argv[1])}))")
    origins = json.loads(run([python, "-I", "-c", code, json.dumps(modules)], timeout=30).stdout)
    for name, location in origins.items():
        if not location or not persistent_path(location, "Installed module " + name).is_file():
            raise RuntimeError(f"Installed module is missing or transient: {name}")
        if not Path(location).resolve().is_relative_to(python_prefix):
            raise RuntimeError(f"Module is shadowed by a source checkout or another environment: {name}")
    mesh_ids = {"tet-mesh-opt", "glassmesh", "envelopemesh", "screwmesh", "pcbmesh", "fpcmesh", "pingbigaimesh"}
    runtime_checks = {}
    for project_id in project_ids:
        if project_id not in mesh_ids:
            continue
        info = run([python, "-I", "-m", "cae_toolkit.cli", "run", checks[project_id]["registry_id"],
                    "--", "runtime-info"], check=False, timeout=30)
        value = json.loads(info.stdout)
        if info.returncode not in (0, 2) or value.get("status") not in {"ready", "needs_configuration"}:
            raise RuntimeError(f"Read-only runtime-info failed for {project_id}")
        if value["status"] == "ready" and (info.returncode != 0 or value.get("success") is not True):
            raise RuntimeError(f"runtime-info readiness is inconsistent for {project_id}")
        runtime_checks[project_id] = {"status": value["status"], "returncode": info.returncode,
                                      "native_execution_verified": False}
    return {"projects": checks, "installed_versions": installed_versions, "python": python_info,
            "module_locations": origins, "runtime_info": runtime_checks,
            "native_execution_verified": False, "verification_scope": "installation_and_read_only_configuration"}


def verify_mcp(mcp_config: Path, project_ids: list[str], work: Path) -> dict:
    """Use anonymous stdio pipes; never execute a model or require temporary pipe files."""
    entry = json.loads(mcp_config.read_text(encoding="utf-8"))["mcpServers"][MCP_NAME]
    python = persistent_path(entry["command"], "MCP Python")
    if not python.is_file():
        raise RuntimeError("MCP Python disappeared before verification")
    environment = {**os.environ, **entry.get("env", {}), "PYTHONDONTWRITEBYTECODE": "1"}
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    process = subprocess.Popen([str(python), *entry["args"]], cwd=work, env=environment,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               text=True, encoding="utf-8", bufsize=1, **options)
    replies = queue.Queue()
    def read():
        try:
            for line in process.stdout:
                replies.put(json.loads(line))
        except (OSError, ValueError):
            pass
        finally:
            replies.put(None)
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    def send(message):
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()
    def request(identifier, method, params):
        send({"jsonrpc": "2.0", "id": identifier, "method": method, "params": params})
        deadline = time.monotonic() + 30
        while True:
            try:
                response = replies.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty as exc:
                raise RuntimeError("Read-only MCP probe timed out: " + method) from exc
            if response is None:
                raise RuntimeError("MCP process exited before completing verification")
            if response.get("id") == identifier:
                if "error" in response:
                    raise RuntimeError("MCP request failed: " + method)
                return response["result"]
    try:
        request(1, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                  "clientInfo": {"name": "cae-bootstrap", "version": "1"}})
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        tools = {tool["name"] for tool in request(2, "tools/list", {})["tools"]}
        if not {"cae_capabilities", "cae_project_info", "cae_invoke"} <= tools:
            raise RuntimeError("MCP tool discovery is incomplete")
        for number, project_id in enumerate(project_ids, 3):
            reply = request(number, "tools/call", {"name": "cae_invoke",
                            "arguments": {"project_id": project_id, "arguments": ["--help"]}})
            if reply.get("isError"):
                raise RuntimeError("MCP forwarding failed for " + project_id)
            value = json.loads(next(item["text"] for item in reply["content"] if item["type"] == "text"))
            if value.get("returncode") != 0:
                raise RuntimeError("MCP CLI help probe failed for " + project_id)
        return {"status": "passed", "tools": sorted(tools), "forwarded_help": project_ids,
                "scope": "local_stdio_and_read_only_cli", "native_execution_verified": False}
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
            else:
                import signal
                os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=10)
        reader.join(timeout=2)
        process.stdout.close()


def write_receipt(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _requested_skills(args) -> list[str]:
    values = list(args.skill or [])
    if args.skills:
        values += [item.strip() for item in args.skills.split(",") if item.strip()]
    return values


def check_install_owner(root: Path, deployment_id: str) -> None:
    receipt = root / "bootstrap-receipt.json"
    if receipt.exists():
        previous = json.loads(receipt.read_text(encoding="utf-8"))
        if not isinstance(previous, dict):
            raise RuntimeError("Invalid deployment receipt; existing files were preserved")
        if previous.get("deployment_id") != deployment_id:
            raise RuntimeError("InstallRoot belongs to another or legacy deployment; choose a new persistent directory")
        if not previous.get("install_root") or Path(previous["install_root"]).resolve() != root.resolve():
            raise RuntimeError("Deployment was relocated; rebuild in a new persistent InstallRoot instead of moving a venv")
    elif any((root / name).exists() for name in ("venv", "mcp", "skills", "source")):
        raise RuntimeError("InstallRoot has unowned deployment files; refusing to overwrite them")


def perform_bootstrap(args, install_root: Path, agent_id: str | None, base_python: Path, receipt: dict) -> None:
    repo = locate_repo(args.source_root, args.repo_url, args.ref, install_root)
    projects, registry, skill_map = load_projects(repo), load_registry(repo), build_skill_map(repo)
    selected_skills = select_skills(repo, _requested_skills(args), args.profile)
    selected_project_ids = list(projects) if args.profile == "full" else list(dict.fromkeys(
        skill_map[item] for item in selected_skills if skill_map[item]))
    if args.hpcbridge_config and "hpcbridge" not in selected_skills:
        raise RuntimeError("HPC configuration is only applicable when hpcbridge is selected")
    receipt.update(repo=str(repo), skills=selected_skills, projects=selected_project_ids, phase="environment")
    build_root = configure_temporary_directory(install_root, args.build_root)
    python = base_python if args.reuse_python else ensure_venv(install_root, str(base_python))
    python_info = validate_python(python)
    receipt.update(python=str(python), reused_python=bool(args.reuse_python),
                   persistence={"policy": "outside_temporary_roots", "python": python_info},
                   build_root=str(build_root), phase="installing")
    install_local(python, repo / "CAEToolkit", "[mcp]", args.no_deps, args.wheelhouse)
    for project_id in selected_project_ids:
        install_local(python, repo / projects[project_id]["path"], "", args.no_deps, args.wheelhouse)
    receipt["phase"] = "building_skills"
    skill_zips = {skill_id: build_selected_skill(repo, python, skill_id, install_root / "skills")
                  for skill_id in selected_skills}
    receipt["skill_zips"] = {key: str(path) for key, path in skill_zips.items()}
    hpc_config = None
    if "hpcbridge" in selected_skills:
        hpc_config = persistent_path(args.hpcbridge_config or install_root / "config/hpcbridge.toml", "HPC configuration")
        if args.hpcbridge_config and not hpc_config.is_file():
            raise RuntimeError(f"HPCBridge config not found: {hpc_config}")
        if not args.hpcbridge_config:
            render_hpc_config(repo, install_root, hpc_config)
    mcp_config = install_root / "mcp/cae-toolkit.json"
    write_mcp_config(python, mcp_config, hpc_config)
    receipt.update(mcp_config=str(mcp_config), hpcbridge_config=str(hpc_config) if hpc_config else None,
                   phase="verification")
    verification = verify(python, selected_project_ids, projects, registry, repo)
    receipt["verification"] = verification
    verification["mcp"] = verify_mcp(mcp_config, [item["registry_id"] for item in verification["projects"].values()], install_root)
    project_archives = {project: skill_zips[skill] for skill, project in skill_map.items()
                        if skill in skill_zips and project is not None}
    source_data = {"cae-agent-toolkit": source_manifest(repo, repo / "CAEToolkit", skill_zips[selected_skills[0]])}
    for project_id in selected_project_ids:
        source_data[project_id] = source_manifest(repo, repo / projects[project_id]["path"], project_archives[project_id])
    contents = {}
    for skill, archive_path in skill_zips.items():
        with zipfile.ZipFile(archive_path) as archive:
            contents[skill] = {name: hashlib.sha256(archive.read(name)).hexdigest()
                               for name in sorted(archive.namelist()) if not name.endswith("/")}
    receipt["sources"] = {"projects": source_data, "skill_zip_contents": contents,
                          "skill_zips": {skill: {"path": str(path), "sha256": sha256_file(path)}
                                         for skill, path in skill_zips.items()}}
    receipt.update(repo_git=source_data["cae-agent-toolkit"]["git"],
                   repo_commit=source_data["cae-agent-toolkit"]["git"]["head"])
    if args.register_teamx:
        receipt.update(phase="registration", teamx={})
        write_receipt(install_root / "bootstrap-receipt.json", receipt)
        register_teamx(args.multica, agent_id, skill_zips, mcp_config, install_root, progress=receipt["teamx"])
    # Recheck the durable executable after binding; never equate registration with native readiness.
    validate_python(python)
    pending = [name for name, check in verification["runtime_info"].items() if check["status"] != "ready"]
    receipt.update(status="registered" if args.register_teamx else "installed", phase="complete",
                   configuration_status="needs_configuration" if pending else "not_native_validated",
                   needs_configuration=pending, native_execution_verified=False)


def main(argv=None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if any(value.split("=", 1)[0] == "--replace-legacy-direct-hpc" for value in raw):
        argparse.ArgumentParser(description=__doc__).error(
            "--replace-legacy-direct-hpc is retired; bootstrap never deletes existing Skills or MCPs")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-url")
    parser.add_argument("--ref")
    parser.add_argument("--source-root")
    parser.add_argument("--install-root", type=Path)
    parser.add_argument("--build-root", type=Path, help="Short scratch directory for builds, never the runtime install root")
    parser.add_argument("--python")
    parser.add_argument("--reuse-python", action="store_true")
    parser.add_argument("--no-deps", action="store_true")
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--skill", action="append")
    parser.add_argument("--skills")
    parser.add_argument("--profile", choices=["hpc", "full"])
    parser.add_argument("--hpcbridge-config", type=Path)
    parser.add_argument("--register-teamx", action="store_true")
    parser.add_argument("--agent-id")
    parser.add_argument("--agent-name")
    parser.add_argument("--multica", default=str(Path.home() / ".teamx/runtime/bin/multica.exe"))
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--what-if", action="store_true")
    args = parser.parse_args(argv)

    if args.source_root and args.repo_url:
        parser.error("--source-root and --repo-url are mutually exclusive")
    if args.ref and not args.repo_url:
        parser.error("--ref requires --repo-url")
    if args.profile and _requested_skills(args):
        parser.error("Choose either --profile or explicit Skills, not both")
    if args.hpcbridge_config and "hpcbridge" not in {*_requested_skills(args), args.profile}:
        parser.error("--hpcbridge-config is only applicable when hpcbridge is selected")
    if args.register_teamx and not args.what_if and not args.yes:
        raise RuntimeError("TeamX registration requires --yes")
    agent_id = None
    if args.register_teamx:
        if not args.what_if and not Path(args.multica).is_file():
            raise RuntimeError("multica CLI was not found; pass --multica")
        if not args.multica:
            raise RuntimeError("multica CLI was not found; pass --multica")
        agent_id = resolve_agent_id(args.multica, args.agent_id, args.agent_name)
        if not agent_id:
            raise RuntimeError("Current Agent identity is unavailable; no installation or bindings were changed")
        if not args.what_if:
            teamx_snapshot(args.multica, agent_id)
    if args.wheelhouse and not args.wheelhouse.is_dir():
        raise RuntimeError(f"Wheelhouse not found: {args.wheelhouse}")
    requested = ([] if args.profile == "full" else [DEFAULT_SKILL] if args.profile == "hpc"
                 else _requested_skills(args) or [DEFAULT_SKILL])
    scope_profile = "full" if args.profile == "full" else None
    install_root = persistent_path(args.install_root or default_install_root(requested, agent_id, scope_profile), "InstallRoot")
    base_python = Path(find_python(args.python)).expanduser().absolute()
    validate_python(base_python)
    planned_python = base_python if args.reuse_python else install_root / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    deployment_id = hashlib.sha256(json.dumps([agent_id, scope_profile, sorted(set(requested))]).encode()).hexdigest()
    check_install_owner(install_root, deployment_id)
    plan = {
        "repo": args.source_root, "repo_url": args.repo_url, "ref": args.ref,
        "install_root": str(install_root), "python": str(planned_python),
        "requested_skills": _requested_skills(args) or ([DEFAULT_SKILL] if not args.profile else []),
        "profile": args.profile, "agent_id": agent_id,
        "register_teamx": bool(args.register_teamx), "reuse_python": bool(args.reuse_python),
        "no_deps": bool(args.no_deps), "wheelhouse": str(args.wheelhouse) if args.wheelhouse else None,
        "build_root": str(args.build_root) if args.build_root else str(install_root / ".tmp"),
        "source_checkout_performed": False,
    }
    if args.what_if:
        print(json.dumps({"what_if": True, "plan": plan}, ensure_ascii=False, indent=2))
        return 0
    receipt = {
        "schema_version": 3, "mode": "selected-skills", "created_at": time.time(),
        "deployment_id": deployment_id, "agent_id": agent_id, "plan": plan,
        "install_root": str(install_root), "status": "in_progress", "phase": "source",
        "teamx": None, "verification": {}, "native_execution_verified": False,
    }
    receipt_path = install_root / "bootstrap-receipt.json"
    write_receipt(receipt_path, receipt)
    try:
        perform_bootstrap(args, install_root, agent_id, base_python, receipt)
    except Exception as exc:
        receipt.update(status="failed", error_type=type(exc).__name__, error=str(exc))
        write_receipt(receipt_path, receipt)
        raise
    receipt["verified_at"] = time.time()
    write_receipt(receipt_path, receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
