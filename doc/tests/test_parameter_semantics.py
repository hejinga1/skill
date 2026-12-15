"""Regressions for parameter meaning and bindings; no model/source mutation."""
import unittest
import copy
import io
from contextlib import redirect_stdout
from pathlib import Path
import runpy
from unittest.mock import patch
import test_check_modeling_knowledge as optimization


class ParameterSemantics(unittest.TestCase):
    setUp = optimization.OptimizationChecks.setUp
    tearDown = optimization.OptimizationChecks.tearDown
    run_checker = optimization.OptimizationChecks.run_checker
    assert_rejected = optimization.OptimizationChecks.assert_rejected

    def test_load_value_wrong_family_is_rejected(self):
        self.data['scenario_profiles'][0]['public_parameters']['load_value']['family'] = 'mass_scaling'
        self.assert_rejected(self.data, 'load_value')

    def test_load_value_wrong_binding_is_rejected(self):
        self.data['scenario_profiles'][0]['public_parameters']['load_value']['binding'] = 'ThreeRodBendStep1::MassScale'
        self.assert_rejected(self.data, 'load_value')

    def test_density_wrong_dimension_is_rejected(self):
        family = next(row for row in self.data['parameter_families'] if row['id'] == 'density')
        family['dimensions'] = 'dimensionless'
        self.assert_rejected(self.data, 'density')

    def test_density_wrong_scope_is_rejected(self):
        family = next(row for row in self.data['parameter_families'] if row['id'] == 'density')
        family['scope'] = 'model'
        self.assert_rejected(self.data, 'density')

    def test_unsupported_backend_version_is_rejected(self):
        self.data['scenario_profiles'][0]['backend']['version'] = '0.0.0'
        self.assert_rejected(self.data, 'backend.version')
    def test_public_scope_and_dimension_are_rejected(self):
        for field, value in (('scope', 'material.<id>'), ('dimension', 'dimensionless')):
            data = copy.deepcopy(self.data)
            data['scenario_profiles'][0]['public_parameters']['mass_scale'][field] = value
            self.assert_rejected(data, 'mass_scale.' + field)

    def test_load_dimension_rule_cannot_be_fixed_or_swapped(self):
        cases = ('length', {'selector': 'load_type', 'cases': {'加载位移': 'force', '加载力': 'length'}})
        for rule in cases:
            data = copy.deepcopy(self.data)
            data['scenario_profiles'][0]['public_parameters']['load_value']['dimension'] = rule
            self.assert_rejected(data, 'load_value.dimension')

    def test_force_and_displacement_dimensions_in_all_modes(self):
        code = '''
import runpy, sys
m = runpy.run_path(sys.argv[1])
if m['resolve_dimension']('load_value', {'load_type': '加载位移'}) != 'length': raise RuntimeError('displacement')
if m['resolve_dimension']('load_value', {'load_type': '加载力'}) != 'force': raise RuntimeError('force')
try: m['resolve_dimension']('load_value', {})
except m['KnowledgeValidationError']: pass
else: raise RuntimeError('missing control mode accepted')
'''
        import os
        import subprocess
        import sys
        for mode in optimization.MODES:
            env = dict(os.environ);env.pop('PYTHONOPTIMIZE', None)
            env.update(PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
            args = [sys.executable]
            if mode == 'flag': args.append('-O')
            if mode == 'environment': env['PYTHONOPTIMIZE'] = '1'
            result = subprocess.run(args + ['-c', code, str(optimization.CHECKER)], env=env,
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_all_family_scopes_and_dimensions_have_contracts(self):
        module = runpy.run_path(str(optimization.CHECKER))
        for index, family in enumerate(self.data['parameter_families']):
            for field in ('scope', 'dimensions'):
                with self.subTest(family=family['id'], field=field):
                    data = copy.deepcopy(self.data)
                    data['parameter_families'][index][field] = 'wrong'
                    with self.assertRaisesRegex(module['KnowledgeValidationError'], family['id'] + '.' + field):
                        module['check'](data)

    def test_actual_tcl_forwarding_is_checked(self):
        module = runpy.run_path(str(optimization.CHECKER))
        batch = (optimization.ROOT / self.data['sources']['batch']['path']).resolve()
        original = Path.read_text
        def changed(path, *args, **kwargs):
            text = original(path, *args, **kwargs)
            if path.resolve() == batch:
                return text.replace('set ::ThreeRodBendStep1::LoadValue [::Batch::Get load_value',
                                    'set ::ThreeRodBendStep1::MassScale [::Batch::Get load_value')
            return text
        with patch.object(Path, 'read_text', changed):
            with self.assertRaisesRegex(module['KnowledgeValidationError'], 'sources.batch.load_value.binding'):
                module['check'](self.data)

    def test_source_package_version_mismatch_is_checked(self):
        module = runpy.run_path(str(optimization.CHECKER))
        manifest = optimization.ROOT.parent / 'CreateModel/ThreeBar/pyproject.toml'
        original = Path.read_text
        def changed(path, *args, **kwargs):
            text = original(path, *args, **kwargs)
            return text.replace('version = "0.3.3"', 'version = "0.3.4"') if path.resolve() == manifest.resolve() else text
        with patch.object(Path, 'read_text', changed):
            with self.assertRaisesRegex(module['KnowledgeValidationError'], 'backend.version'):
                module['check'](self.data)

    def test_boolean_default_cannot_masquerade_as_increment_count(self):
        self.data['scenario_profiles'][0]['public_parameters']['mass_scaling_frequency']['default'] = True
        self.assert_rejected(self.data, 'mass_scaling_frequency.default')


if __name__ == '__main__':
    unittest.main()
