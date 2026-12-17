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

DISTRIBUTION = 'hypermesh-expert'
MODULE = 'hypermesh_expert'
EXPECTED_TOOLS = (
    'hmexpert_runtime_info', 'hmexpert_search_api', 'hmexpert_api_command',
    'hmexpert_create_job', 'hmexpert_run_job', 'hmexpert_inspect_job',
    'hmexpert_cancel_job',
)


async def probe(version, home):
    package = importlib.import_module(MODULE)
    if package.__version__ != version or importlib.metadata.version(DISTRIBUTION) != version:
        raise ValueError('Installed package/metadata version differs from the built version')
    if not Path(package.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
        raise ValueError('Probe imported a package outside the installation environment')

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    config = home / 'disabled.toml'
    config.write_text(
        '[software]\nversion = "2020"\n'
        '[execution]\nmode = "disabled"\n'
        '[paths]\nstate_dir = ""\nworkspace_dir = ""\n', encoding='utf-8')
    env = os.environ.copy()
    for key in list(env):
        if key.startswith('HYPERMESH_EXPERT_'):
            env.pop(key)
    env.pop('PYTHONPATH', None)
    parameters = StdioServerParameters(
        command=sys.executable,
        args=['-I', '-m', MODULE + '.mcp_server', '--config', str(config)],
        env=env, cwd=str(home))
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer,
                                 read_timeout_seconds=timedelta(seconds=30)) as session:
            await session.initialize()
            listed = (await session.list_tools()).tools
            names = tuple(tool.name for tool in listed)
            if names != EXPECTED_TOOLS:
                raise ValueError('Installed MCP tool names differ from the shipped contract')
            for tool in listed:
                if tool.inputSchema.get('type') != 'object':
                    raise ValueError('Installed MCP input schema is not an object')
                properties = tool.inputSchema.get('properties', {})
                if 'config_path' in properties:
                    raise ValueError('Installed MCP exposes the host config path')
            result = await session.call_tool('hmexpert_runtime_info', {})
            if result.isError:
                raise ValueError('Installed read-only MCP probe failed')
            data = result.structuredContent
            if data is None:
                data = json.loads(''.join(block.text for block in result.content
                                          if hasattr(block, 'text')))
            if not isinstance(data, dict) or data.get('success') is not True:
                raise ValueError('Installed runtime-info probe failed')
            if data.get('native_execution_allowed') is not False:
                raise ValueError('Installed CI probe must remain native-disabled')

    return {'distribution': DISTRIBUTION, 'version': version, 'mcp_tools': len(listed),
            'native_execution': False, 'status': 'installed_probe_passed'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--distribution', required=True, choices={DISTRIBUTION})
    parser.add_argument('--version', required=True)
    args = parser.parse_args(argv)
    for key in list(os.environ):
        if key.startswith('HYPERMESH_EXPERT_'):
            os.environ.pop(key)
    os.environ.pop('HYPERMESH_BATCH_EXE', None)
    with tempfile.TemporaryDirectory(prefix='hypermesh-expert-probe-') as directory:
        result = asyncio.run(probe(args.version, Path(directory)))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
