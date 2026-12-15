"""Regression for optimization-independent knowledge checks; no CAE or source edits."""
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import runpy
import tempfile


ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / 'check_modeling_knowledge.py'
KNOWLEDGE = ROOT / 'MODELING_KNOWLEDGE.json'
MODES = ('normal', 'flag', 'environment')
CHILD = """
import json, runpy, sys
from pathlib import Path
from unittest.mock import patch
data = json.loads(sys.stdin.read())
loads = json.loads
catalog_text = Path(sys.argv[1]).with_name('MODELING_KNOWLEDGE.json').read_text(encoding='utf-8')
def injected(text, *args, **kwargs):
    return data if text == catalog_text else loads(text, *args, **kwargs)
with patch('json.loads', side_effect=injected):
    runpy.run_path(sys.argv[1], run_name='__main__')
"""


class OptimizationChecks(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(KNOWLEDGE.read_text(encoding='utf-8'))
        self.original_sha = hashlib.sha256(KNOWLEDGE.read_bytes()).hexdigest()
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temp.cleanup)
        fixture = Path(self.temp.name)
        (fixture / 'model.inp').write_text('''*ELEMENT, TYPE=C3D8R, ELSET=A
1,1,2,3,4,5,6,7,8
*SOLID SECTION, ELSET=A, MATERIAL=M
*MATERIAL, NAME=M
*DENSITY
1,
*ELASTIC
1,0.3
*PLASTIC
1,0
*DAMAGE INITIATION, CRITERION=DUCTILE
1,0,1
*DAMAGE EVOLUTION, TYPE=ENERGY
1,
*RIGID BODY, REF NODE=R, ELSET=A
*TIE, NAME=T, ADJUST=NO
s1,s2
*CONTACT PROPERTY ASSIGNMENT
s1,s2,C
*SURFACE INTERACTION, NAME=C
*COHESIVE BEHAVIOR
*DAMAGE INITIATION, CRITERION=MAXS
1,1,1
*DAMAGE EVOLUTION, TYPE=ENERGY
1,
*SURFACE INTERACTION, NAME=F
*FRICTION
0.1,
*AMPLITUDE, NAME=curve
0,0,1,1
*DYNAMIC, EXPLICIT
,1
*VARIABLE MASS SCALING, DT=0.01, FREQUENCY=1
*OUTPUT, FIELD
*NODE OUTPUT
U
*OUTPUT, HISTORY
*NODE OUTPUT, NSET=R
U,RF
''', encoding='utf-8')
        self.provenance = runpy.run_path(str(ROOT / 'reference_provenance.py'))
        self.manifest = self.provenance['build_manifest'](fixture)
        self.manifest_path = fixture / 'manifest.json'
        self.manifest_path.write_text(json.dumps(self.manifest), encoding='utf-8')
        source = self.data['sources']['reference_inps']
        source.update(path=str(fixture), file_count=1, manifest=str(self.manifest_path))
        bindings = {}
        for record in self.manifest['evidence']:
            for ref in record['knowledge_refs']: bindings.setdefault(ref, []).append(record['id'])
        self.data['reference_bindings'] = bindings

    def tearDown(self):
        self.assertEqual(hashlib.sha256(KNOWLEDGE.read_bytes()).hexdigest(), self.original_sha)

    def run_checker(self, mode, data):
        env = dict(os.environ)
        env.pop('PYTHONOPTIMIZE', None)
        env.update(PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
        command = [sys.executable]
        if mode == 'flag':
            command.append('-O')
        elif mode == 'environment':
            env['PYTHONOPTIMIZE'] = '1'
        command += ['-c', CHILD, str(CHECKER)]
        return subprocess.run(command, input=json.dumps(data, ensure_ascii=False),
                              capture_output=True, encoding='utf-8', env=env, timeout=15)

    def assert_rejected(self, data, field):
        for mode in MODES:
            with self.subTest(mode=mode, field=field):
                result = self.run_checker(mode, data)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn('PASS:', result.stdout + result.stderr)
                self.assertIn('FAIL:', result.stderr)
                self.assertIn(field, result.stderr)
                self.assertNotIn('Traceback', result.stderr)

    def test_valid_knowledge_passes_in_all_modes(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                result = self.run_checker(mode, self.data)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('PASS:', result.stdout)
                self.assertEqual(result.stderr, '')

    def test_execution_policy_is_never_skipped(self):
        self.data['execution_allowed'] = True
        self.assert_rejected(self.data, 'execution_allowed')

    def test_universal_example_policy_is_never_skipped(self):
        self.data['learning_policy']['example_values_are_universal_defaults'] = True
        self.assert_rejected(self.data, 'example_values_are_universal_defaults')

    def test_existing_rule_failures_are_consistent(self):
        cases = []
        bad = copy.deepcopy(self.data)
        bad['operations'][0]['independent_tool_available'] = True
        cases.append((bad, 'independent_tool_available'))
        bad = copy.deepcopy(self.data)
        bad['operations'][0]['requires'] = ['output']
        cases.append((bad, 'requires'))
        bad = copy.deepcopy(self.data)
        bad['scenario_profiles'][0]['public_parameters']['load_value']['default'] = 7
        cases.append((bad, 'public_parameters'))
        bad = copy.deepcopy(self.data)
        bad['scenario_profiles'][0]['export_validator']['solver_ready'] = True
        cases.append((bad, 'solver_ready'))
        for data, field in cases:
            self.assert_rejected(data, field)

    def test_missing_required_field_has_clear_failure(self):
        del self.data['execution_allowed']
        self.assert_rejected(self.data, 'execution_allowed')

    def test_checker_contains_no_assert_statements(self):
        tree = ast.parse(CHECKER.read_text(encoding='utf-8'))
        self.assertFalse(any(isinstance(node, ast.Assert) for node in ast.walk(tree)))


if __name__ == '__main__':
    unittest.main()
