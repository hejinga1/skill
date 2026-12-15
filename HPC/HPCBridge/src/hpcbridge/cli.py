"""All CLI results are standard JSON; no arbitrary SSH-command entry point."""
import argparse
import json
import os
from pathlib import Path

from .api import API
from .config import RequestError
from .contracts import envelope


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps(envelope("cli", False, "invalid_arguments", error={"code": "CLI_ARGUMENTS", "message": message})))
        raise SystemExit(2)


def _onboard(api, args):
    def ask(label, value):
        return value or input(label + ": ").strip()
    login = ask("集群登录地址", args.login_host)
    account = ask("你的集群账号", args.account)
    workspace = ask("本地计算文件目录", args.workspace)
    configured = api.call("hpc_configure_profile", {"profile": args.profile, "login_host": login,
        "account": account, "workspace_root": workspace, "port": args.port,
        "remote_workshop": args.remote_workshop, "proxy_jump": args.proxy_jump})
    if not configured["success"]:
        return configured
    key = {"ran": False, "instruction": "需要密钥登录时加 --setup-key；密码只在本地终端输入"}
    if args.setup_key:
        from .bootstrap import install_key
        key = install_key(login, args.port, account)
    verification = api.call("hpc_verify_connection", {"profile": args.profile})
    return envelope("onboard", verification["success"], verification["status"],
        {"profile": args.profile, "configured": configured["data"], "key_setup": key,
         "verification": verification["data"], "verification_error": verification["error"]},
        warnings=verification["warnings"], next_action=verification["next_action"])


def main(argv=None):
    parser = Parser(description="HPCBridge: register securely, prepare, confirm, submit and monitor")
    parser.add_argument("--config")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("runtime-info", "software", "tools", "jobs"):
        sub.add_parser(name)
    call = sub.add_parser("call")
    call.add_argument("operation")
    call.add_argument("--json-file", required=True)
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--json-file", required=True, help="Input/cases/script/parameters JSON; contains no credentials")
    submit = sub.add_parser("submit")
    submit.add_argument("--plan", required=True)
    submit.add_argument("--confirmed", action="store_true")
    submit.add_argument("--confirmation-ref")
    for name in ("result", "resume"):
        item = sub.add_parser(name)
        item.add_argument("submission_id")
        if name == "resume":
            item.add_argument("--confirmed", action="store_true")
    for name in ("status", "environment", "user-jobs"):
        item = sub.add_parser(name)
        item.add_argument("--profile", default="default")
        if name == "status":
            item.add_argument("job_id")
        if name == "environment":
            item.add_argument("--software")
            item.add_argument("--executables", nargs="*", default=[])
            item.add_argument("--modules", nargs="*", default=[])
    drafts_parser = sub.add_parser("drafts", help="Inspect or clean local draft snapshots")
    drafts_sub = drafts_parser.add_subparsers(dest="drafts_action", required=True)
    drafts_cleanup = drafts_sub.add_parser("cleanup", help="Remove expired unsubmitted drafts and accepted-batch snapshots")
    drafts_cleanup.add_argument("--older-than-hours", type=int, default=24)
    drafts_cleanup.add_argument("--dry-run", action="store_true")
    onboard = sub.add_parser("onboard", help="First-time setup: login address + account, no secrets in arguments")
    onboard.add_argument("--login-host")
    onboard.add_argument("--account")
    onboard.add_argument("--workspace")
    onboard.add_argument("--port", type=int, default=22)
    onboard.add_argument("--remote-workshop", default="~/workshop")
    onboard.add_argument("--proxy-jump")
    onboard.add_argument("--profile", default="default")
    onboard.add_argument("--state-dir", help="Writable private state directory (for DLP/read-only HOME environments)")
    onboard.add_argument("--setup-key", action="store_true")
    monitor = sub.add_parser("monitor")
    monitor.add_argument("action", choices=["status", "start", "stop", "once", "run"])
    args = parser.parse_args(argv)
    try:
        if getattr(args, "command", None) == "onboard" and getattr(args, "state_dir", None):
            os.environ["HPCBRIDGE_STATE"] = args.state_dir
        api = API(args.config)
        if args.command == "drafts":
            from . import drafts
            if args.older_than_hours < 0:
                raise RequestError("INVALID_ARGUMENTS", "older-than-hours must be non-negative")
            result = envelope("cleanup_drafts", True, "cleaned",
                drafts.cleanup(api.config, api.context, args.older_than_hours * 3600, args.dry_run))
        elif args.command == "onboard":
            result = _onboard(api, args)
        elif args.command == "tools":
            result = envelope("tools", True, "ok", {"tools": api.tools()})
        elif args.command == "monitor":
            from . import supervisor, worker
            if args.action in {"start", "stop", "status"}:
                result = envelope("monitor", True, "ok", getattr(supervisor, args.action)(api.config))
            elif args.action == "once":
                api.config.ensure_state()
                result = envelope("monitor", True, "polled", worker.poll_once(api))
            else:
                import sys
                sys.argv = [sys.argv[0], "--config", str(api.config.path)]
                worker.main()
                return 0
        else:
            operation, values = {
                "runtime-info": ("runtime_info", {}), "software": ("list_software", {}),
                "jobs": ("list_jobs", {}), "user-jobs": ("user_jobs", {"profile": getattr(args, "profile", "default")}),
            }.get(args.command, (None, None))
            if args.command in {"call", "prepare"}:
                operation = args.operation if args.command == "call" else "prepare_job"
                values = json.loads(Path(args.json_file).read_text(encoding="utf-8-sig"))
            elif args.command == "submit":
                plan = json.loads(Path(args.plan).read_text(encoding="utf-8-sig"))
                plan = plan.get("data", plan)
                operation, values = "submit_job", {"draft_id": plan["draft_id"], "confirmation_token": plan["confirmation_token"],
                    "confirmed": args.confirmed, "confirmation_ref": args.confirmation_ref}
            elif args.command in {"result", "resume"}:
                operation = "submission_result" if args.command == "result" else "resume_submission"
                values = {"submission_id": args.submission_id}
                if args.command == "resume":
                    values["confirmed"] = args.confirmed
            elif args.command == "status":
                operation, values = "job_status", {"profile": args.profile, "job_id": args.job_id}
            elif args.command == "environment":
                operation, values = "check_environment", {"profile": args.profile, "software": args.software,
                    "executables": args.executables, "modules": args.modules}
            result = api.call(operation if operation.startswith("hpc_") else "hpc_" + operation, values)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0 if result["success"] else 1
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps(envelope("cli", False, "failed", error={"code": getattr(exc, "code", "CLI_FAILED"), "message": str(exc)}), ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
