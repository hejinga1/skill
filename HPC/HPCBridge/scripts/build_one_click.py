"""Build reproducible TeamX Skill ZIP, self-installer and one-click delivery ZIP."""
from __future__ import annotations

import base64
import hashlib
import json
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


def build_skill_zip(version: str) -> Path:
    target = DIST / "hpcbridge-teamx-skill.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(ROOT / "teamx-skill" / "SKILL.md", "hpcbridge/SKILL.md")
        archive.write(ROOT / "teamx-skill" / "skill.toml", "hpcbridge/skill.toml")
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
