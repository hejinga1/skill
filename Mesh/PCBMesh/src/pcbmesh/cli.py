"""JSON CLI, including typed PCB convenience commands and generic tool calls."""
import argparse
import json
import time
from pathlib import Path

from .api import API
from .contracts import envelope
from .core import STAGES
from .runtime import TERMINAL, atomic_json


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps(envelope(success=False, status="failed", error_code="CLI_ARGUMENTS", error=message)))
        raise SystemExit(2)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main(argv=None):
    parser = Parser(description="Portable PCB/chip/solder mesh bridge")
    parser.add_argument("--home")
    parser.add_argument("--config")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("runtime-info")
    sub.add_parser("tools")
    for name in ("inspect", "check"):
        p = sub.add_parser(name)
        p.add_argument("--input", required=True)
        p.add_argument("--components", default="")
        p.add_argument("--hypermesh-path")
        p.add_argument("--wait", action="store_true")
        if name == "check":
            p.add_argument("--parameters", default="{}")
    p = sub.add_parser("plan")
    p.add_argument("--json-file")
    p.add_argument("--input")
    p.add_argument("--output")
    p.add_argument("--board")
    p.add_argument("--chips", help="Path to a UTF-8 JSON array of chip row objects (not inline JSON)")
    p.add_argument("--stage", choices=STAGES, default="all")
    p.add_argument("--line-ids", default="")
    p.add_argument("--reuse-chip-mesh", action="store_true")
    p.add_argument("--replace-pcb-mesh", action="store_true")
    p.add_argument("--pad-components", default="", help="Additional exact pad-curve collectors")
    p.add_argument("--allow-face-pending", action="store_true", help="Record face_pending without publishing a diagnostic HM; return fallback HM")
    p.add_argument("--parameters", default="{}")
    p.add_argument("--save-plan", help="Save the JSON plan without PowerShell redirection encoding issues")
    p = sub.add_parser("run")
    p.add_argument("--plan", required=True)
    p.add_argument("--confirmed", action="store_true")
    p.add_argument("--hypermesh-path")
    p.add_argument("--wait", action="store_true")
    for name in ("status", "result", "log", "cancel", "retry"):
        p = sub.add_parser(name)
        p.add_argument("job_id")
        if name == "log":
            p.add_argument("--lines", type=int, default=100)
        if name == "retry":
            p.add_argument("--confirmed", action="store_true")
            p.add_argument("--wait", action="store_true")
    p = sub.add_parser("jobs")
    p.add_argument("--limit", type=int, default=20)
    p = sub.add_parser("call")
    p.add_argument("tool")
    p.add_argument("--json-file", required=True)
    p.add_argument("--wait", action="store_true")
    args = parser.parse_args(argv)
    try:
        api = API(args.home, args.config)
        command = args.command
        if command == "tools":
            result = envelope(success=True, tools=api.tools())
        else:
            if command == "plan":
                if args.json_file:
                    values = read_json(args.json_file)
                else:
                    if not all((args.input, args.output, args.board)):
                        parser.error("plan requires --input, --output and --board, or --json-file")
                    values = {"input_path": args.input, "output_path": args.output, "pcb_component_name": args.board,
                              "chips": read_json(args.chips) if args.chips else [], "stage": args.stage,
                              "line_ids": [int(x) for x in args.line_ids.split(",") if x.strip()], "parameters": json.loads(args.parameters),
                              "reuse_chip_mesh": args.reuse_chip_mesh, "replace_pcb_mesh": args.replace_pcb_mesh,
                              "pad_component_names": [x.strip() for x in args.pad_components.split(",") if x.strip()],
                              "allow_face_pending": args.allow_face_pending}
                tool = "plan"
            elif command in ("inspect", "check"):
                tool = command
                values = {"input_path": args.input, "component_names": [x.strip() for x in args.components.split(",") if x.strip()],
                          "hypermesh_path": args.hypermesh_path}
                if command == "check":
                    values["parameters"] = json.loads(args.parameters)
            elif command == "run":
                plan = read_json(args.plan)
                tool, values = "run", {"plan": plan.get("plan", plan), "confirmed": args.confirmed, "hypermesh_path": args.hypermesh_path}
            elif command in ("status", "result", "log", "cancel", "retry"):
                tool = {"status": "job_status", "result": "job_result", "log": "job_log", "cancel": "cancel_job", "retry": "retry_job"}[command]
                values = {"job_id": args.job_id}
                if command == "log":
                    values["lines"] = args.lines
                if command == "retry":
                    values["confirmed"] = args.confirmed
            elif command == "jobs":
                tool, values = "list_jobs", {"limit": args.limit}
            elif command == "call":
                tool, values = args.tool.removeprefix("pcbmesh_"), read_json(args.json_file)
            else:
                tool, values = "runtime_info", {}
            result = api.call("pcbmesh_" + tool, values)
            if command == "plan" and args.save_plan and result.get("success"):
                atomic_json(Path(args.save_plan), result)
            if getattr(args, "wait", False) and result.get("status") == "queued":
                job_id = result["job_id"]
                while True:
                    state = api.call("pcbmesh_job_status", {"job_id": job_id})
                    if not state.get("success"):
                        result = state
                        break
                    if state["status"] in TERMINAL:
                        reply = api.call("pcbmesh_job_result", {"job_id": job_id})
                        result = reply.get("result") or reply
                        break
                    time.sleep(0.2)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0 if result.get("success") else 1
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        print(json.dumps(envelope(success=False, status="failed", error_code="CLI_FAILED", error=str(exc)), ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
