"""Generate connection data only; never edits any harness configuration."""
import argparse
import json
import sys
from pathlib import Path


def export(home, python, output):
    home = Path(home).resolve()
    payload = {"mcpServers": {"envelopemesh": {"command": str(Path(python).resolve()),
        "args": ["-m", "envelopemesh.mcp_server", "--home", str(home), "--config", str(home / "config.toml"), "--transport", "stdio"],
        "env": {}}}}
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite {output}; choose a new connection file")
    with output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--output")
    args = parser.parse_args()
    print(export(args.home, args.python, args.output or Path(args.home) / "mcp.connection.json"))
