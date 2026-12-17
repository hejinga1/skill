"""CLI stdout is one JSON envelope (except --help); native logs stay in files."""
import argparse
import json
import time
from pathlib import Path

from .api import API
from .contracts import envelope
from .store import TERMINAL


def component_list(text):
    return [part.strip() for part in text.split(",") if part.strip()]


def solid_list(text):
    return [int(part) for part in text.replace(";", ",").split(",") if part.strip()]


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps(envelope(success=False, status="failed", error_code="CLI_ARGUMENTS", error=message)))
        raise SystemExit(2)


def main(argv=None):
    parser = Parser(description="Independent envelope bridge: plan, confirm, queue, validate")
    parser.add_argument("--home")
    parser.add_argument("--config")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("runtime-info")
    sub.add_parser("tools")
    plan = sub.add_parser("plan")
    plan.add_argument("--input", required=True)
    plan.add_argument("--output", required=True)
    plan.add_argument("--mode", choices=["components", "solids"], default="components")
    plan.add_argument("--components", default="")
    plan.add_argument("--solids", default="")
    plan.add_argument("--parameters", default="{}")
    plan.add_argument("--allow-partial", action="store_true", help="Record partial targets without publishing a partial HM; return the previous accepted HM")
    inspect = sub.add_parser("inspect")
    inspect.add_argument("--input", required=True)
    inspect.add_argument("--components", default="")
    inspect.add_argument("--solids", default="")
    inspect.add_argument("--hypermesh-path")
    inspect.add_argument("--wait", action="store_true")
    run = sub.add_parser("run")
    run.add_argument("--plan", required=True, help="JSON envelope or its plan object")
    run.add_argument("--confirmed", action="store_true")
    run.add_argument("--hypermesh-path")
    run.add_argument("--wait", action="store_true")
    for name in ("status", "result", "log", "cancel", "retry"):
        command = sub.add_parser(name)
        command.add_argument("job_id")
        if name == "log":
            command.add_argument("--lines", type=int, default=100)
        if name == "retry":
            command.add_argument("--confirmed", action="store_true")
            command.add_argument("--wait", action="store_true")
    jobs = sub.add_parser("jobs")
    jobs.add_argument("--limit", type=int, default=20)
    call = sub.add_parser("call")
    call.add_argument("tool")
    call.add_argument("--json-file", required=True)
    call.add_argument("--wait", action="store_true")
    args = parser.parse_args(argv)
    try:
        api = API(args.home, args.config)
        name = args.command
        if name == "tools":
            result = envelope(success=True, tools=api.tools())
        else:
            if name == "plan":
                tool, values = "plan", {"input_path": args.input, "output_path": args.output, "mode": args.mode,
                                       "component_names": component_list(args.components),
                                       "solid_ids": solid_list(args.solids), "allow_partial": args.allow_partial,
                                       "parameters": json.loads(args.parameters)}
            elif name == "run":
                plan = json.loads(Path(args.plan).read_text(encoding="utf-8-sig"))
                tool, values = "run", {"plan": plan.get("plan", plan), "confirmed": args.confirmed, "hypermesh_path": args.hypermesh_path}
            elif name == "inspect":
                tool, values = "inspect", {"input_path": args.input, "component_names": component_list(args.components),
                                           "solid_ids": solid_list(args.solids), "hypermesh_path": args.hypermesh_path}
            elif name in {"status", "result", "log", "cancel", "retry"}:
                tool = {"status": "job_status", "result": "job_result", "log": "job_log", "cancel": "cancel_job", "retry": "retry_job"}[name]
                values = {"job_id": args.job_id}
                if name == "log":
                    values["lines"] = args.lines
                if name == "retry":
                    values["confirmed"] = args.confirmed
            elif name == "jobs":
                tool, values = "list_jobs", {"limit": args.limit}
            elif name == "call":
                tool, values = args.tool, json.loads(Path(args.json_file).read_text(encoding="utf-8-sig"))
            else:
                tool, values = "runtime_info", {}
            result = api.call(tool if tool.startswith("envelopemesh_") else "envelopemesh_" + tool, values)
            if getattr(args, "wait", False) and result.get("status") == "queued":
                job_id = result["job_id"]
                while True:
                    polled = api.call("envelopemesh_job_result", {"job_id": job_id})
                    if not polled.get("success") or polled.get("status") in TERMINAL:
                        result = polled.get("result") or polled
                        break
                    time.sleep(0.2)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0 if result.get("success") else 1
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        print(json.dumps(envelope(success=False, status="failed", error_code="CLI_FAILED", error=str(exc)), ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
