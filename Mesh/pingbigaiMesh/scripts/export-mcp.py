import argparse
import json
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    p = argparse.ArgumentParser()
    p.add_argument("--python", default=sys.executable)
    p.add_argument("--home", default=str(root))
    p.add_argument("--config")
    p.add_argument("--output", default=str(root / "mcp.connection.json"))
    args = p.parse_args()
    output = Path(args.output).resolve()
    if not output.parent.is_dir():
        raise SystemExit("Output parent must exist")
    command = str(Path(args.python).resolve())
    if not Path(command).is_file():
        raise SystemExit("Server Python executable not found")
    words = ["-m", "pingbigaimesh.mcp_server", "--home", str(Path(args.home).resolve()), "--transport", "stdio"]
    if args.config:
        words += ["--config", str(Path(args.config).resolve())]
    output.write_text(json.dumps({"mcpServers": {"pingbigaimesh": {"command": command, "args": words}}}, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
