import json
from pathlib import Path
import tempfile
import unittest

from hypermesh_expert import api, jobs

HELP_PAGE = '''<html><body><main><article>
  <h1 class="title topictitle1">hm_alpha</h1>
  <div class="body refbody"><p class="shortdesc">Alpha query command.</p>
    <section class="section"><h2 class="title sectiontitle">Syntax</h2>
      <p class="p"><span class="keyword cmdname">hm_alpha</span> entity_type</p>
    </section>
    <section class="section"><h2 class="title sectiontitle">Type</h2>
      <p class="p">HyperWorks Tcl Query Command</p>
    </section>
  </div>
</article></main></body></html>'''


class JobKernelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'script.tcl').write_text('puts hello\n', encoding='utf-8')
        (self.root / 'input.dat').write_text('frozen input\n', encoding='utf-8')
        self.spec = {
            'script': {'path': 'script.tcl'},
            'inputs': ['input.dat'],
            'outputs': [{'path': 'out/result.txt', 'description': 'result'}],
            'acceptance': ['dry-run writes no native output'],
            'parameters': {'angle': 30},
        }
        self.spec_path = self.root / 'spec.json'
        self.config_path = self.root / 'local.toml'
        self.write_spec()
        self.write_config()

    def write_spec(self):
        self.spec_path.write_text(json.dumps(self.spec, ensure_ascii=False), encoding='utf-8')

    def write_config(self, mode='dry-run', help_dir=None, workspace=None):
        lines = ['[software]', 'version = "2020"']
        if help_dir is not None:
            lines.append('help_reference_dir = "' + help_dir + '"')
        lines += ['[execution]', 'mode = "' + mode + '"',
                  '[index]', 'path = "index/api.json"',
                  '[paths]', 'state_dir = "state"']
        if workspace is not None:
            lines.append('workspace_dir = "' + workspace + '"')
        self.config_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    def create(self):
        result = api.create_job(str(self.spec_path), str(self.config_path))
        self.assertTrue(result['success'], result)
        return result

    def approval(self, plan_sha, scope='dry-run', name='approval.json', **overrides):
        data = {'approval_format': 1, 'plan_sha256': plan_sha,
                'approved_by': 'host:test-operator',
                'approved_at': '2026-11-24T00:00:00+00:00', 'scope': scope}
        data.update(overrides)
        path = self.root / name
        path.write_text(json.dumps(data), encoding='utf-8')
        return str(path)

    def execute(self, job_id, approval, **kwargs):
        return api.run_job(job_id, approval_path=approval, config_path=str(self.config_path), **kwargs)

    def test_create_freezes_plan_and_ledger(self):
        created = self.create()
        job = created['job']
        self.assertEqual(job['status'], 'prepared')
        self.assertEqual(len(created['plan']['plan_sha256']), 64)
        plan_path = self.root / 'state' / 'jobs' / job['job_id'] / 'plan.json'
        self.assertTrue(plan_path.is_file())
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        self.assertEqual(plan['outputs'][0]['must_not_exist'], True)
        self.assertEqual(plan['parameters'], {'angle': 30})
        ledger = (self.root / 'state' / 'ledger.jsonl').read_text(encoding='utf-8')
        self.assertIn('job_created', ledger)

    def test_approval_is_required_and_bound(self):
        created = self.create()
        job_id = created['job']['job_id']
        no_approval = self.execute(job_id, None)
        self.assertEqual(no_approval['status'], 'approval_required')
        mismatch = self.execute(job_id, self.approval('0' * 64, name='wrong.json'))
        self.assertEqual(mismatch['status'], 'approval_plan_mismatch')
        inside = self.root / 'state' / 'jobs' / job_id / 'approval.json'
        inside.write_text(json.dumps({'approval_format': 1, 'plan_sha256':
                          created['plan']['plan_sha256'], 'approved_by': 'x',
                          'approved_at': '2026-11-24T00:00:00+00:00', 'scope': 'dry-run'}))
        untrusted = self.execute(job_id, str(inside))
        self.assertEqual(untrusted['status'], 'approval_source_untrusted')
        native = self.execute(job_id, self.approval(created['plan']['plan_sha256'], scope='native',
                                                    name='native.json'))
        self.assertEqual(native['status'], 'approval_scope_mismatch')

    def test_dry_run_completes_without_native_output(self):
        created = self.create()
        job_id = created['job']['job_id']
        result = self.execute(job_id, self.approval(created['plan']['plan_sha256']))
        self.assertTrue(result['success'], result)
        self.assertEqual(result['status'], 'completed')
        self.assertFalse(result['native_execution_allowed'])
        self.assertFalse((self.root / 'out' / 'result.txt').exists())
        receipt = self.root / 'state' / 'jobs' / job_id / 'artifacts' / 'dry-run-receipt.json'
        payload = json.loads(receipt.read_text(encoding='utf-8'))
        self.assertFalse(payload['native_run'])
        self.assertEqual(payload['plan_sha256'], created['plan']['plan_sha256'])
        again = self.execute(job_id, self.approval(created['plan']['plan_sha256']))
        self.assertEqual(again['status'], 'already_completed')

    def test_input_drift_and_output_drift_block_run(self):
        created = self.create()
        job_id = created['job']['job_id']
        approval = self.approval(created['plan']['plan_sha256'])
        (self.root / 'input.dat').write_text('changed\n', encoding='utf-8')
        drift = self.execute(job_id, approval)
        self.assertEqual(drift['status'], 'drift')
        self.assertIn('input changed:', ' '.join(drift['issues']))
        (self.root / 'input.dat').write_text('frozen input\n', encoding='utf-8')
        (self.root / 'out').mkdir()
        (self.root / 'out' / 'result.txt').write_text('appeared', encoding='utf-8')
        output_drift = self.execute(job_id, approval)
        self.assertEqual(output_drift['status'], 'drift')
        self.assertIn('declared output already exists', ' '.join(output_drift['issues']))
        self.assertEqual(api.inspect_job(job_id, str(self.config_path))['job']['status'], 'prepared')

    def test_execution_disabled_refuses_run(self):
        created = self.create()
        self.write_config(mode='disabled')
        result = self.execute(created['job']['job_id'],
                          self.approval(created['plan']['plan_sha256']))
        self.assertEqual(result['status'], 'execution_disabled')

    def test_lock_requires_explicit_break(self):
        created = self.create()
        job_id = created['job']['job_id']
        lock = self.root / 'state' / 'lock'
        lock.mkdir()
        (lock / 'owner.json').write_text(json.dumps({'job_id': job_id, 'pid': 999999}), encoding='utf-8')
        blocked = self.execute(job_id, self.approval(created['plan']['plan_sha256']))
        self.assertEqual(blocked['status'], 'locked')
        self.assertFalse(api.break_lock('stale test lock', confirm=False,
                                        config_path=str(self.config_path))['success'])
        broken = api.break_lock('inspected stale test lock', confirm=True,
                                config_path=str(self.config_path))
        self.assertTrue(broken['success'])
        self.assertEqual(broken['status'], 'lock_broken')
        done = self.execute(job_id, self.approval(created['plan']['plan_sha256']))
        self.assertEqual(done['status'], 'completed')

    def test_cancel_then_resume(self):
        created = self.create()
        job_id = created['job']['job_id']
        cancelled = api.cancel_job(job_id, str(self.config_path))
        self.assertEqual(cancelled['status'], 'cancelled')
        approval = self.approval(created['plan']['plan_sha256'])
        refused = self.execute(job_id, approval)
        self.assertEqual(refused['status'], 'resume_required')
        resumed = self.execute(job_id, approval, resume=True)
        self.assertEqual(resumed['status'], 'completed')

    def test_unknown_running_requires_resolution(self):
        created = self.create()
        job_id = created['job']['job_id']
        store = jobs.JobStore(self.root / 'state')
        job = store.load_job(job_id)
        job['status'] = 'running'
        store.save_job(job)
        approval = self.approval(created['plan']['plan_sha256'])
        unknown = self.execute(job_id, approval)
        self.assertEqual(unknown['status'], 'unknown_execution')
        self.assertFalse(api.resolve_job(job_id, 'failed', '', str(self.config_path))['success'])
        resolved = api.resolve_job(job_id, 'failed', 'worker crashed, inspected', str(self.config_path))
        self.assertTrue(resolved['success'], resolved)
        completed = self.execute(job_id, approval, resume=True)
        self.assertEqual(completed['status'], 'completed')

    def test_failed_job_resumes_with_fresh_approval(self):
        created = self.create()
        job_id = created['job']['job_id']
        approval = self.approval(created['plan']['plan_sha256'])

        def boom(*_args):
            raise RuntimeError('simulated worker failure')

        failed = jobs.run_job(job_id, approval_path=approval, config_path=str(self.config_path),
                              executor=boom)
        self.assertEqual(failed['status'], 'job_failed')
        self.assertIn('simulated worker failure', failed['error'])
        resumed = self.execute(job_id, approval, resume=True)
        self.assertEqual(resumed['status'], 'completed')

    def test_invalid_specs_are_rejected(self):
        self.spec['unknown'] = 1
        self.write_spec()
        self.assertEqual(api.create_job(str(self.spec_path), str(self.config_path))['status'],
                         'invalid_spec')
        del self.spec['unknown']
        del self.spec['acceptance']
        self.write_spec()
        self.assertEqual(api.create_job(str(self.spec_path), str(self.config_path))['status'],
                         'invalid_spec')
        self.spec['acceptance'] = ['ok']
        (self.root / 'out').mkdir()
        (self.root / 'out' / 'result.txt').write_text('existing', encoding='utf-8')
        self.write_spec()
        self.assertEqual(api.create_job(str(self.spec_path), str(self.config_path))['status'],
                         'invalid_spec')

    def test_api_commands_are_verified_against_local_help(self):
        help_dir = self.root / 'help'
        help_dir.mkdir()
        (help_dir / 'hm_alpha.htm').write_text(HELP_PAGE, encoding='utf-8')
        self.write_config(help_dir='help')
        self.assertTrue(api.build_api_index(str(self.config_path))['success'])
        self.spec['api_commands'] = ['hm_alpha']
        self.write_spec()
        created = self.create()
        plan = json.loads((self.root / 'state' / 'jobs' / created['job']['job_id'] /
                           'plan.json').read_text(encoding='utf-8'))
        self.assertEqual(plan['api_evidence'][0]['name'], 'hm_alpha')
        self.spec['api_commands'] = ['hm_missing']
        self.write_spec()
        unknown = api.create_job(str(self.spec_path), str(self.config_path))
        self.assertEqual(unknown['status'], 'unknown_api_command')
        (self.root / 'index' / 'api.json').unlink()
        self.write_config(help_dir='missing-help')
        self.spec['api_commands'] = ['hm_alpha']
        self.write_spec()
        self.assertEqual(api.create_job(str(self.spec_path), str(self.config_path))['status'],
                         'needs_api_docs')

    def test_native_mode_requires_native_approval(self):
        (self.root / 'hmbatch.exe').write_bytes(b'dummy')
        (self.root / 'workspace').mkdir()
        self.write_config(mode='native', workspace='workspace')
        created = self.create()
        self.assertTrue(created['native_execution_allowed'])
        job_id = created['job']['job_id']
        plan_sha = created['plan']['plan_sha256']
        dry = self.approval(plan_sha, scope='dry-run', name='dry-approval.json')
        self.assertEqual(self.execute(job_id, dry)['status'], 'approval_scope_mismatch')
        native_approval = self.approval(plan_sha, scope='native', name='native-approval.json')

        def fake_executor(job_dir, plan, log_path, should_cancel):
            return {'status': 'completed', 'native_run': True}

        result = jobs.run_job(job_id, approval_path=native_approval,
                              config_path=str(self.config_path), executor=fake_executor)
        self.assertEqual(result['status'], 'completed', result)
        self.assertTrue(result['native_execution_allowed'])
        self.assertEqual(result['job']['attempts'][-1]['executor'], 'native')

    def test_missing_state_dir_is_reported(self):
        self.config_path.write_text('[software]\nversion = "2020"\n[execution]\nmode = "dry-run"\n',
                                    encoding='utf-8')
        result = api.create_job(str(self.spec_path), str(self.config_path))
        self.assertEqual(result['status'], 'needs_state_dir')
        self.assertFalse((self.root / 'state').exists())


if __name__ == '__main__':
    unittest.main()

