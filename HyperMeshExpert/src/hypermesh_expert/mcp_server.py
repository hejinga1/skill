"""stdio MCP surface over the shared offline/native API.

The MCP layer only registers tools; it never fabricates a native approval.
Native execution still requires an approval file created outside the job
directory by a trusted human/host, bound to the frozen plan SHA.
"""
from __future__ import annotations

import argparse
import functools
import inspect
import os
import sys

from . import api

MCP_INSTALL_HINT = ("MCP support requires the optional 'mcp' package; "
                    "install with: pip install 'hypermesh-expert[mcp]'")


def _runtime_info(config_path=None):
    return api.runtime_info(config_path)


def _search_api(query: str, config_path=None):
    return api.search_api(query, config_path)


def _api_command(name: str, config_path=None):
    return api.api_command(name, config_path)


def _create_job(spec_path: str, config_path=None):
    return api.create_job(spec_path, config_path)


def _run_job(job_id: str, approval_path: str, resume: bool = False, config_path=None):
    return api.run_job(job_id, approval_path=approval_path, resume=resume,
                       config_path=config_path)


def _inspect_job(job_id: str, config_path=None):
    return api.inspect_job(job_id, config_path)


def _cancel_job(job_id: str, config_path=None):
    return api.cancel_job(job_id, config_path)


_TOOL_FUNCTIONS = {
    'hmexpert_runtime_info': _runtime_info,
    'hmexpert_search_api': _search_api,
    'hmexpert_api_command': _api_command,
    'hmexpert_create_job': _create_job,
    'hmexpert_run_job': _run_job,
    'hmexpert_inspect_job': _inspect_job,
    'hmexpert_cancel_job': _cancel_job,
}

_TOOL_DESCRIPTIONS = {
    'hmexpert_runtime_info': "Report declared paths, execution mode and capabilities; no HyperMesh launch.",
    'hmexpert_search_api': "Search the local versioned help index; documentation signatures only.",
    'hmexpert_api_command': "Return one documented command signature and source provenance.",
    'hmexpert_create_job': "Freeze a job plan from a spec JSON; does not execute anything.",
    'hmexpert_run_job': "Run a frozen job only with an external plan-bound approval file; never generate approvals.",
    'hmexpert_inspect_job': "Read job state, ledger and log tail.",
    'hmexpert_cancel_job': "Request cancellation of a running job owned by this tool.",
}

MCP_TOOL_NAMES = tuple(_TOOL_FUNCTIONS)


def _bind_config(function, config_path):
    """Hide the host-supplied config_path from the MCP tool schema."""
    signature = inspect.signature(function)
    parameters = list(signature.parameters.values())[:-1]

    @functools.wraps(function)
    def bound(*args, **kwargs):
        return function(*args, config_path=config_path, **kwargs)

    bound.__signature__ = signature.replace(parameters=parameters)
    return bound


def toolset(config_path=None):
    return {name: _bind_config(function, config_path)
            for name, function in _TOOL_FUNCTIONS.items()}


def build_server(config_path=None):
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError(MCP_INSTALL_HINT) from exc
    server = FastMCP('HyperMeshExpert')
    for name, function in toolset(config_path).items():
        server.tool(name=name, description=_TOOL_DESCRIPTIONS[name])(function)
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(prog='hypermesh-expert-mcp')
    parser.add_argument('--config', default=os.environ.get('HYPERMESH_EXPERT_CONFIG'),
                        help='Private TOML configuration used by every tool call')
    args = parser.parse_args(argv)
    try:
        server = build_server(args.config)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    server.run(transport='stdio')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
