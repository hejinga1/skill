import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from hypermesh_expert import api
from hypermesh_expert.config import ConfigError, load_config


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ('hmbatch.exe', 'index.htm', 'sample.hm'):
            (self.root / name).write_text('fixture', encoding='utf-8')
        self.config = self.root / 'local.toml'
        self.config.write_text('''[software]
version = "2020"
hmbatch_path = "hmbatch.exe"
help_index = "index.htm"
[execution]
mode = "disabled"
[samples]
test_hm = "sample.hm"
''', encoding='utf-8')

    def test_paths_only_do_not_claim_native_readiness(self):
        before = (self.root / 'sample.hm').read_bytes()
        with patch('subprocess.Popen', side_effect=AssertionError('native start')):
            result = api.runtime_info(str(self.config))
        self.assertTrue(result['success'])
        self.assertEqual(result['status'], 'configuration_present')
        self.assertFalse(result['native_execution_allowed'])
        self.assertEqual(result['license_status'], 'not_checked')
        self.assertEqual(result['actual_version'], None)
        self.assertFalse(result['capabilities']['execute_script'])
        self.assertEqual((self.root / 'sample.hm').read_bytes(), before)
        self.assertFalse((self.root / 'jobs').exists())

    def test_relative_paths_are_based_on_config_not_cwd(self):
        config = load_config(self.config)
        self.assertEqual(config.hmbatch_path, self.root / 'hmbatch.exe')

    def test_local_file_uri_is_accepted(self):
        text = self.config.read_text().replace('help_index = "index.htm"',
                    'help_index = "' + (self.root / 'index.htm').as_uri() + '"')
        self.config.write_text(text, encoding='utf-8')
        self.assertEqual(load_config(self.config).help_index, self.root / 'index.htm')

    def test_remote_uri_and_native_enable_are_rejected(self):
        original = self.config.read_text()
        for text in (original.replace('"index.htm"', '"https://example.invalid/help"'),
                     original.replace('"disabled"', '"isolated"'),
                     original.replace('"2020"', '"2025"')):
            self.config.write_text(text, encoding='utf-8')
            with self.assertRaises(ConfigError): load_config(self.config)

    def test_missing_configuration_is_not_a_successful_native_run(self):
        with patch.dict(os.environ, {}, clear=True):
            result = api.runtime_info()
        self.assertEqual(result['status'], 'needs_configuration')
        self.assertFalse(result['native_execution_allowed'])

    def test_unknown_config_fields_are_rejected(self):
        self.config.write_text(self.config.read_text() + '\nunknown_field = "value"\n')
        with self.assertRaises(ConfigError): load_config(self.config)

    def test_empty_or_directory_launcher_does_not_pass_path_check(self):
        launcher = self.root / 'hmbatch.exe'
        launcher.write_bytes(b'')
        self.assertEqual(api.runtime_info(str(self.config))['status'], 'needs_configuration')
        launcher.unlink(); launcher.mkdir()
        self.assertEqual(api.runtime_info(str(self.config))['status'], 'needs_configuration')

    def test_cli_invalid_mode_fails_with_no_native_permission(self):
        self.config.write_text(self.config.read_text().replace('"disabled"', '"isolated"'))
        result = subprocess.run([sys.executable, '-m', 'hypermesh_expert.cli',
                                 '--config', str(self.config), 'runtime-info'],
                                capture_output=True, encoding='utf-8', timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertEqual(json.loads(result.stderr)['status'], 'invalid_configuration')

    def test_unimplemented_execution_command_is_not_available(self):
        result = subprocess.run([sys.executable, '-m', 'hypermesh_expert.cli', 'execute-script'],
                                capture_output=True, encoding='utf-8', timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('"success": true', result.stdout)

    def test_cli_returns_json_without_launching_hypermesh(self):
        result = subprocess.run([sys.executable, '-m', 'hypermesh_expert.cli',
                                 '--config', str(self.config), 'runtime-info'],
                                capture_output=True, encoding='utf-8', timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload['native_execution_allowed'])
        self.assertEqual(result.stderr, '')


if __name__ == '__main__':
    unittest.main()
