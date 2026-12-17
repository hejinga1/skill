"""Offline stdio handshake, shared schemas, plan and refusal without confirmation."""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from screwmesh.contracts import TOOLS


async def verify(home, model=None, output=None):
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(command=sys.executable,
                                  args=["-m", "screwmesh.mcp_server", "--home", str(home)],
                                  env={"PYTHONPATH": str(root / "src"), "PYTHONDONTWRITEBYTECODE": "1"})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            assert {t.name for t in listed.tools} == {t["name"] for t in TOOLS}
            for tool in listed.tools:
                expected = next(t for t in TOOLS if t["name"] == tool.name)
                assert tool.inputSchema == expected["inputSchema"]
            runtime = await session.call_tool("screwmesh_runtime_info", {})
            assert not runtime.isError
            payload = runtime.structuredContent or json.loads(runtime.content[0].text)
            if model:
                planned = await session.call_tool("screwmesh_plan", {"input_path": str(model),
                    "screw_component_names": ["SCREW_A"], "output_path": str(output)})
                planned_payload = planned.structuredContent or json.loads(planned.content[0].text)
                if not planned.isError:
                    assert "plan" in planned_payload and planned_payload["plan"]["plan_id"]
                else:
                    assert not planned_payload.get("success")
                plan = planned_payload.get("plan", {})
                refused = await session.call_tool("screwmesh_run", {"plan": plan, "confirmed": False})
                assert refused.isError
                assert not Path(output).exists()
            return {"initialized": True, "mcp_tools": len(listed.tools), "runtime_status": payload["status"],
                    "native_execution": False}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(verify(Path(__file__).resolve().parents[1]))))
