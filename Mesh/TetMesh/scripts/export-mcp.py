import argparse
import json
import sys
from pathlib import Path

from tet_mesh_opt.config import Config

parser = argparse.ArgumentParser()
parser.add_argument("--home")
args = parser.parse_args()
config = Config.load(args.home)
root = Path(config.home)
root.mkdir(parents=True, exist_ok=True)
connection = {"transport": "stdio", "command": sys.executable,
    "args": ["-m", "tet_mesh_opt.mcp_server", "--home", str(root), "--config", config.config_path], "env": {}}
path = root / "mcp.connection.json"
path.write_text(json.dumps(connection, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"MCP connection: {path}")
print("Configure SimLab launcher on first use and after device migration.")
