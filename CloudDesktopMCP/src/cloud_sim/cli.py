"""Local operator console. Approval and execution are never exposed through MCP."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
from .backend import run_once
from .config import load, server_config
from .http_server import make_server
from .safety import BridgeError, new_key, read_key, require, safe_path
from .service import Service
from .store import Store


def output(value):
    print(json.dumps(value, ensure_ascii=True, indent=2), flush=True)


def init_state(root):
    root = Path(root).expanduser().absolute()
    safe_path(root, root)
    require(not root.exists(), "state-directory-exists")
    root.mkdir(parents=True, mode=0o700)
    for folder in ("inputs", "outputs", "diagnostics"):
        (root / folder).mkdir(mode=0o700)
    new_key(root / "agent.key")
    Store(root)
    return {"state_dir": str(root), "credentials_printed": False,
            "next_step": "Restrict directory ACLs, then configure the client credential file separately."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="Private cloud TOML path")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--state-dir", required=True)
    commands.add_parser("serve")
    commands.add_parser("pending")
    show = commands.add_parser("review")
    show.add_argument("operation_id")
    decision = commands.add_parser("approve")
    decision.add_argument("operation_id")
    decision.add_argument("--digest", required=True)
    decision.add_argument("--yes", action="store_true", help="Operator confirms the previously reviewed exact digest")
    reject = commands.add_parser("reject")
    reject.add_argument("operation_id")
    reject.add_argument("--digest", required=True)
    worker = commands.add_parser("worker")
    worker.add_argument("--execute-approved", action="store_true", help="Explicit permission to run approved native operations")
    worker.add_argument("--watch", action="store_true", help="Keep a foreground worker active until Ctrl+C")
    commands.add_parser("doctor")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            output(init_state(args.state_dir))
            return 0
        require(bool(args.config), "config-required")
        config = load(args.config)
        root, host, port = server_config(config)
        store = Store(root)
        if args.command == "worker":
            require(args.execute_approved, "execute-approved-flag-required", 403)
            require(os.name == "nt", "windows-execution-required")
        if args.command in ("serve", "worker", "doctor"):
            from .config import local_path as config_path
            from threebar.runtime import load_config
            native = load_config(config_path(config, "threebar_config"))
            native["diagnostics_dir"] = str(root / "diagnostics")
            from threebar.workflow import ThreeBar
            backend = ThreeBar(config=native)
        if args.command == "pending":
            output(store.pending())
        elif args.command == "review":
            output(store.approval_detail(args.operation_id))
        elif args.command in ("approve", "reject"):
            if args.command == "approve":
                require(args.yes, "explicit-operator-confirmation-required", 403)
            output(store.decide(args.operation_id, args.digest, args.command == "approve"))
        elif args.command == "serve":
            service = Service(root, backend)
            server = make_server(service, read_key(root / "agent.key"), port)
            print(f"Cloud API on {host}:{port}; no software is started. Approval is local only.", file=sys.stderr)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
        elif args.command == "worker":
            while True:
                result = run_once(store, backend)
                output(result)
                if not args.watch:
                    return 1 if result.get("state") == "failed" else 0
                if result.get("state") == "failed":
                    return 1
                time.sleep(2)
        elif args.command == "doctor":
            from threebar.runtime import ensure_runtime
            report = ensure_runtime(backend.config)
            output({"configured_files_present": True, "resource_count": len(report["bundle"]["files"]),
                    "native_execution_performed": False, "license_verified": False})
        return 0
    except BridgeError as error:
        output({"error": error.code})
        return 1
    except KeyboardInterrupt:
        return 130
    except Exception:
        output({"error": "configuration-or-runtime-error-check-private-cloud-logs"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
