"""Build a relocatable source release containing the toolkit and selected projects."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

TOOLKIT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = TOOLKIT.parent
PROJECTS = {
    "Geo_Clean": SOURCE_ROOT / "Geo_Clean",
    "Mesh/TetMesh": SOURCE_ROOT / "Mesh/TetMesh",
    "Mesh/GlassMesh": SOURCE_ROOT / "Mesh/GlassMesh",
    "Mesh/pingbigaiMesh": SOURCE_ROOT / "Mesh/pingbigaiMesh",
    "Mesh/EnvelopeMesh": SOURCE_ROOT / "Mesh/EnvelopeMesh",
    "Mesh/ScrewMesh": SOURCE_ROOT / "Mesh/ScrewMesh",
    "Mesh/PCBMesh": SOURCE_ROOT / "Mesh/PCBMesh",
    "Mesh/FPCMesh": SOURCE_ROOT / "Mesh/FPCMesh",
    "CreateModel/ThreeBar": SOURCE_ROOT / "CreateModel/ThreeBar",
    "HPC/HPCBridge": SOURCE_ROOT / "HPC/HPCBridge",
    "PostProcess/StiffnessPost": SOURCE_ROOT / "PostProcess/StiffnessPost",
    "HyperMeshExpert": SOURCE_ROOT / "HyperMeshExpert",
}
EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "env", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", "build", "dist", ".tmp", ".runtime", "runtime", "state", "private",
    "pytest-of-g-zhangyangyang", "node_modules",
}
EXCLUDED_FILES = {
    ".DS_Store", "Thumbs.db", "local.toml", "local.yaml", "id_rsa", "id_ed25519",
    "credentials.db", "mcp.connection.json",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".rar", ".log", ".key", ".db", ".sqlite3"}


def _private_relative_path(relative: Path) -> bool:
    name = relative.name.lower()
    return (name.startswith((".env", "config.local."))
            or name in EXCLUDED_FILES
            or relative.suffix.lower() in EXCLUDED_SUFFIXES)


def copy_source(source: Path, destination: Path) -> int:
    count = 0
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if any(part in EXCLUDED_DIRS or part.endswith(".egg-info") for part in relative.parts):
            continue
        if path.is_symlink():
            raise ValueError(f"Symlinks are not allowed in release sources: {path}")
        if path.is_dir():
            continue
        if _private_relative_path(relative):
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        count += 1
    return count


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build(output: Path) -> Path:
    sys.path.insert(0, str(TOOLKIT / "src"))
    from cae_toolkit.skills import build_skill, discover_skills
    output.mkdir(parents=True, exist_ok=True)
    workspace = output / ".release-work"
    if workspace.exists():
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True)
    staging = workspace / "CAE-Toolkit-Release"
    try:
        staging.mkdir()
        count = copy_source(TOOLKIT, staging / "CAEToolkit")
        for relative, source in PROJECTS.items():
            if not (source / "pyproject.toml").is_file():
                raise FileNotFoundError(source)
            count += copy_source(source, staging / relative)
        entry_points = (
            "README.md", "projects.toml", "HANDOFF.md", "RELEASE_CHECKLIST.md",
            "BOOTSTRAP.md", "BOOTSTRAP_HPC.md", "HPC_AGENT_BOOTSTRAP_ARCHITECTURE.md",
            "scripts/bootstrap.py", "scripts/bootstrap.ps1", "scripts/bootstrap_hpc.ps1",
            "AGENTS.md",
        )
        for name in entry_points:
            source = SOURCE_ROOT / name
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        skill_output = staging / "CAEToolkit/dist/skills"
        skill_output.mkdir(parents=True)
        skill_archives = []
        for skill in discover_skills(staging / "CAEToolkit/skills"):
            skill_archives.append(build_skill(skill["path"], skill_output))
        files = sorted(path for path in staging.rglob("*") if path.is_file())
        manifest = {
            "schema_version": 1,
            "release": "cae-toolkit-0.1.0",
            "file_count": len(files),
            "files": [{"path": path.relative_to(staging).as_posix(), "bytes": path.stat().st_size,
                       "sha256": sha256(path)} for path in files],
        }
        (staging / "RELEASE_MANIFEST.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        archive_path = output / "CAE-Toolkit-Release-0.1.0.zip"
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(staging.rglob("*")):
                if path.is_file():
                    archive.write(path, Path(staging.name) / path.relative_to(staging))
        report = {"archive": str(archive_path), "bytes": archive_path.stat().st_size,
                  "sha256": sha256(archive_path), "source_files": count,
                  "release_files": len(files) + 1, "skills": len(skill_archives)}
        (output / "release-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return archive_path
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=TOOLKIT / "dist")
    args = parser.parse_args()
    try:
        print(build(args.output.resolve()))
        return 0
    except (OSError, ValueError) as exc:
        parser.exit(2, f"build-release: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
