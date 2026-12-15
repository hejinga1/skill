"""Normal Python CLI/MCP never import Abaqus or open Office during discovery."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


def cli(*args):
    env=os.environ.copy();env['PYTHONPATH']=str(Path(__file__).parents[1]/'src')
    return subprocess.run([sys.executable,'-m','stiffness_post.cli',*args],env=env,capture_output=True,text=True,timeout=20)


def test_cli_discovery_and_unconfirmed_execution(tmp_path):
    result=cli('--config',str(tmp_path/'missing.toml'),'runtime-info')
    assert result.returncode==0 and json.loads(result.stdout)['status']=='needs_configuration'
    assert len(json.loads(cli('tools').stdout)['data']['tools'])==11
    path=tmp_path/'plan.json';path.write_text('{}')
    refused=cli('run','--plan',str(path))
    assert refused.returncode!=0 and 'confirmation' in json.loads(refused.stdout)['error']['message']


def test_mcp_standard_tools_and_configuration_response(tmp_path):
    pytest.importorskip('mcp')
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from stiffness_post.contracts import TOOLS
    async def verify():
        params=StdioServerParameters(command=sys.executable,args=['-m','stiffness_post.mcp_server','--config',str(tmp_path/'missing.toml')],
            env={'PYTHONPATH':str(Path(__file__).parents[1]/'src'),'PYTHONDONTWRITEBYTECODE':'1'})
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize(); listed=await session.list_tools()
                assert {tool.name for tool in listed.tools}=={tool['name'] for tool in TOOLS}
                response=await session.call_tool('stiffness_runtime_info',{})
                value=response.structuredContent or json.loads(response.content[0].text)
                assert value['schema_version']=='1.0' and value['data']['native_verified'] is False
                refused=await session.call_tool('stiffness_run_analysis',{'plan':{},'confirmed':False})
                assert refused.isError
    asyncio.run(verify())
