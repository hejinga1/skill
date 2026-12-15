import importlib.util
import inspect
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from hypermesh_expert import api, mcp_server


class McpContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'script.tcl').write_text('puts hello\n', encoding='utf-8')
        self.config_path = self.root / 'local.toml'
        self.write_config()
        self.spec_path = self.root / 'spec.json'
        self.spec_path.write_text(json.dumps({
            'script': {'path': 'script.tcl'},
            'outputs': [{'path': 'out/report.txt', 'description': 'report'}],
            'acceptance': ['report exists'],
            'parameters': {'purpose': 'mcp contract'},
        }), encoding='utf-8')

    def write_config(self, mode='dry-run'):
        self.config_path.write_text(
            '[software]\nversion = "2020"\n'
            '[execution]\nmode = "' + mode + '"\n'
            '[paths]\nstate_dir = "state"\nworkspace_dir = "workspace"\n',
            encoding='utf-8')

    def test_registry_exposes_lifecycle_and_hides_host_recovery(self):
        self.assertEqual(mcp_server.MCP_TOOL_NAMES, (
            'hmexpert_runtime_info', 'hmexpert_search_api', 'hmexpert_api_command',
            'hmexpert_create_job', 'hmexpert_run_job', 'hmexpert_inspect_job',
            'hmexpert_cancel_job'))
        self.assertNotIn('hmexpert_resolve_job', mcp_server.MCP_TOOL_NAMES)
        self.assertNotIn('hmexpert_break_lock', mcp_server.MCP_TOOL_NAMES)

    def test_tool_schemas_do_not_expose_config_path(self):
        tools = mcp_server.toolset(str(self.config_path))
        for name, function in tools.items():
            params = inspect.signature(function).parameters
            self.assertNotIn('config_path', params, name)

        run_params = inspect.signature(tools['hmexpert_run_job']).parameters
        self.assertEqual(list(run_params), ['job_id', 'approval_path', 'resume'])
        self.assertIs(run_params['approval_path'].default, inspect.Parameter.empty)
        self.assertIs(run_params['resume'].default, False)

    def test_runtime_info_tool_uses_bound_config(self):
        self.write_config(mode='disabled')
        result = mcp_server.toolset(str(self.config_path))['hmexpert_runtime_info']()
        self.assertTrue(result['success'], result)
        self.assertEqual(result['execution_mode'], 'disabled')
        self.assertFalse(result['native_execution_allowed'])

    def test_run_job_never_creates_or_assumes_approval(self):
        created = api.create_job(str(self.spec_path), str(self.config_path))
        self.assertTrue(created['success'], created)
        job_id = created['job']['job_id']
        approval = self.root / 'missing-approval.json'
        result = mcp_server.toolset(str(self.config_path))['hmexpert_run_job'](job_id, str(approval))
        self.assertFalse(result['success'], result)
        self.assertEqual(result['status'], 'approval_required')
        self.assertFalse(approval.exists())

    def test_build_server_reports_missing_optional_dependency(self):
        with mock.patch.dict(sys.modules, {'mcp': None}):
            with self.assertRaises(RuntimeError) as caught:
                mcp_server.build_server(str(self.config_path))
        self.assertIn('optional', str(caught.exception))

    def test_build_server_when_mcp_is_installed(self):
        if importlib.util.find_spec('mcp') is None:
            self.skipTest('optional mcp package is not installed')
        server = mcp_server.build_server(str(self.config_path))
        tools = {tool.name: tool for tool in server._tool_manager.list_tools()}
        self.assertEqual(tuple(tools), mcp_server.MCP_TOOL_NAMES)
        for name, tool in tools.items():
            properties = tool.parameters.get('properties', {})
            self.assertNotIn('config_path', properties, name)
        run_required = tools['hmexpert_run_job'].parameters.get('required')
        self.assertEqual(sorted(run_required), ['approval_path', 'job_id'])
        self.assertEqual(sorted(tools['hmexpert_run_job'].parameters['properties']),
                         ['approval_path', 'job_id', 'resume'])


if __name__ == '__main__':
    unittest.main()
