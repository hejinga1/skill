from __future__ import annotations

import argparse
import json
from pathlib import Path

from .catalog import SkillError, build_skill, create_skill, discover_skills, skills_dir, validate_skill


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cae-skills", description="Create, validate and build Agent skills")
    parser.add_argument("--root", type=Path, default=skills_dir())
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    create = commands.add_parser("create")
    create.add_argument("id")
    create.add_argument("--type", default="extension", choices=["project", "workflow", "extension", "orchestrator"])
    create.add_argument("--description", default="")
    validate = commands.add_parser("validate")
    validate.add_argument("id")
    build = commands.add_parser("build")
    build.add_argument("id", nargs="?")
    build.add_argument("--all", action="store_true")
    build.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        skills = discover_skills(args.root)
        if args.action == "list":
            print(json.dumps([{k: v for k, v in s.items() if k not in {"path", "manifest"}} for s in skills], indent=2))
            return 0
        if args.action == "create":
            print(create_skill(args.root, args.id, args.type, args.description))
            return 0
        selected = skills
        if getattr(args, "id", None):
            selected = [s for s in skills if s["id"] == args.id]
            if not selected:
                raise SkillError(f"Unknown skill: {args.id}")
        if args.action == "validate":
            print(json.dumps([validate_skill(s["path"]) for s in selected], indent=2))
            return 0
        output = args.output or args.root.parent / "dist" / "skills"
        paths = [build_skill(s["path"], output) for s in selected]
        print(json.dumps({"built": [str(p) for p in paths]}, indent=2))
        return 0
    except (SkillError, OSError) as exc:
        parser.exit(2, f"cae-skills: {exc}\n")
