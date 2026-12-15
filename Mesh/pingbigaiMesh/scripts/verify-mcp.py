"""Actual stdio MCP discovery, plan and confirmation refusal; no native call."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pingbigaimesh.contracts import TOOLS


async def verify(home, model, output):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "pingbigaimesh.mcp_server", "--home", str(home)], env=env)
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            assert {t.name for t in listed.tools} == {t["name"] for t in TOOLS}
            for t in listed.tools:
                assert t.inputSchema == next(s["inputSchema"] for s in TOOLS if s["name"] == t.name)
            planned = await session.call_tool("pingbigaimesh_plan", {"input_path": str(model), "output_path": str(output), "component_names": ["SHIELD"]})
            assert not planned.isError, planned.content
            data = planned.structuredContent or json.loads(planned.content[0].text)
            refused = await session.call_tool("pingbigaimesh_run", {"plan": data["plan"], "confirmed": False})
            assert refused.isError and not output.exists()
            assert not (home / ".runtime").exists()
            return {"initialized": True, "tools": len(listed.tools), "plan_passed": True, "unconfirmed_run_refused": True, "native_execution": False}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="pingbigaimesh-mcp-") as temp:
        home = Path(temp); model = home / "input.hm"; model.write_bytes(b"offline plan fixture")
        print(json.dumps(asyncio.run(verify(home, model, home / "out.hm"))))
