"""Publish the thin adapter; core/MCP remains usable without Hermes."""
import argparse
import json
import shutil
import sys
from pathlib import Path

from tet_mesh_opt.api import API


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", required=True, help="Hermes home directory")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    home = Path(args.home).resolve(strict=True)
    plugins, skills = home / "plugins", home / "skills"
    if not plugins.is_dir() or not skills.is_dir():
        raise ValueError("Hermes plugins/skills directories are missing")
    destination = plugins / "hermes-tet-mesh-opt"
    if destination.exists():
        raise FileExistsError(f"Preserve/review existing adapter before replacing it: {destination}")
    external_skill = not root.is_relative_to(skills.resolve())
    skill = skills / "cae/tet-mesh-opt/SKILL.md"
    if external_skill and skill.exists():
        raise FileExistsError(f"Existing skill: {skill}")
    shutil.copytree(root / "integrations/hermes/adapter", destination)
    binding = {"python": sys.executable, "home": str(root), "config": str(root / "config.toml")}
    (destination / "binding.json").write_text(json.dumps(binding, ensure_ascii=False, indent=2), encoding="utf-8")
    specs = API(root).tools()
    (destination / "tool-schemas.json").write_text(json.dumps(specs, ensure_ascii=False, indent=2), encoding="utf-8")
    if external_skill:
        skill.parent.mkdir(parents=True, exist_ok=False)
        shutil.copy2(root / "integrations/hermes/SKILL.md", skill)
        shutil.copy2(root / "README.md", skill.parent / "README.md")
    print(f"Adapter installed: {destination}")
    print("Enable hermes-tet-mesh-opt in plugins.enabled and tet_mesh_opt in platform_toolsets.cli, then restart Hermes.")
    print(f"Configure SimLab launcher: {root / 'config.toml'} (required after installation/device migration).")


if __name__ == "__main__":
    main()
