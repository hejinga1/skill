from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import __version__
from .api import API
from .config import ConfigurationError
from .contracts import envelope
from .store import TERMINAL


def parser():
    result = argparse.ArgumentParser(description="Portable HyperMesh/SimLab tetra meshing. Configure SimLab after installation/device migration.")
    result.add_argument("--version", action="version", version=f"tet-mesh-opt {__version__}")
    result.add_argument("--home", help="Independent data/project directory (TET_MESH_OPT_HOME)")
    result.add_argument("--config", help="Independent config.toml (TET_MESH_OPT_CONFIG)")
    commands = result.add_subparsers(dest="command", required=True)
    commands.add_parser("runtime-info")
    commands.add_parser("tools")
    call = commands.add_parser("call")
    call.add_argument("tool")
    source = call.add_mutually_exclusive_group()
    source.add_argument("--json", default="{}", help="Tool arguments as one JSON object")
    source.add_argument("--json-file", help="UTF-8 JSON argument file")
    call.add_argument("--wait", action="store_true")
    for name in ("inspect", "generate", "optimize", "check", "preview-corners"):
        p = commands.add_parser(name)
        p.add_argument("--input", required=True, help="HM: commit accepted mesh to the same file; STP/STEP: produce <stem>-mesh.hm")
        p.add_argument("--components", help="Comma-separated actual component IDs")
        p.add_argument("--expected-model-sha256")
        p.add_argument("--hypermesh-path")
        p.add_argument("--wait", action="store_true")
        if name != "inspect":
            p.add_argument("--element-size", type=float)
            p.add_argument("--minimum-size", type=float)
            p.add_argument("--minimum-collapse", type=float)
            p.add_argument("--maximum-size", type=float)
            p.add_argument("--jacobian", type=float)
            p.add_argument("--volume-tolerance", type=float)
            p.add_argument("--units", default="mm")
        if name in {"generate", "optimize", "preview-corners"}:
            p.add_argument("--output-directory", help="STP output directory only; HM input always writes back to its original path")
            p.add_argument("--simlab-path", help="SimLab .bat/.exe launcher; configure after device migration")
            p.add_argument("--refine-corners", action="store_true")
            p.add_argument("--corner-ratio", type=float)
            p.add_argument("--corner-size", type=float)
            p.add_argument("--hole-elements", type=int)
            p.add_argument("--auto-optimize", action=argparse.BooleanOptionalAction, default=None)
            p.add_argument("--native-fallback", action=argparse.BooleanOptionalAction, default=None)
            p.add_argument("--native-merge-tolerance", type=float)
            p.add_argument("--simlab-timeout-seconds", type=int)
    for name in ("status", "result", "log", "cancel", "retry"):
        p = commands.add_parser(name)
        p.add_argument("job_id")
        if name == "log":
            p.add_argument("--lines", type=int, default=100)
        if name in {"result", "retry"}:
            p.add_argument("--wait", action="store_true")
    p = commands.add_parser("list-jobs")
    p.add_argument("--limit", type=int, default=20)
    return result


def wait_for(api, job_id):
    deadline = time.monotonic() + api.config.timeout_seconds + api.config.lock_timeout_seconds + 1800
    while True:
        result = api.call("tet_mesh_job_result", {"job_id": job_id})
        if not result.get("success") or result.get("status") in TERMINAL:
            return result
        if time.monotonic() >= deadline:
            return envelope(success=False, status="running", job_id=job_id, error_code="CLIENT_WAIT_TIMEOUT",
                error="Client wait deadline reached; the persistent job can still be queried or cancelled")
        time.sleep(0.5)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    args = parser().parse_args()
    try:
        api = API(args.home, args.config)
        if args.command == "tools":
            result = envelope(success=True, tools=api.tools())
        elif args.command == "runtime-info":
            result = api.call("tet_mesh_runtime_info")
        elif args.command == "call":
            text = Path(args.json_file).read_text(encoding="utf-8-sig") if args.json_file else args.json
            result = api.call(args.tool, json.loads(text))
        elif args.command in {"inspect", "generate", "optimize", "check", "preview-corners"}:
            excluded = {"home", "config", "command", "wait", "input", "components"}
            values = {key: value for key, value in vars(args).items() if key not in excluded and value is not None}
            values["input_model_path"] = args.input
            if args.components:
                values["component_ids"] = [int(v.strip()) for v in args.components.split(",")]
            result = api.call("tet_mesh_" + args.command.replace("-", "_"), values)
        else:
            names = {"status": "job_status", "result": "job_result", "log": "job_log", "cancel": "cancel_job", "retry": "retry_job", "list-jobs": "list_jobs"}
            values = {key: value for key, value in vars(args).items() if key in {"job_id", "lines", "limit"}}
            result = api.call("tet_mesh_" + names[args.command], values)
        if getattr(args, "wait", False) and result.get("success") and result.get("job_id"):
            result = wait_for(api, result["job_id"])
    except (ValueError, OSError, ConfigurationError) as exc:
        result = envelope(success=False, status="failed", error_code=getattr(exc, "code", "INVALID_REQUEST"), error=str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    accepted = result.get("success", False)
    if isinstance(result.get("result"), dict):
        accepted = result["result"].get("success", False)
    raise SystemExit(0 if accepted else 2)


if __name__ == "__main__":
    main()
