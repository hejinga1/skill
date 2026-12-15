"""One-off smoke: a real MCP server process starts with an injected identity and answers initialize."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    with tempfile.TemporaryDirectory() as folder:
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
        process = subprocess.Popen(
            [sys.executable, "-m", "geom_clean.mcp.geom_check_server",
             "--caller-id", "smoke-user", "--workspace-root", folder],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env=env, cwd=ROOT)
        try:
            request = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                  "clientInfo": {"name": "smoke", "version": "0"}}}
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.flush()
            line = process.stdout.readline()
            response = json.loads(line)
            server_info = response.get("result", {}).get("serverInfo", {})
            print(json.dumps({"handshake": "ok", "server": server_info}, ensure_ascii=False))
            return 0 if server_info.get("name", "").startswith("Geom-Clean") else 1
        finally:
            process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
