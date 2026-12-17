"""Agent-driven, HPC-only bootstrap for the CAE Agent Toolkit monorepo."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import venv

SKILL_ID = "hpcbridge"
MCP_NAME = "cae-toolkit"


def run(command, *, cwd=None, env=None, check=True, capture=True):
    result = subprocess.run(
        [str(item) for item in command],
        cwd=str(cwd) if cwd else None,
        env=env,
        text=True,
        capture_output=capture,
        encoding="utf-8",
        errors="replace",
        check=False,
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
        result = run([launcher, "-3", "-c", "import sys; print(sys.executable)"])
        value = result.stdout.strip()
        if value and Path(value).is_file():
            return value
    python = shutil.which("python")
    if python:
        return python
    raise RuntimeError("Python 3.11+ was not found; install Python or pass --python")


def locate_repo(source_root: str | None, repo_url: str | None, ref: str | None, workspace: Path) -> Path:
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
        root = Path(__file__).resolve().parents[3]
    if not (root / "CAEToolkit" / "pyproject.toml").is_file():
        raise RuntimeError(f"Not a CAE Agent Toolkit repository root: {root}")
    if not (root / "HPC" / "HPCBridge" / "pyproject.toml").is_file():
        raise RuntimeError(f"HPCBridge is missing below {root}")
    return root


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


def python_has_dependencies(python: Path) -> bool:
    result = run([python, "-I", "-c", "import mcp, psutil"], check=False)
    return result.returncode == 0


def build_requirements(source: Path) -> list[str]:
    metadata = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))
    return metadata.get("build-system", {}).get("requires", [])


def requirement_name(requirement: str) -> str:
    match = re.match(r"[A-Za-z0-9_.-]+", requirement.strip())
    if not match:
        raise RuntimeError(f"Invalid build requirement: {requirement}")
    return match.group(0).lower().replace("_", "-")


def wheel_version(wheelhouse: Path, name: str) -> str | None:
    candidates = [path.name.split("-")[1] for path in wheelhouse.glob("*.whl")
                  if path.name.lower().startswith(name.lower().replace("-", "_") + "-")]
    if not candidates:
        return None
    def key(value):
        return tuple(int(part) if part.isdigit() else part for part in re.split(r"[.-]", value))
    return sorted(candidates, key=key)[-1]


def build_dependency_status(python: Path, requirements: list[str]) -> dict[str, bool]:
    code = ("import importlib.metadata as m, json, sys; "
            "from pip._vendor.packaging.requirements import Requirement; "
            "reqs=[Requirement(r) for r in json.loads(sys.argv[1])]; result={}; "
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
    if wheel_version(wheelhouse, "setuptools") is None and any(requirement_name(item) == "setuptools" for item in pending):
        raise RuntimeError("Offline wheelhouse is missing build requirements: setuptools>=68")
    run([python, "-m", "pip", "install", "--disable-pip-version-check", "--no-index",
         "--find-links", str(wheelhouse), *pending])


def install_local(python: Path, source: Path, extras: str = "", no_deps: bool = False, wheelhouse: Path | None = None) -> None:
    if source.is_dir():
        prepare_build_requirements(python, source, wheelhouse)
    target = str(source) + extras
    command = [python, "-m", "pip", "install", "--disable-pip-version-check", "--no-build-isolation"]
    if no_deps:
        command.append("--no-deps")
    if wheelhouse:
        command += ["--no-index", "--find-links", str(wheelhouse)]
    command.append(target)
    run(command)


def build_hpc_skill(repo: Path, python: Path, output: Path) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    code = (
        "from pathlib import Path; "
        "from cae_toolkit.skills import build_skill; "
        f"print(build_skill(Path({str(repo / 'CAEToolkit' / 'skills' / SKILL_ID)!r}), "
        f"Path({str(output)!r})))"
    )
    result = run([python, "-I", "-c", code], cwd=repo / "CAEToolkit")
    skill = Path(result.stdout.strip())
    if not skill.is_file():
        raise RuntimeError("hpcbridge Skill build did not produce a ZIP")
    return skill


def render_hpc_config(repo: Path, install_root: Path, destination: Path) -> None:
    template = repo / "HPC" / "HPCBridge" / "deploy" / "ehpc" / "hpcbridge.toml.example"
    if not template.is_file():
        template = repo / "HPC" / "HPCBridge" / "config.example.toml"
    text = template.read_text(encoding="utf-8")
    state = (install_root / "state" / "hpcbridge").as_posix().replace("\\", "/")
    line = f'state_directory = "{state}"'
    if "state_directory" in text:
        lines = [line if item.strip().startswith("state_directory") else item for item in text.splitlines()]
        text = "\n".join(lines) + "\n"
    else:
        text = text.replace("[storage]\n", f"[storage]\n{line}\n", 1)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return
    destination.write_text(text, encoding="utf-8")


def write_mcp_config(python: Path, hpc_config: Path, destination: Path) -> None:
    payload = {
        "mcpServers": {
            MCP_NAME: {
                "command": str(python),
                "args": ["-m", "cae_toolkit.mcp_server"],
                "env": {"HPCBRIDGE_CONFIG": str(hpc_config)},
            }
        }
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def multica_json(multica: str, arguments: list[str]) -> object:
    result = run([multica, *arguments, "--output", "json"])
    return json.loads(result.stdout)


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


def register_teamx(multica: str, agent_id: str, skill_zip: Path, mcp_config: Path, work: Path,
                   replace_legacy_direct_hpc: bool = False) -> dict:
    imported = multica_json(multica, ["skill", "import", "--file", str(skill_zip), "--on-conflict", "overwrite"])
    skill_id = imported.get("skill", {}).get("id") or imported.get("id")
    if not skill_id:
        raise RuntimeError("TeamX did not return a Skill ID")
    config = json.loads(mcp_config.read_text(encoding="utf-8"))
    entry = config["mcpServers"][MCP_NAME]
    entry_path = work / "cae-toolkit-mcp-entry.json"
    entry_path.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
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
    if replace_legacy_direct_hpc:
        agent_skills = multica_json(multica, ["agent", "skills", "list", agent_id])
        legacy_skill = next((item for item in agent_skills
                             if item.get("name") == SKILL_ID and item.get("source") == "agent"
                             and item.get("id") != skill_id), None)
        if legacy_skill:
            run([multica, "skill", "delete", legacy_skill["id"], "--yes"])
            removed_legacy_skill = legacy_skill["id"]
        agent_mcps = multica_json(multica, ["agent", "mcp", "list", agent_id])
        legacy_mcp = next((item for item in agent_mcps if item.get("name") == SKILL_ID), None)
        if legacy_mcp:
            run([multica, "agent", "mcp", "remove", agent_id, legacy_mcp["id"], "--output", "json"])
            removed_legacy_mcp = legacy_mcp["id"]
    run([multica, "agent", "skills", "add", agent_id, "--skill-ids", skill_id, "--output", "json"])
    run([multica, "agent", "mcp", "add", agent_id, server_id, "--output", "json"])
    return {"skill_id": skill_id, "mcp_server_id": server_id, "agent_id": agent_id,
            "removed_legacy_skill": removed_legacy_skill, "removed_legacy_mcp": removed_legacy_mcp}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_manifest(repo: Path, source: Path, skill_zip: Path) -> dict:
    repo = repo.resolve()
    source = source.resolve()
    prefix = source.relative_to(repo).as_posix()
    files = {}
    excluded = {".git", ".venv", "venv", "build", "dist", ".tmp", "state", "__pycache__"}
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if any(part in excluded for part in relative.parts) or path.suffix in {".pyc", ".pyo"} or not path.is_file():
            continue
        files[f"{prefix}/{relative.as_posix()}"] = sha256_file(path)
    tree_sha256 = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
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
        git = {"is_repository": False, "head": None, "dirty": None, "status": [], "state": "non-git"}
    return {"source": str(source), "git": git, "files": files, "tree_sha256": tree_sha256,
            "skill_zip": {"path": str(skill_zip), "sha256": sha256_file(skill_zip)}}


def verify(python: Path, hpc_config: Path, repo: Path | None = None) -> dict:
    environment = os.environ.copy()
    environment["HPCBRIDGE_CONFIG"] = str(hpc_config)
    python_environment = environment.copy()
    python_environment["HPCBRIDGE_CONFIG"] = str(hpc_config)
    cae = python.parent / ("cae.exe" if os.name == "nt" else "cae")
    capabilities = run([cae, "capabilities"], env=environment, check=False)
    if not capabilities.stdout.strip():
        raise RuntimeError("cae capabilities returned no data")
    report = json.loads(capabilities.stdout)
    project = next((item for item in report["projects"] if item["id"] == SKILL_ID), None)
    if not project or not project.get("available"):
        raise RuntimeError("cae capabilities does not report hpcbridge available")
    runtime = run([cae, "run", SKILL_ID, "--", "runtime-info"], env=environment)
    if runtime.returncode:
        raise RuntimeError("cae run hpcbridge -- runtime-info failed")
    installed_versions = {}
    if repo is not None:
        code = ("import importlib.metadata as m, json; "
                "print(json.dumps({'hpcbridge': m.version('hpcbridge')}))")
        version_result = run([python, "-I", "-c", code], env=python_environment)
        try:
            installed_versions = json.loads(version_result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Target Python returned invalid distribution versions") from exc
        source = repo / "HPC" / "HPCBridge" / "pyproject.toml"
        expected = tomllib.loads(source.read_text(encoding="utf-8"))["project"]["version"]
        actual = installed_versions.get(SKILL_ID)
        if actual != expected:
            raise RuntimeError(f"Installed version mismatch for {SKILL_ID}: expected {expected}, found {actual}")
    return {"hpcbridge_available": True, "runtime_info": json.loads(runtime.stdout),
            "installed_versions": installed_versions}


def write_receipt(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-url")
    parser.add_argument("--ref")
    parser.add_argument("--source-root")
    parser.add_argument("--install-root", type=Path)
    parser.add_argument("--hpcbridge-config", type=Path)
    parser.add_argument("--python")
    parser.add_argument("--reuse-python", action="store_true")
    parser.add_argument("--no-deps", action="store_true")
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--agent-id")
    parser.add_argument("--agent-name")
    parser.add_argument("--register-teamx", action="store_true")
    parser.add_argument("--replace-legacy-direct-hpc", action="store_true")
    parser.add_argument("--multica", default=shutil.which("multica") or "")
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--what-if", action="store_true")
    args = parser.parse_args(argv)

    install_root = (args.install_root or Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "CAEToolkit" / "HPC").expanduser().resolve()
    install_root.mkdir(parents=True, exist_ok=True)
    planned_python = Path(args.python).expanduser() if args.python else install_root / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    planned_repo = Path(args.source_root).expanduser().resolve() if args.source_root else install_root / "source" / "CAE-Agent-Toolkit"
    if args.what_if:
        print(json.dumps({"what_if": True, "plan": {
            "repo": str(planned_repo), "repo_url": args.repo_url, "ref": args.ref,
            "install_root": str(install_root), "python": str(planned_python),
            "projects": ["cae-agent-toolkit", SKILL_ID], "skills": [SKILL_ID],
            "register_teamx": bool(args.register_teamx), "reuse_python": bool(args.reuse_python),
            "no_deps": bool(args.no_deps), "wheelhouse": str(args.wheelhouse) if args.wheelhouse else None,
            "hpcbridge_config": str(args.hpcbridge_config) if args.hpcbridge_config else None,
        }}, ensure_ascii=False, indent=2))
        return 0

    repo = locate_repo(args.source_root, args.repo_url, args.ref, install_root)
    configure_temporary_directory(install_root)
    base_python = Path(find_python(args.python))
    reuse_python = args.reuse_python or python_has_dependencies(base_python)
    python = base_python if reuse_python else ensure_venv(install_root, str(base_python))
    if args.wheelhouse and not args.wheelhouse.is_dir():
        raise RuntimeError(f"Wheelhouse not found: {args.wheelhouse}")
    hpc_config = (args.hpcbridge_config.expanduser().resolve() if args.hpcbridge_config
                  else install_root / "config" / "hpcbridge.toml")
    if args.hpcbridge_config and not hpc_config.is_file():
        raise RuntimeError(f"HPCBridge config not found: {hpc_config}")
    mcp_config = install_root / "mcp" / "cae-toolkit.json"
    skill_output = install_root / "skills"
    receipt_path = install_root / "bootstrap-receipt.json"

    if args.register_teamx and not args.yes:
        raise RuntimeError("TeamX registration requires --yes")
    if args.register_teamx and not args.multica:
        raise RuntimeError("multica CLI was not found; pass --multica")

    install_local(python, repo / "CAEToolkit", "[mcp]", args.no_deps, args.wheelhouse)
    install_local(python, repo / "HPC" / "HPCBridge", "", args.no_deps, args.wheelhouse)
    skill_zip = build_hpc_skill(repo, python, skill_output)
    if not args.hpcbridge_config:
        render_hpc_config(repo, install_root, hpc_config)
    write_mcp_config(python, hpc_config, mcp_config)
    verification = verify(python, hpc_config, repo)

    import zipfile
    sources = {"projects": {
        "cae-agent-toolkit": source_manifest(repo, repo / "CAEToolkit", skill_zip),
        SKILL_ID: source_manifest(repo, repo / "HPC" / "HPCBridge", skill_zip),
    }}
    with zipfile.ZipFile(skill_zip) as archive:
        sources["skill_zip_contents"] = {
            name: hashlib.sha256(archive.read(name)).hexdigest()
            for name in sorted(archive.namelist()) if not name.endswith("/")
        }
    sources["skill_zip"] = {"path": str(skill_zip), "sha256": sha256_file(skill_zip)}
    repo_git = sources["projects"]["cae-agent-toolkit"]["git"]

    teamx = None
    if args.register_teamx:
        agent_id = resolve_agent_id(args.multica, args.agent_id, args.agent_name)
        if not agent_id:
            raise RuntimeError("Current Agent ID is unknown; pass --agent-id or --agent-name")
        teamx = register_teamx(args.multica, agent_id, skill_zip, mcp_config, install_root,
                              args.replace_legacy_direct_hpc)

    receipt = {
        "schema_version": 2,
        "mode": "hpc-only",
        "created_at": time.time(),
        "repo": str(repo),
        "repo_commit": repo_git["head"],
        "repo_git": repo_git,
        "install_root": str(install_root),
        "python": str(python),
        "reused_python": bool(reuse_python),
        "projects": ["cae-agent-toolkit", SKILL_ID],
        "skills": [SKILL_ID],
        "skill_zip": str(skill_zip),
        "sources": sources,
        "hpcbridge_config": str(hpc_config),
        "mcp_config": str(mcp_config),
        "teamx": teamx,
        "verification": verification,
    }
    write_receipt(receipt_path, receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
