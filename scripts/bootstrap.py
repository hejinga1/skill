"""Agent-driven selective bootstrap for CAEToolkit projects and Skills."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import venv

MCP_NAME = "cae-toolkit"
DEFAULT_SKILL = "hpcbridge"
SKILL_PROJECT_ALIASES = {"threebar": "threebar-assistant"}


def run(command, *, cwd=None, env=None, check=True, capture=True):
    result = subprocess.run(
        [str(item) for item in command], cwd=str(cwd) if cwd else None, env=env,
        text=True, capture_output=capture, encoding="utf-8", errors="replace", check=False,
    )
    if check and result.returncode:
        detail = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(map(str, command))}\n{detail}")
    return result


def find_python(explicit: str | None = None) -> str:
    if explicit:
        candidate = Path(explicit).expanduser()
        if not candidate.is_file():
            raise RuntimeError(f"Python not found: {candidate}")
        return str(candidate.resolve())
    launcher = shutil.which("py")
    if launcher:
        value = run([launcher, "-3", "-c", "import sys; print(sys.executable)"]).stdout.strip()
        if value and Path(value).is_file():
            return value
    python = shutil.which("python")
    if python:
        return python
    raise RuntimeError("Python 3.11+ was not found; install Python or pass --python")


def python_has_dependencies(python: Path) -> bool:
    return run([python, "-I", "-c", "import mcp, psutil"], check=False).returncode == 0


def ensure_venv(install_root: Path, python: str) -> Path:
    environment = install_root / "venv"
    if not environment.exists():
        venv.EnvBuilder(with_pip=True, clear=False).create(environment)
    executable = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not executable.is_file():
        raise RuntimeError(f"Virtual environment Python is missing: {executable}")
    return executable


def configure_temporary_directory(install_root: Path) -> Path:
    directory = install_root / ".tmp"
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


def requirement_name(requirement: str) -> str:
    match = re.match(r"[A-Za-z0-9_.-]+", requirement.strip())
    if not match:
        raise RuntimeError(f"Invalid build requirement: {requirement}")
    return match.group(0).lower().replace("_", "-")


def wheel_version(wheelhouse: Path, name: str) -> str | None:
    candidates = []
    for path in wheelhouse.glob("*.whl"):
        if path.name.lower().startswith(name.lower().replace("-", "_") + "-"):
            candidates.append(path.name.split("-")[1])
    if not candidates:
        return None
    def key(value):
        return tuple(int(part) if part.isdigit() else part for part in re.split(r"[.-]", value))
    return sorted(candidates, key=key)[-1]


def build_dependency_status(python: Path, requirements: list[str]) -> dict[str, bool]:
    code = ("import importlib.metadata as m, json, sys; "
            "from pip._vendor.packaging.requirements import Requirement; "
            "reqs=[Requirement(r) for r in json.loads(sys.argv[1])]; "
            "result={}; "
            "\nfor r in reqs:\n"
            " if r.marker is not None and not r.marker.evaluate():\n"
            "  result[str(r)]=True; continue\n"
            " try: version=m.version(r.name)\n"
            " except m.PackageNotFoundError:\n"
            "  result[str(r)]=False; continue\n"
            " result[str(r)]=r.specifier.contains(version, prereleases=True)\n"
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
    if wheelhouse is None:
        raise RuntimeError("Target Python is missing build requirements; provide an offline --wheelhouse")
    pending = [item for item in requirements if not status[item]]
    # Let pip resolve the declared specifiers using only the supplied wheelhouse.
    if wheel_version(wheelhouse, "setuptools") is None and any(requirement_name(item) == "setuptools" for item in pending):
        raise RuntimeError("Offline wheelhouse is missing build requirements: setuptools>=68")
    run([python, "-m", "pip", "install", "--disable-pip-version-check", "--no-index",
         "--find-links", str(wheelhouse), *pending])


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
    environment = {"HPCBRIDGE_CONFIG": str(hpc_config)} if hpc_config else {}
    payload = {"mcpServers": {MCP_NAME: {
        "command": str(python), "args": ["-m", "cae_toolkit.mcp_server"], "env": environment,
    }}}
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def multica_json(multica: str, arguments: list[str]) -> object:
    return json.loads(run([multica, *arguments, "--output", "json"]).stdout)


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
                   work: Path, replace_legacy_direct_hpc: bool = False) -> dict:
    skill_ids = {}
    for skill_id, skill_zip in skill_zips.items():
        imported = multica_json(multica, ["skill", "import", "--file", str(skill_zip), "--on-conflict", "overwrite"])
        imported_id = imported.get("skill", {}).get("id") or imported.get("id")
        if not imported_id:
            raise RuntimeError(f"TeamX did not return a Skill ID: {skill_id}")
        skill_ids[skill_id] = imported_id
    config = json.loads(mcp_config.read_text(encoding="utf-8"))
    entry_path = work / "cae-toolkit-mcp-entry.json"
    entry_path.write_text(json.dumps(config["mcpServers"][MCP_NAME], ensure_ascii=False, indent=2), encoding="utf-8")
    servers = multica_json(multica, ["workspace", "mcp", "list"])
    existing = next((item for item in servers if item.get("name") == MCP_NAME), None)
    if existing:
        server_id = existing["id"]
        run([multica, "workspace", "mcp", "update", server_id, "--server-config-file", str(entry_path), "--output", "json"])
    else:
        created = multica_json(multica, ["workspace", "mcp", "add", MCP_NAME, "--server-config-file", str(entry_path)])
        if isinstance(created, list):
            created = created[0]
        server_id = created["id"]
    removed_legacy_skill = None
    removed_legacy_mcp = None
    if replace_legacy_direct_hpc and "hpcbridge" in skill_ids:
        agent_skills = multica_json(multica, ["agent", "skills", "list", agent_id])
        legacy_skill = next((item for item in agent_skills
                             if item.get("name") == "hpcbridge" and item.get("source") == "agent"
                             and item.get("id") != skill_ids["hpcbridge"]), None)
        if legacy_skill:
            run([multica, "skill", "delete", legacy_skill["id"], "--yes"])
            removed_legacy_skill = legacy_skill["id"]
        agent_mcps = multica_json(multica, ["agent", "mcp", "list", agent_id])
        legacy_mcp = next((item for item in agent_mcps if item.get("name") == "hpcbridge"), None)
        if legacy_mcp:
            run([multica, "agent", "mcp", "remove", agent_id, legacy_mcp["id"], "--output", "json"])
            removed_legacy_mcp = legacy_mcp["id"]
    run([multica, "agent", "skills", "add", agent_id, "--skill-ids", ",".join(skill_ids.values()), "--output", "json"])
    run([multica, "agent", "mcp", "add", agent_id, server_id, "--output", "json"])
    return {"skill_ids": skill_ids, "mcp_server_id": server_id, "agent_id": agent_id,
            "removed_legacy_skill": removed_legacy_skill, "removed_legacy_mcp": removed_legacy_mcp}


SOURCE_EXCLUDED_DIRECTORIES = {
    ".git", ".venv", "venv", "build", "dist", ".tmp", "state", "__pycache__",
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
        if (any(part in SOURCE_EXCLUDED_DIRECTORIES for part in relative.parts)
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
    environment = os.environ.copy()
    result = run([python, "-I", "-m", "cae_toolkit.cli", "capabilities"], env=environment, check=False)
    if not result.stdout.strip():
        raise RuntimeError("cae capabilities returned no data")
    report = json.loads(result.stdout)
    available = {item["id"]: bool(item.get("available")) for item in report["projects"]}
    checks = {}
    for project_id in project_ids:
        registry_id = registry_id_for_project(projects[project_id], registry)
        checks[project_id] = {"registry_id": registry_id, "available": available.get(registry_id, False)}
        if not checks[project_id]["available"]:
            raise RuntimeError(f"cae capabilities does not report {registry_id} available")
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
    return {"projects": checks, "installed_versions": installed_versions}


def write_receipt(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _requested_skills(args) -> list[str]:
    values = list(args.skill or [])
    if args.skills:
        values += [item.strip() for item in args.skills.split(",") if item.strip()]
    return values


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-url")
    parser.add_argument("--ref")
    parser.add_argument("--source-root")
    parser.add_argument("--install-root", type=Path)
    parser.add_argument("--python")
    parser.add_argument("--reuse-python", action="store_true")
    parser.add_argument("--no-deps", action="store_true")
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--skill", action="append")
    parser.add_argument("--skills")
    parser.add_argument("--profile", choices=["hpc", "full"])
    parser.add_argument("--hpcbridge-config", type=Path)
    parser.add_argument("--register-teamx", action="store_true")
    parser.add_argument("--replace-legacy-direct-hpc", action="store_true")
    parser.add_argument("--agent-id")
    parser.add_argument("--agent-name")
    parser.add_argument("--multica", default=shutil.which("multica") or "")
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--what-if", action="store_true")
    args = parser.parse_args(argv)

    install_root = (args.install_root or Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "CAEToolkit").expanduser().resolve()
    install_root.mkdir(parents=True, exist_ok=True)
    repo = locate_repo(args.source_root, args.repo_url, args.ref, install_root)
    projects = load_projects(repo)
    registry = load_registry(repo)
    skill_map = build_skill_map(repo)
    selected_skills = select_skills(repo, _requested_skills(args), args.profile)
    if args.profile == "full":
        selected_project_ids = list(projects)
    else:
        selected_project_ids = list(dict.fromkeys(skill_map[item] for item in selected_skills if skill_map[item]))
    planned_python = Path(args.python).expanduser() if args.python else install_root / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    plan = {
        "repo": str(repo), "repo_url": args.repo_url, "ref": args.ref,
        "install_root": str(install_root), "python": str(planned_python),
        "skills": selected_skills, "projects": selected_project_ids,
        "register_teamx": bool(args.register_teamx), "reuse_python": bool(args.reuse_python),
        "no_deps": bool(args.no_deps), "wheelhouse": str(args.wheelhouse) if args.wheelhouse else None,
        "hpcbridge_config": str(args.hpcbridge_config) if args.hpcbridge_config else None,
    }
    if args.what_if:
        print(json.dumps({"what_if": True, "plan": plan}, ensure_ascii=False, indent=2))
        return 0
    if args.register_teamx and not args.yes:
        raise RuntimeError("TeamX registration requires --yes")
    if args.register_teamx and not args.multica:
        raise RuntimeError("multica CLI was not found; pass --multica")
    if args.wheelhouse and not args.wheelhouse.is_dir():
        raise RuntimeError(f"Wheelhouse not found: {args.wheelhouse}")

    configure_temporary_directory(install_root)
    base_python = Path(find_python(args.python))
    reuse_python = args.reuse_python or python_has_dependencies(base_python)
    python = base_python if reuse_python else ensure_venv(install_root, str(base_python))

    install_local(python, repo / "CAEToolkit", "[mcp]", args.no_deps, args.wheelhouse)
    for project_id in selected_project_ids:
        install_local(python, repo / projects[project_id]["path"], "", args.no_deps, args.wheelhouse)

    skill_output = install_root / "skills"
    skill_zips = {skill_id: build_selected_skill(repo, python, skill_id, skill_output)
                  for skill_id in selected_skills}
    hpc_config = None
    if "hpcbridge" in selected_skills:
        hpc_config = (args.hpcbridge_config.expanduser().resolve() if args.hpcbridge_config
                      else install_root / "config" / "hpcbridge.toml")
        if args.hpcbridge_config and not hpc_config.is_file():
            raise RuntimeError(f"HPCBridge config not found: {hpc_config}")
        if not args.hpcbridge_config:
            render_hpc_config(repo, install_root, hpc_config)
    mcp_config = install_root / "mcp" / "cae-toolkit.json"
    write_mcp_config(python, mcp_config, hpc_config)
    verification = verify(python, selected_project_ids, projects, registry, repo)

    source_manifest_data = {
        "cae-agent-toolkit": source_manifest(repo, repo / "CAEToolkit", skill_zips[selected_skills[0]]),
        **{project_id: source_manifest(repo, repo / projects[project_id]["path"], skill_zips[selected_skills[0]])
           for project_id in selected_project_ids},
    }
    sources = {"projects": source_manifest_data}
    sources["skill_zips"] = {skill_id: {"path": str(path), "sha256": sha256_file(path)}
                             for skill_id, path in skill_zips.items()}
    skill_manifests = {}
    for skill_id, skill_zip in skill_zips.items():
        import zipfile
        with zipfile.ZipFile(skill_zip) as archive:
            skill_manifests[skill_id] = {
                name: hashlib.sha256(archive.read(name)).hexdigest()
                for name in sorted(archive.namelist()) if not name.endswith("/")
            }
    sources["skill_zip_contents"] = skill_manifests
    repo_git = sources["projects"]["cae-agent-toolkit"]["git"]

    teamx = None
    if args.register_teamx:
        agent_id = resolve_agent_id(args.multica, args.agent_id, args.agent_name)
        if not agent_id:
            raise RuntimeError("Current Agent ID is unknown; pass --agent-id or --agent-name")
        teamx = register_teamx(args.multica, agent_id, skill_zips, mcp_config, install_root,
                              args.replace_legacy_direct_hpc)

    receipt = {
        "schema_version": 2, "mode": "selected-skills", "created_at": time.time(),
        "repo": str(repo), "repo_commit": repo_git["head"], "repo_git": repo_git,
        "install_root": str(install_root), "python": str(python), "reused_python": bool(reuse_python),
        "skills": selected_skills, "projects": selected_project_ids,
        "skill_zips": {key: str(value) for key, value in skill_zips.items()},
        "sources": sources,
        "hpcbridge_config": str(hpc_config) if hpc_config else None,
        "mcp_config": str(mcp_config), "teamx": teamx, "verification": verification,
    }
    receipt_path = install_root / "bootstrap-receipt.json"
    write_receipt(receipt_path, receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
