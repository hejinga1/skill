import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from hypermesh_expert import native
from hypermesh_expert.config import Config, load_config
from hypermesh_expert.plan import plan_from_spec


class NativeExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = self.root / 'workspace'
        self.workspace.mkdir()
        (self.root / 'hmbatch.exe').write_bytes(b'dummy')
        (self.root / 'model.hm').write_bytes(b'model')
        self.config_path = self.root / 'local.toml'
        self.config_path.write_text(
            '[software]\nversion = "2020"\nhmbatch_path = "hmbatch.exe"\n'
            '[execution]\nmode = "native"\ncpu_percent = 70\n'
            '[paths]\nstate_dir = "state"\nworkspace_dir = "workspace"\n', encoding='utf-8')
        self.config = load_config(self.config_path)
        self.spec = {
            'script': {'text': 'puts "inventory"\n'},
            'inputs': ['model.hm'],
            'outputs': [{'path': 'workspace/report.txt', 'description': 'inventory report'}],
            'acceptance': ['report file exists'],
            'parameters': {'purpose': 'inventory'},
        }
        self.plan = plan_from_spec(self.spec, self.root, '2020')
        self.job_dir = self.root / 'job'
        self.job_dir.mkdir()
        self.log_path = self.job_dir / 'log.txt'

    def runner_writing(self, returncode=0, cancelled=False, cpu=True):
        def runner(argv, cwd, env, stdout_path, stderr_path, should_cancel, cpu_percent):
            Path(stdout_path).write_text('stdout\n', encoding='utf-8')
            Path(stderr_path).write_text('stderr\n', encoding='utf-8')
            if returncode == 0 and not cancelled:
                output = Path(env['HMEXPERT_OUTPUT_0'])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(b'report\n')
            return {'returncode': returncode, 'cancelled': cancelled,
                    'cpu_limit_enforced': cpu}
        return runner

    def execute(self, plan=None, runner=None):
        return native.native_executor(self.job_dir, plan or self.plan, self.log_path,
                                      lambda: False, config=self.config, runner=runner)

    def test_native_run_records_receipt_and_outputs(self):
        seen = {}

        def runner(argv, cwd, env, stdout_path, stderr_path, should_cancel, cpu_percent):
            seen.update(argv=argv, cwd=cwd, env=dict(env), cpu=cpu_percent)
            return self.runner_writing(cpu=True)(argv, cwd, env, stdout_path, stderr_path,
                                                 should_cancel, cpu_percent)

        result = self.execute(runner=runner)
        self.assertEqual(result['status'], 'completed')
        self.assertTrue(result['native_run'])
        self.assertEqual(seen['cpu'], 70)
        self.assertEqual(Path(seen['cwd']), self.workspace.resolve())
        self.assertEqual(seen['env']['HMEXPERT_INPUT_0'], str(self.root / 'model.hm'))
        self.assertEqual(seen['env']['HMEXPERT_OUTPUT_0'], str(self.workspace / 'report.txt'))
        self.assertEqual(seen['env']['HMEXPERT_PLAN_SHA256'], self.plan['plan_sha256'])
        self.assertIn('-tcl', seen['argv'])
        self.assertIn(str(self.root / 'model.hm'), seen['argv'])
        self.assertTrue((self.job_dir / 'frozen-script.tcl').is_file())
        receipt = json.loads((self.job_dir / 'artifacts' / 'native-receipt.json')
                             .read_text(encoding='utf-8'))
        self.assertTrue(receipt['native_run'])
        self.assertEqual(receipt['returncode'], 0)
        self.assertTrue(receipt['cpu_limit_enforced'])
        self.assertEqual(receipt['outputs'][0]['sha256'],
                         hashlib.sha256(b'report\n').hexdigest())

    def test_nonzero_exit_fails(self):
        with self.assertRaises(native.NativeError):
            self.execute(runner=self.runner_writing(returncode=3))
        self.assertIn('failed', self.log_path.read_text(encoding='utf-8'))

    def test_missing_output_fails(self):
        def runner(argv, cwd, env, stdout_path, stderr_path, should_cancel, cpu_percent):
            return {'returncode': 0, 'cancelled': False, 'cpu_limit_enforced': False}

        with self.assertRaises(native.NativeError):
            self.execute(runner=runner)

    def test_cancel_returns_cancelled_receipt(self):
        result = self.execute(runner=self.runner_writing(returncode=0, cancelled=True))
        self.assertEqual(result['status'], 'cancelled')
        receipt = json.loads((self.job_dir / 'artifacts' / 'native-receipt.json')
                             .read_text(encoding='utf-8'))
        self.assertTrue(receipt['cancelled'])

    def test_cpu_not_enforced_is_recorded(self):
        result = self.execute(runner=self.runner_writing(cpu=False))
        self.assertFalse(result['cpu_limit_enforced'])
        self.assertIn('not enforced', self.log_path.read_text(encoding='utf-8'))

    def test_output_outside_workspace_is_rejected(self):
        spec = dict(self.spec)
        spec['outputs'] = [{'path': 'outside.txt'}]
        plan = plan_from_spec(spec, self.root, '2020')
        with self.assertRaises(native.NativeError):
            self.execute(plan=plan, runner=self.runner_writing())

    def test_non_tcl_script_is_rejected(self):
        (self.root / 'script.py').write_text('print(1)\n', encoding='utf-8')
        spec = dict(self.spec)
        spec['script'] = {'path': 'script.py'}
        plan = plan_from_spec(spec, self.root, '2020')
        with self.assertRaises(native.NativeError):
            self.execute(plan=plan, runner=self.runner_writing())

    def test_missing_hmbatch_or_workspace_is_rejected(self):
        config = Config(execution_mode='native', workspace_dir=self.workspace)
        with self.assertRaises(native.NativeError):
            native.native_executor(self.job_dir, self.plan, self.log_path,
                                   lambda: False, config=config, runner=self.runner_writing())
        config = Config(execution_mode='native', hmbatch_path=self.root / 'hmbatch.exe')
        with self.assertRaises(native.NativeError):
            native.native_executor(self.job_dir, self.plan, self.log_path,
                                   lambda: False, config=config, runner=self.runner_writing())

    def test_pre_cancel_does_not_launch(self):
        launched = []

        def runner(*_args):
            launched.append(True)
            return {'returncode': 0, 'cancelled': False, 'cpu_limit_enforced': False}

        result = native.native_executor(self.job_dir, self.plan, self.log_path,
                                        lambda: True, config=self.config, runner=runner)
        self.assertEqual(result['status'], 'cancelled')
        self.assertEqual(launched, [])

    def test_non_native_mode_is_rejected(self):
        config = Config(execution_mode='dry-run', hmbatch_path=self.root / 'hmbatch.exe',
                        workspace_dir=self.workspace)
        with self.assertRaises(native.NativeError):
            native.native_executor(self.job_dir, self.plan, self.log_path,
                                   lambda: False, config=config, runner=self.runner_writing())

    def test_cpu_percent_validation(self):
        self.config_path.write_text(self.config_path.read_text().replace('cpu_percent = 70',
                                                                        'cpu_percent = 101'),
                                    encoding='utf-8')
        with self.assertRaises(ValueError):
            load_config(self.config_path)


if __name__ == '__main__':
    unittest.main()
