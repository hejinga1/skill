from __future__ import annotations

import json
import re
import tomllib
import zipfile
from pathlib import Path

SKILL_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SKILL_TYPES = {"project", "workflow", "extension", "orchestrator"}
MAX_ENTRY_BYTES = 1024 * 1024
MAX_SUPPORT_FILES = 512
MAX_SUPPORT_BYTES = 8 * 1024 * 1024
EXCLUDED = {"__pycache__", ".git", ".venv", "venv", ".pytest_cache"}


class SkillError(ValueError):
    """Invalid skill source."""


def skills_dir() -> Path:
    from ..core import runtime_root
    import os
    return Path(os.environ.get("CAE_TOOLKIT_SKILLS_DIR", runtime_root() / "skills")).expanduser()


def _files(root: Path):
    return sorted(p for p in root.rglob("*") if p.is_file() and not any(part in EXCLUDED for part in p.parts))


def discover_skills(root: Path | None = None) -> list[dict]:
    root = root or skills_dir()
    if not root.is_dir():
        return []
    skills = []
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        manifest = directory / "skill.toml"
        if not manifest.is_file():
            raise SkillError(f"Missing skill.toml in {directory}")
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise SkillError(f"Cannot read {manifest}: {exc}") from exc
        skill_id = data.get("id", "")
        if not isinstance(skill_id, str) or not SKILL_ID.fullmatch(skill_id):
            raise SkillError(f"Invalid skill id in {manifest}: {skill_id!r}")
        if data.get("type", "extension") not in SKILL_TYPES:
            raise SkillError(f"Invalid skill type for {skill_id}")
        skills.append({"id": skill_id, "version": str(data.get("version", "0.1.0")),
                       "type": data.get("type", "extension"), "path": directory, "manifest": data})
    ids = [s["id"] for s in skills]
    if len(ids) != len(set(ids)):
        raise SkillError("Duplicate skill ids")
    return skills


def _render(directory: Path, skill_id: str) -> str:
    entry = directory / "SKILL.md"
    if not entry.is_file():
        raise SkillError(f"Missing SKILL.md for {skill_id}")
    text = entry.read_text(encoding="utf-8")
    modules = sorted((directory / "modules").glob("*.md")) if (directory / "modules").is_dir() else []
    for module in modules:
        text += f"\n\n<!-- module: {module.name} -->\n\n" + module.read_text(encoding="utf-8")
    return text


def validate_skill(directory: Path) -> dict:
    directory = directory.resolve()
    matches = [s for s in discover_skills(directory.parent) if s["path"] == directory]
    if not matches:
        raise SkillError(f"Skill is not registered below {directory.parent}")
    skill = matches[0]
    rendered = _render(directory, skill["id"])
    files = _files(directory)
    support = [p for p in files if p.name not in {"SKILL.md", "skill.toml"}]
    entry_size = (directory / "SKILL.md").stat().st_size
    support_size = sum(p.stat().st_size for p in support)
    rendered_size = len(rendered.encode("utf-8"))
    errors = []
    if any(p.is_symlink() for p in directory.rglob("*")):
        errors.append("Symbolic links are not allowed in distributable skills")
    if rendered_size > MAX_ENTRY_BYTES:
        errors.append("Rendered SKILL.md exceeds 1 MiB")
    if len(support) > MAX_SUPPORT_FILES:
        errors.append("More than 512 support files")
    if support_size > MAX_SUPPORT_BYTES:
        errors.append("Support files exceed 8 MiB")
    declared = skill["manifest"].get("capabilities", {})
    if not isinstance(declared, dict):
        errors.append("capabilities must be a table")
    if errors:
        raise SkillError(f"{skill['id']}: " + "; ".join(errors))
    return {"id": skill["id"], "version": skill["version"], "files": len(files),
            "support_files": len(support), "support_bytes": support_size,
            "entry_bytes": entry_size, "valid": True}


def build_skill(directory: Path, output: Path) -> Path:
    report = validate_skill(directory)
    directory = directory.resolve()
    output.mkdir(parents=True, exist_ok=True)
    destination = output / f"{report['id']}-{report['version']}.zip"
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for source in _files(directory):
            if source.name in {"SKILL.md", "skill.toml"}:
                continue
            archive.write(source, Path(report["id"]) / source.relative_to(directory))
        rendered = _render(directory, report["id"])
        archive.writestr((Path(report["id"]) / "SKILL.md").as_posix(), rendered)
        archive.writestr((Path(report["id"]) / "skill.toml").as_posix(), (directory / "skill.toml").read_text(encoding="utf-8"))
    return destination


def create_skill(root: Path, skill_id: str, skill_type: str = "extension", description: str = "") -> Path:
    if not SKILL_ID.fullmatch(skill_id):
        raise SkillError("Skill id must be lowercase kebab-case")
    if skill_type not in SKILL_TYPES:
        raise SkillError(f"Unknown skill type: {skill_type}")
    directory = root / skill_id
    if directory.exists():
        raise SkillError(f"Skill already exists: {directory}")
    (directory / "modules").mkdir(parents=True)
    (directory / "scripts").mkdir()
    (directory / "references").mkdir()
    (directory / "skill.toml").write_text(
        f'id = "{skill_id}"\nversion = "0.1.0"\ntype = "{skill_type}"\ndescription = {json.dumps(description, ensure_ascii=False)}\n\n'
        '[capabilities]\nprovides = []\nrequires = []\n\n[compatibility]\nagents = ["multica", "generic"]\n', encoding="utf-8")
    from importlib import resources
    template = resources.files("cae_toolkit").joinpath("resources/skill-template.md").read_text(encoding="utf-8")
    rendered = (template.replace("{{SKILL_ID}}", skill_id)
                .replace("{{DESCRIPTION}}", json.dumps(description or skill_id, ensure_ascii=False))
                .replace("{{SKILL_TITLE}}", skill_id))
    (directory / "SKILL.md").write_text(rendered, encoding="utf-8")
    return directory
