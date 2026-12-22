"""CLI for staged 3Bar workflow; write operations require a confirmed plan."""
import argparse
import json
import sys
from pathlib import Path

from .catalog import check_bundle, describe, plan


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Staged 3Bar modelling and INP export")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("describe")
    rt = sub.add_parser("runtime-info", help="Read-only check of local HyperMesh, template and bundle readiness")
    rt.add_argument("--config", default=None)
    check = sub.add_parser("check-dependencies")
    check.add_argument("--bundle", default=None)
    handoff = sub.add_parser("plan-handoff")
    handoff.add_argument("--input", required=True)
    handoff.add_argument("--metal-component", required=True)
    handoff.add_argument("--plastic-component", required=True)
    prepare = sub.add_parser("prepare-case", help="Create a plan without running HyperMesh")
    prepare.add_argument("--input", required=True)
    prepare.add_argument("--metal-component", required=True)
    prepare.add_argument("--plastic-component", required=True)
    prepare.add_argument("--output-dir", default=None, help="Defaults to <input dir>/<input stem>_3bar")
    prepare.add_argument("--parameters", default="{}")
    prepare.add_argument("--participate", default=None, help="JSON list of component names")
    prepare.add_argument("--exclude", default=None, help="JSON list of component names")
    prepare.add_argument("--rename-plastic-to", default=None)
    prepare.add_argument("--cohesive-pairs", default=None,
                         help="JSON list of [component_a, component_b] COHESIVE pairs")
    prepare.add_argument("--staged-hm", action="store_true",
                         help="Team-lead mode: preserve the short first-step HM and export only final INP files")
    inspection = sub.add_parser("inspect-case", help="Inspect real HM components via hmbatch")
    inspection.add_argument("--plan", required=True)
    classification = sub.add_parser("classify-step", help="Confirm and merge explicitly selected STEP components")
    classification.add_argument("--plan", required=True)
    classification.add_argument("--metal-components", required=True, help="JSON list of actual imported names")
    classification.add_argument("--plastic-components", required=True, help="JSON list of actual imported names")
    classification.add_argument("--confirmed", action="store_true")
    execution = sub.add_parser("execute-case", help="Build model and export FRONT/BACK INP")
    execution.add_argument("--plan", required=True)
    execution.add_argument("--confirmed", action="store_true")
    try:
        args = parser.parse_args(argv)
        if args.command == "describe":
            result = describe()
        elif args.command == "runtime-info":
            from .api import runtime_info
            result = runtime_info(args.config)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result.get("status") == "ready" else 2
        elif args.command == "check-dependencies":
            result = check_bundle(args.bundle)
        elif args.command == "plan-handoff":
            result = plan(args.input, args.metal_component, args.plastic_component)
        else:
            from .api import prepare_case, inspect_case, classify_step, execute_case
            if args.command == "prepare-case":
                result = prepare_case(args.input, args.metal_component, args.plastic_component,
                                      args.output_dir, json.loads(args.parameters),
                                      json.loads(args.participate) if args.participate else None,
                                      json.loads(args.exclude) if args.exclude else None,
                                      args.rename_plastic_to, args.staged_hm,
                                      json.loads(args.cohesive_pairs) if args.cohesive_pairs else None)
            elif args.command == "inspect-case":
                result = inspect_case(json.loads(Path(args.plan).read_text(encoding="utf-8")))
            elif args.command == "classify-step":
                if not args.confirmed:
                    raise ValueError("explicit classification confirmation required")
                result = classify_step(json.loads(Path(args.plan).read_text(encoding="utf-8")),
                                       json.loads(args.metal_components), json.loads(args.plastic_components), confirmed=True)
            else:
                if not args.confirmed:
                    raise ValueError("explicit confirmation required")
                result = execute_case(json.loads(Path(args.plan).read_text(encoding="utf-8")), confirmed=True)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", True) and result.get("status") != "failed" else 1
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
