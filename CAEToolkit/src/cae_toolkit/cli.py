from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__
from .core import ToolkitError, capabilities, data_dir, load_registry, run_project


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cae", description="Portable CAE project and Agent toolkit")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--json", action="store_true", help="Emit machine-readable output")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("capabilities", help="List registered projects and availability")
    commands.add_parser("doctor", help="Check runtime, data directory and project commands")
    project = commands.add_parser("project", help="Run a registered project without installing it")
    project.add_argument("project_id")
    project.add_argument("arguments", nargs=argparse.REMAINDER)
    run = commands.add_parser("run", help="Run a registered project; arguments after -- are forwarded")
    run.add_argument("project_id")
    run.add_argument("arguments", nargs=argparse.REMAINDER)
    plugin = commands.add_parser("plugin", help="Run a registered Python plugin")
    plugin.add_argument("plugin_id")
    plugin.add_argument("arguments", nargs=argparse.REMAINDER)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.action in {"project", "run"}:
            arguments = args.arguments
            if arguments[:1] == ["--"]:
                arguments = arguments[1:]
            result = run_project(args.project_id, arguments)
            if result.stdout:
                sys.stdout.write(result.stdout)
            if result.stderr:
                sys.stderr.write(result.stderr)
            return result.returncode
        if args.action == "plugin":
            from .plugins import PluginError, run_plugin
            arguments = args.arguments
            if arguments[:1] == ["--"]:
                arguments = arguments[1:]
            try:
                return run_plugin(args.plugin_id, arguments)
            except PluginError as exc:
                print(f"cae: {exc}", file=sys.stderr)
                return 2
        report = capabilities()
        if args.action == "doctor":
            report["diagnostics"] = {
                "python": sys.version.split()[0],
                "toolkit_home": os.environ.get("CAE_TOOLKIT_HOME", "package location"),
                "data_dir": str(data_dir()),
                "data_dir_writable": _writable(data_dir()),
            }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if all(p["available"] for p in report["projects"]) else 2
    except ToolkitError as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        else:
            print(f"cae: {exc}", file=sys.stderr)
        return 2


def _writable(path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


if __name__ == "__main__":
    raise SystemExit(main())
