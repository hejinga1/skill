import json
import os
import subprocess
from pathlib import Path


def register(ctx):
    from tools.registry import tool_error, tool_result
    root = Path(__file__).resolve().parent
    binding = json.loads((root / "binding.json").read_text(encoding="utf-8"))
    schemas = json.loads((root / "tool-schemas.json").read_text(encoding="utf-8"))
    for spec in schemas:
        def handler_for(name):
            def handler(args, **_):
                try:
                    python = os.environ.get("TET_MESH_OPT_PYTHON") or binding["python"]
                    home = os.environ.get("TET_MESH_OPT_HOME") or binding["home"]
                    command = [python, "-m", "tet_mesh_opt.cli", "--home", home, "--config", binding["config"],
                        "call", name, "--json", json.dumps(args, ensure_ascii=False)]
                    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
                    process = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=150,
                        encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **options)
                    result = json.loads(process.stdout)
                    if not result.get("success"):
                        return tool_error(result.get("error", "Tet Mesh Opt request failed"), result=result)
                    return tool_result(result)
                except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                    return tool_error(f"Tet Mesh Opt adapter: {exc}; check the standalone Python binding and configure SimLab.")
            return handler
        ctx.register_tool(name=spec["name"], toolset="tet_mesh_opt", schema={"name": spec["name"],
            "description": spec["description"], "parameters": spec["inputSchema"]},
            handler=handler_for(spec["name"]), check_fn=lambda: True, emoji="🔺")
