"""Offline source-tree MCP handshake; never launch HyperMesh or SimLab."""
import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if (ROOT / "src").is_dir():
    sys.path.insert(0, str(ROOT / "src"))

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tet_mesh_opt.contracts import TOOLS


async def verify(home):
    # MCP deliberately filters the inherited environment: pass source/temp paths
    # explicitly instead of relying on the parent process's PYTHONPATH.
    scratch = tempfile.gettempdir()
    params = StdioServerParameters(
        command=sys.executable,
        args=["-B", "-m", "tet_mesh_opt.mcp_server", "--home", str(home)],
        env={"PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1",
             "TEMP": scratch, "TMP": scratch, "TMPDIR": scratch},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            expected = {tool["name"]: tool for tool in TOOLS}
            assert {tool.name for tool in listed.tools} == set(expected)
            for tool in listed.tools:
                assert tool.inputSchema == expected[tool.name]["inputSchema"]
            result = await session.call_tool("tet_mesh_runtime_info", {})
            assert not result.isError
            payload = result.structuredContent or json.loads(result.content[0].text)
            assert payload["schema_version"] == "1.0"
            assert "simlab_path" in payload["software"]
            assert payload["scope"] == "mesh_only"
            assert payload["input_formats"] == [".hm", ".stp", ".step"]
            assert payload["output_mode"] == "hm_in_place_or_stp_mesh"
            assert payload["gui_allowed"] is False
            assert payload["default_refine_corners"] is False
            assert payload["default_auto_optimize"] is True
            assert payload["output_contract"] == "single_hm"
            assert payload["license_check"] is False
            return {"mcp_tools": len(listed.tools), "initialized": True,
                    "runtime_info": payload["status"], "schema_version": payload["schema_version"],
                    "native_execution": False}


def main():
    # Explicit placement also works when Windows' default TEMP is not writable.
    with tempfile.TemporaryDirectory(prefix=".mcp-verification-", dir=ROOT) as folder:
        previous = tempfile.tempdir
        try:
            tempfile.tempdir = folder
            print(json.dumps(asyncio.run(verify(Path(folder) / "home"))))
        finally:
            tempfile.tempdir = previous


if __name__ == "__main__":
    main()
