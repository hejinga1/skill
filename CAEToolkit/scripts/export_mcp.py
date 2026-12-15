"""Generate an MCP registration without embedding environment secrets."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Export a local cae-toolkit MCP registration")
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--name", default="cae-toolkit")
    parser.add_argument("--source-root", type=Path, help="Optional source tree for uninstalled development use")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    environment = {}
    if args.source_root:
        source = args.source_root.resolve()
        if not (source / "cae_toolkit").is_dir() and not (source / "src/cae_toolkit").is_dir():
            parser.error(f"Not a toolkit source tree: {source}")
        environment["PYTHONPATH"] = str(source / "src" if (source / "src/cae_toolkit").is_dir() else source)
    config = {"mcpServers": {args.name: {
        "command": str(Path(args.python).resolve()),
        "args": ["-m", "cae_toolkit.mcp_server"],
        "env": environment,
    }}}
    text = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
