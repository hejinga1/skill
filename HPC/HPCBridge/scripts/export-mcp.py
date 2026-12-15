"""Generate connection JSON without editing any Agent or SSH configuration."""
import argparse
import json
import sys
from pathlib import Path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--config", required=True, help="Private operator config outside computation workspace")
    parser.add_argument("--output", default="mcp.connection.json")
    args = parser.parse_args()
    payload = {"mcpServers": {"hpcbridge": {"command": str(Path(args.python).resolve()),
        "args": ["-m", "hpcbridge.mcp_server", "--config", str(Path(args.config).resolve())], "env": {}}}}
    with Path(args.output).open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
    print("Connection file created; no registration, monitor or cluster operation was performed.")
