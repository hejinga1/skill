"""Actual stdio MCP discovery, plan and confirmation refusal; no native call."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pcbmesh.contracts import TOOLS


async def verify(home, model, output):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "pcbmesh.mcp_server", "--home", str(home)], env=env)
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            assert {t.name for t in listed.tools} == {t["name"] for t in TOOLS}
            for t in listed.tools:
                assert t.inputSchema == next(s["inputSchema"] for s in TOOLS if s["name"] == t.name)
            planned = await session.call_tool("pcbmesh_plan", {"input_path": str(model), "output_path": str(output), "pcb_component_name": "PCB-R-PCB343",
                "chips": [{"component_name": "U1-R-CHIP", "direction": "TOP", "solder_height": 0.2, "solder_layers": 4}],
                "reuse_chip_mesh": True, "replace_pcb_mesh": True, "pad_component_names": ["PAD_CURVES"]})
            assert not planned.isError, planned.content
            data = planned.structuredContent or json.loads(planned.content[0].text)
            assert data["plan"]["reuse_chip_mesh"] and data["plan"]["replace_pcb_mesh"]
            assert data["plan"]["pad_component_names"] == ["PAD_CURVES"]
            refused = await session.call_tool("pcbmesh_run", {"plan": data["plan"], "confirmed": False})
            assert refused.isError and not output.exists()
            assert not (home / ".runtime").exists()
            return {"initialized": True, "tools": len(listed.tools), "plan_passed": True, "unconfirmed_run_refused": True, "native_execution": False}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="pcbmesh-mcp-") as temp:
        home = Path(temp); model = home / "input.hm"; model.write_bytes(b"offline plan fixture")
        print(json.dumps(asyncio.run(verify(home, model, home / "out.hm"))))
