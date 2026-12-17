"""Build reproducible TeamX Skill ZIP, self-installer and one-click delivery ZIP."""
from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path
import shutil
import textwrap
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def b64_block(data: bytes) -> str:
    return "\n".join(textwrap.wrap(base64.b64encode(data).decode("ascii"), 76))


def wheel_version(wheel: Path) -> str:
    parts = wheel.name.split("-")
    if len(parts) < 5 or not parts[0] or not parts[1]:
        raise ValueError(f"Invalid wheel filename: {wheel.name}")
    return parts[1]


def render_skill_version(text: str, version: str, label: str) -> tuple[dict, str]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.!+_-]*", version):
        raise ValueError(f"Invalid Skill/wheel version: {version}")
    if label.endswith(".toml"):
        metadata = tomllib.loads(text)
        if metadata.get("id") != "hpcbridge" or not metadata.get("version"):
            raise ValueError("Invalid hpcbridge skill.toml metadata")
        rendered, count = re.subn(r'(?m)^version\s*=\s*["\'][^"\']+["\']',
                                  f'version = "{version}"', text, count=1)
    else:
        if not text.startswith("---\n"):
            raise ValueError("SKILL.md is missing YAML frontmatter")
        end = text.find("\n---", 4)
        if end < 0:
            raise ValueError("SKILL.md has unterminated YAML frontmatter")
        frontmatter = text[4:end]
        match = re.search(r"^version:\s*['\"]?([^'\"\s]+)['\"]?\s*$", frontmatter, re.MULTILINE)
        if not match:
            raise ValueError("SKILL.md frontmatter is missing version")
        metadata = {"id": "hpcbridge", "version": match.group(1)}
        frontmatter, count = re.subn(r"(?m)^version:.*$", f"version: {version}", frontmatter, count=1)
        rendered = "---\n" + frontmatter + text[end:]
    if count != 1:
        raise ValueError(f"Unable to render Skill version in {label}")
    return metadata, rendered


def build_skill_zip(version: str) -> Path:
    metadata_text = (ROOT / "teamx-skill" / "skill.toml").read_text(encoding="utf-8")
    _, rendered_toml = render_skill_version(metadata_text, version, "skill.toml")
    skill_text = (ROOT / "teamx-skill" / "SKILL.md").read_text(encoding="utf-8")
    _, skill_text = render_skill_version(skill_text, version, "SKILL.md")
    target = DIST / "hpcbridge-teamx-skill.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("hpcbridge/SKILL.md", skill_text)
        archive.writestr("hpcbridge/skill.toml", rendered_toml)
    return target


def build_self_install(version: str, wheel: Path, skill_zip: Path, config_template: Path) -> Path:
    template = (ROOT / "scripts" / "self_install.ps1.template").read_text(encoding="utf-8")
    replacements = {
        "__VERSION__": version,
        "__WHEEL_BASE64__": b64_block(wheel.read_bytes()),
        "__SKILL_BASE64__": b64_block(skill_zip.read_bytes()),
        "__CONFIG_BASE64__": b64_block(config_template.read_bytes()),
    }
    for key, value in replacements.items():
        template = template.replace(key, value)
    target = DIST / "hpcbridge_self_install.ps1"
    target.write_text(template, encoding="utf-8", newline="\n")
    return target


def build_one_click(version: str, wheel: Path, skill_zip: Path, config_template: Path) -> Path:
    actual = wheel_version(wheel)
    if actual != version:
        raise ValueError(f"Wheel version mismatch: requested {version}, wheel {actual}")
    with zipfile.ZipFile(skill_zip) as archive:
        metadata = tomllib.loads(archive.read("hpcbridge/skill.toml").decode("utf-8"))
        skill_text = archive.read("hpcbridge/SKILL.md").decode("utf-8")
    match = re.search(r"^version:\s*['\"]?([^'\"\s]+)['\"]?\s*$", skill_text.split("---", 2)[1], re.MULTILINE)
    markdown_version = match.group(1) if match else None
    if metadata.get("version") != version or markdown_version != version:
        raise ValueError(f"Skill ZIP version mismatch: requested {version}, "
                         f"skill.toml {metadata.get('version')}, SKILL.md {markdown_version}")
    folder = f"HPCBridge-OneClick-{version}"
    target = DIST / f"{folder}.zip"
    files = {
        f"{folder}/{wheel.name}": wheel,
        f"{folder}/hpcbridge-skill.zip": skill_zip,
        f"{folder}/hpcbridge.toml.example": config_template,
        f"{folder}/install_hpcbridge.bat": ROOT / "scripts" / "install_hpcbridge.bat",
        f"{folder}/install_hpcbridge.ps1": ROOT / "scripts" / "install_hpcbridge.ps1",
        f"{folder}/load_hpcbridge_to_teamx.ps1": ROOT / "scripts" / "load_hpcbridge_to_teamx.ps1",
        f"{folder}/README.txt": ROOT / "scripts" / "ONE_CLICK_README.txt",
    }
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, source in files.items():
            archive.write(source, name)
    staging = DIST / folder
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    for name, source in files.items():
        destination = staging / Path(name).relative_to(folder)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    return target


def main():
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = metadata["project"]["version"]
    wheel = DIST / f"hpcbridge-{version}-py3-none-any.whl"
    if not wheel.is_file():
        raise SystemExit(f"Missing {wheel}; build the wheel first")
    config_template = ROOT / "deploy" / "ehpc" / "hpcbridge.toml.example"
    if not config_template.is_file():
        config_template = ROOT / "config.example.toml"
    skill_zip = build_skill_zip(version)
    self_install = build_self_install(version, wheel, skill_zip, config_template)
    one_click = build_one_click(version, wheel, skill_zip, config_template)
    print(json.dumps({
        "version": version,
        "skill_zip": {"path": str(skill_zip), "sha256": sha256(skill_zip), "size": skill_zip.stat().st_size},
        "self_install": {"path": str(self_install), "sha256": sha256(self_install), "size": self_install.stat().st_size},
        "one_click": {"path": str(one_click), "sha256": sha256(one_click), "size": one_click.stat().st_size},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
