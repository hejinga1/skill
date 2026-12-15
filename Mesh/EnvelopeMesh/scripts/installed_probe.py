"""Run with an installed wheel's Python -I; only discovery/read-only calls."""
from __future__ import annotations
import argparse
import asyncio
from datetime import timedelta
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

PROJECTS = {
    'geom-clean': ('geom_clean',10), 'tet-mesh-opt': ('tet_mesh_opt',12),
    'envelopemesh-bridge': ('envelopemesh',10), 'threebar-assistant': ('threebar',7),
    'hpcbridge': ('hpcbridge',17), 'stiffness-post': ('stiffness_post',11),
}


async def session_probe(module, home, config, expected, readonly):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    args = ['-I','-m',module+'.mcp_server']
    if module in {'envelopemesh','tet_mesh_opt'}:
        args += ['--home',str(home),'--config',str(config)]
    elif module!='threebar':
        args += ['--config',str(config)]
    env = os.environ.copy(); env.pop('PYTHONPATH',None)
    env['THREEBAR_CONFIG'] = str(config)
    parameters = StdioServerParameters(command=sys.executable,args=args,env=env,cwd=str(home))
    async with stdio_client(parameters) as (reader,writer):
        async with ClientSession(reader,writer,read_timeout_seconds=timedelta(seconds=30)) as session:
            await session.initialize()
            listed = (await session.list_tools()).tools
            if {tool.name for tool in listed}!=set(expected):
                raise ValueError('Installed MCP tool names differ from the shipped contract')
            for tool in listed:
                if tool.inputSchema.get('type')!='object':
                    raise ValueError('Installed MCP input schema is not an object')
                schema = expected[tool.name]
                if schema is not None and (set(tool.inputSchema.get('required',[]))!=set(schema.get('required',[]))
                    or not set(schema.get('properties',{}))<=set(tool.inputSchema.get('properties',{}))):
                    raise ValueError('Installed MCP required fields differ from the contract')
            result = await session.call_tool(readonly,{})
            if result.isError:
                raise ValueError('Installed read-only MCP probe failed')
            data = result.structuredContent
            if data is None:
                data = json.loads(''.join(block.text for block in result.content if hasattr(block,'text')))
            if not isinstance(data,dict) or data.get('success') is False:
                raise ValueError('Installed read-only MCP result is invalid or failed')
    return len(listed)


async def probe(distribution, version, home):
    module, count = PROJECTS[distribution]
    package = importlib.import_module(module)
    if package.__version__!=version or importlib.metadata.version(distribution)!=version:
        raise ValueError('Installed package/metadata version differs from the built version')
    if not Path(package.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
        raise ValueError('Probe imported a package outside the installation environment')
    config = home/'empty.toml';config.write_text('',encoding='utf-8')
    if module=='geom_clean':
        from geom_clean.config import Config
        from geom_clean.mcp_client import McpServices, EXPECTED_TOOLS
        with patch('geom_clean.config.Path.home',return_value=home/'user'):
            loaded = Config.load()
        if loaded.project_root!=(home/'user'/'.geom-clean'):
            raise ValueError('Installed defaults depend on the source/install directory')
        loaded = loaded.model_copy(update={'project_root':home,'staging_dir':str(home/'runtime')})
        async with McpServices(loaded,caller_id='ci-probe',workspace_root=home/'workspace') as services:
            if set(services.sessions)!=set(EXPECTED_TOOLS):
                raise ValueError('Installed geometry service set is incomplete')
            found = 0
            for client in services.sessions.values():
                found += len((await client.list_tools()).tools)
    else:
        if module=='threebar':
            names = ('describe_flow','check_dependencies','plan_handoff','prepare_case','inspect_case','classify_step','execute_case')
            expected = {name:None for name in names}; readonly='describe_flow'
        else:
            tools = importlib.import_module(module+'.contracts').TOOLS
            expected = {tool['name']:tool['inputSchema'] for tool in tools}
            readonly = {'tet_mesh_opt':'tet_mesh_runtime_info','envelopemesh':'envelopemesh_runtime_info',
                        'hpcbridge':'hpc_runtime_info','stiffness_post':'stiffness_runtime_info'}[module]
        found = await session_probe(module,home,config,expected,readonly)
    if found!=count:
        raise ValueError('Installed MCP tool count is incomplete')
    return {'distribution':distribution,'version':version,'mcp_tools':found,
            'native_execution':False,'status':'installed_probe_passed'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--distribution',required=True,choices=PROJECTS)
    parser.add_argument('--version',required=True)
    args = parser.parse_args(argv)
    for key in list(os.environ):
        if key.startswith(('GEOM_CLEAN_','TET_MESH_OPT_','ENVELOPEMESH_','THREEBAR_','HPCBRIDGE_','STIFFNESS_POST_')):
            os.environ.pop(key)
    os.environ.pop('HYPERMESH_BATCH_EXE',None)
    with tempfile.TemporaryDirectory(prefix='cae-installed-probe-') as directory:
        result = asyncio.run(probe(args.distribution,args.version,Path(directory)))
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':
    main()
