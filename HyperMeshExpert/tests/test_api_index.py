import hashlib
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

ALPHA_PAGE = '''<!DOCTYPE html><html><body>
<script>var leaked = "NAV_SCRIPT_MARKER";</script>
<main><article role="article" aria-labelledby="ariaid-title1">
  <h1 class="title topictitle1" id="ariaid-title1">hm_alpha </h1>
  <div class="body refbody"><p class="shortdesc">Alpha query command for entities.</p>
    <section class="section"><h2 class="title sectiontitle">Syntax</h2>
      <script>var leaked = "SCRIPT_MARKER";</script>
      <p class="p"><span class="keyword cmdname">hm_alpha</span>
        <var class="keyword varname">entity_type &lt;select_type&gt;=&lt;selection&gt;</var></p>
    </section>
    <section class="section"><h2 class="title sectiontitle">Type</h2>
      <p class="p"><span class="keyword">HyperWorks Tcl Query Command</span></p>
    </section>
    <section class="section"><h2 class="title sectiontitle">Description</h2>
      <p class="p">See <span class="keyword cmdname">hm_other</span> for related details.</p>
    </section>
  </div>
</article></main></body></html>'''

BETA_PAGE = '''<html><body><main><article>
  <h1 class="title topictitle1">hm_beta</h1>
  <div class="body refbody"><p class="shortdesc">Beta creation command.</p>
    <section class="section"><h2 class="title sectiontitle">Syntax</h2>
      <p class="p"><span class="keyword cmdname">hm_beta</span>
        <var class="keyword varname">mark_id ?option?</var></p>
    </section>
    <section class="section"><h2 class="title sectiontitle">Type</h2>
      <p class="p">HyperWorks Tcl Query Command</p>
    </section>
  </div>
</article></main></body></html>'''

NOTES_PAGE = '''<html><body><main><article>
  <h1 class="title topictitle1">hm_notes</h1>
  <div class="body refbody"><p class="shortdesc">Notes only page.</p>
    <section class="section"><h2 class="title sectiontitle">Description</h2>
      <p class="p">No signature here.</p>
    </section>
  </div>
</article></main></body></html>'''

GAMMA_PAGE = '''<html><body><main><article>
  <h1 class="title topictitle1">hm_gamma</h1>
  <div class="body refbody"><p class="shortdesc">Zero argument command.</p>
    <section class="section"><h2 class="title sectiontitle">Syntax</h2>
      <p class="p"><span class="keyword cmdname">hm_gamma</span></p>
    </section>
    <section class="section"><h2 class="title sectiontitle">Type</h2>
      <p class="p">HyperWorks Tcl Query Command</p>
    </section>
  </div>
</article></main></body></html>'''


class ApiIndexTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.help_dir = self.root / 'help'
        self.help_dir.mkdir()
        (self.help_dir / 'hm_alpha.htm').write_text(ALPHA_PAGE, encoding='utf-8')
        (self.help_dir / 'hm_beta.htm').write_text(BETA_PAGE, encoding='utf-8')
        (self.help_dir / 'hm_notes.htm').write_text(NOTES_PAGE, encoding='utf-8')
        (self.help_dir / 'hm_gamma.htm').write_text(GAMMA_PAGE, encoding='utf-8')
        (self.help_dir / 'readme.txt').write_text('ignored', encoding='utf-8')
        self.config = self.root / 'local.toml'
        self.config.write_text('''[software]
version = "2020"
help_reference_dir = "help"
[index]
path = "index/api-index.json"
''', encoding='utf-8')

    def test_build_writes_versioned_index_and_counts(self):
        result = api.build_api_index(str(self.config))
        self.assertTrue(result['success'], result)
        self.assertEqual(result['status'], 'index_built')
        self.assertEqual(result['hypermesh_version'], '2020')
        self.assertEqual(result['pages_scanned'], 4)
        self.assertEqual(result['command_pages'], 3)
        self.assertEqual(result['other_pages'], 1)
        index_path = self.root / 'index' / 'api-index.json'
        self.assertEqual(result['index_path'], str(index_path))
        payload = json.loads(index_path.read_text(encoding='utf-8'))
        self.assertEqual(payload['index_format'], 1)
        names = [entry['name'] for entry in payload['entries']]
        self.assertEqual(names, ['hm_alpha', 'hm_beta', 'hm_gamma'])
        alpha = payload['entries'][0]
        self.assertEqual(alpha['name'], 'hm_alpha')
        self.assertTrue(alpha['syntax'].startswith('hm_alpha '))
        self.assertEqual(alpha['syntax'].count('<select_type>'), 1)
        self.assertNotIn('hm_other', [entry['name'] for entry in payload['entries']])
        gamma = payload['entries'][2]
        self.assertEqual(gamma['syntax'], 'hm_gamma')
        self.assertEqual(alpha['source'], 'hm_alpha.htm')
        digest = hashlib.sha256((self.help_dir / 'hm_alpha.htm').read_bytes()).hexdigest()
        self.assertEqual(alpha['source_sha256'], digest)

    def test_script_text_is_never_indexed(self):
        api.build_api_index(str(self.config))
        result = api.search_api('SCRIPT_MARKER', str(self.config))
        self.assertEqual(result['status'], 'not_found')
        self.assertEqual(result['count'], 0)
        payload = json.loads((self.root / 'index' / 'api-index.json').read_text(encoding='utf-8'))
        self.assertNotIn('SCRIPT_MARKER', json.dumps(payload))
        self.assertNotIn('NAV_SCRIPT_MARKER', json.dumps(payload))

    def test_search_matches_name_and_text_with_provenance(self):
        api.build_api_index(str(self.config))
        by_name = api.search_api('hm_alpha', str(self.config))
        self.assertEqual(by_name['status'], 'ok')
        self.assertEqual(by_name['matches'][0]['name'], 'hm_alpha')
        self.assertEqual(by_name['matches'][0]['source'], 'hm_alpha.htm')
        self.assertEqual(len(by_name['matches'][0]['source_sha256']), 64)
        by_text = api.search_api('creation', str(self.config))
        self.assertEqual([item['name'] for item in by_text['matches']], ['hm_beta'])

    def test_exact_lookup_and_missing_command(self):
        api.build_api_index(str(self.config))
        found = api.api_command('hm_beta', str(self.config))
        self.assertEqual(found['status'], 'ok')
        self.assertEqual(found['command']['name'], 'hm_beta')
        missing = api.api_command('hm_absent', str(self.config))
        self.assertEqual(missing['status'], 'not_found')
        self.assertIsNone(missing['command'])

    def test_cached_index_avoids_rescan(self):
        api.build_api_index(str(self.config))
        for page in self.help_dir.glob('hm_*.htm'):
            page.unlink()
        result = api.search_api('hm_alpha', str(self.config))
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['matches'][0]['name'], 'hm_alpha')

    def test_index_is_invalidated_when_help_dir_changes(self):
        api.build_api_index(str(self.config))
        other = self.root / 'help2'
        other.mkdir()
        (other / 'hm_delta.htm').write_text(BETA_PAGE.replace('hm_beta', 'hm_delta'),
                                            encoding='utf-8')
        self.config.write_text(self.config.read_text().replace(
            'help_reference_dir = "help"', 'help_reference_dir = "help2"'), encoding='utf-8')
        result = api.search_api('hm_delta', str(self.config))
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['matches'][0]['name'], 'hm_delta')

    def test_missing_help_dir_reports_needs_api_docs(self):
        self.config.write_text(self.config.read_text().replace('help_reference_dir = "help"',
                              'help_reference_dir = "missing-help"'), encoding='utf-8')
        built = api.build_api_index(str(self.config))
        self.assertFalse(built['success'])
        self.assertEqual(built['status'], 'needs_api_docs')
        searched = api.search_api('hm_alpha', str(self.config))
        self.assertFalse(searched['success'])
        self.assertEqual(searched['status'], 'needs_api_docs')
        self.assertFalse(searched['native_execution_allowed'])

    def test_no_configuration_reports_needs_api_docs(self):
        with patch.dict(os.environ, {}, clear=True):
            result = api.search_api('hm_alpha')
        self.assertEqual(result['status'], 'needs_api_docs')
        self.assertFalse(result['native_execution_allowed'])

    def test_indexing_does_not_launch_native_code(self):
        with patch('subprocess.Popen', side_effect=AssertionError('native start')):
            result = api.build_api_index(str(self.config))
        self.assertTrue(result['success'])
        self.assertFalse(result['native_execution_allowed'])

    def test_network_index_path_is_rejected(self):
        text = self.config.read_text().replace('path = "index/api-index.json"',
                      'path = "https://example.invalid/index.json"')
        self.config.write_text(text, encoding='utf-8')
        with self.assertRaises(ConfigError):
            load_config(self.config)

    def test_config_with_utf8_bom_is_accepted(self):
        self.config.write_bytes(b'\xef\xbb\xbf' + self.config.read_bytes())
        config = load_config(self.config)
        self.assertEqual(config.help_reference_dir, self.help_dir)

    def test_runtime_info_reports_help_reference_dir_as_directory(self):
        info = api.runtime_info(str(self.config))
        self.assertTrue(info['capabilities']['api_search'])
        self.assertTrue(info['checks']['help_reference_dir']['exists'])
        self.assertEqual(info['checks']['help_reference_dir']['path'], str(self.help_dir))

    def test_search_api_does_not_create_state(self):
        result = api.search_api('hm_alpha', str(self.config))
        self.assertEqual(result['status'], 'ok')
        self.assertFalse((self.root / 'index').exists())

    def test_cli_build_and_search_return_json(self):
        built = subprocess.run([sys.executable, '-m', 'hypermesh_expert.cli',
                                '--config', str(self.config), 'build-api-index'],
                               capture_output=True, encoding='utf-8', timeout=20)
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertEqual(json.loads(built.stdout)['status'], 'index_built')
        searched = subprocess.run([sys.executable, '-m', 'hypermesh_expert.cli',
                                   '--config', str(self.config), 'search-api', 'alpha'],
                                  capture_output=True, encoding='utf-8', timeout=20)
        self.assertEqual(searched.returncode, 0, searched.stderr)
        payload = json.loads(searched.stdout)
        self.assertEqual(payload['matches'][0]['name'], 'hm_alpha')


if __name__ == '__main__':
    unittest.main()
