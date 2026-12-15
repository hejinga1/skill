import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent


class ProtocolTests(unittest.TestCase):
    def test_real_stdio_initialize_and_list_tools(self):
        async def check():
            config = StdioServerParameters(command=sys.executable, args=[str(ROOT/'scripts/bootstrap.py'),'mcp'])
            async with stdio_client(config) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    result = await session.initialize()
                    tools = await session.list_tools()
                    self.assertEqual(len(tools.tools),8)
                    self.assertEqual(result.serverInfo.name,'cloud-desktop-simulation')
        asyncio.run(check())

    def test_worker_requires_explicit_execution_flag(self):
        from cloud_sim.cli import main, init_state
        with tempfile.TemporaryDirectory() as temp:
            state=Path(temp)/'state';init_state(state)
            config=Path(temp)/'cloud.toml'
            config.write_text('state_dir='+json.dumps(str(state))+'\nthreebar_config="missing.toml"\n')
            # Missing runtime is rejected and never causes a native process start.
            self.assertEqual(main(['--config',str(config),'worker']),1)


if __name__=='__main__':unittest.main()
