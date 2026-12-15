"""P1 interruption/confirmation regressions; never clean real processes."""
import copy
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from stiffness_post import checkpoint, worker
from stiffness_post.executor import code_digest, ExecutionError
from stiffness_post.util import atomic_json
from test_api_runtime import service


def analysis_job(tmp_path):
    api, source, inspection, choice = service(tmp_path)
    plan = api.call('plan_analysis', {'inspection_job_id': inspection,
        'output_dir': str(tmp_path/'out')})['data']['plan']
    directory = tmp_path/'job'; directory.mkdir()
    identifier = 'f'*24
    api.store.create(identifier, 'analysis', {'directory': str(directory),
        'plan': plan, 'code_sha256': code_digest()}, api.config.dump())
    return api, api.store.get(identifier), Path(plan['output_dir'])


def numerical_items():
    return [{'success': True, 'filename': 'model', 'media_sha256': {},
        'stages': {'numerical': 'passed', 'animation': 'not_run'},
        'result': {'summary': {'stiffness': 18}, 'history_data': [[0, 0, 0, 0, False]]}}]


@pytest.mark.parametrize('state', ['failed', 'dead_worker', 'expired_startup'])
def test_new_job_never_recovers_old_job_without_confirmation(tmp_path, state):
    api, job, output = analysis_job(tmp_path)
    output.mkdir()
    saved = checkpoint.save(job, numerical_items(), output)
    if state == 'failed':
        api.store.finish(job['id'], {**saved, 'status': 'failed', 'success': False,
            'cleanup_required': True})
    elif state == 'dead_worker':
        api.store.set_owner(job['id'], 123, 'old-birth')
    with patch.object(worker, 'recover') as recover, \
         patch.object(worker, 'process_identity', return_value=None), \
         patch.object(worker, 'startup_expired', return_value=(state == 'expired_startup')):
        with pytest.raises(ExecutionError, match=job['id']) as blocked:
            worker.reap(api.store, 'new-job')
        assert blocked.value.code == 'RECOVERY_REQUIRED'
        recover.assert_not_called()
    old = api.store.get(job['id'])
    assert old['result']['cleanup_required'] is True
    assert old['result']['items'][0]['stages']['numerical'] == 'passed'
    with patch.object(worker, 'recover') as recover:
        assert not api.call('recover_job', {'job_id': job['id']})['success']
        recover.assert_not_called()
        assert api.call('recover_job', {'job_id': job['id'], 'confirmed': True})['success']
        recover.assert_called_once_with(job['request']['directory'])
        worker.reap(api.store, 'new-job')
        assert recover.call_count == 1


@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('failure', ['snapshot', 'manifest', 'publication'])
def test_checkpoint_write_failure_preserves_committed_generation(tmp_path, failure, legacy):
    api, job, output = analysis_job(tmp_path)
    output.mkdir()
    items = numerical_items()
    previous = checkpoint.save(job, items, output)
    if legacy:
        previous = {**previous, 'checkpoint_version': 1,
                    'results_path': str(output/'batch_results.json')}
        previous.pop('snapshot_id')
        atomic_json(Path(job['request']['directory'])/'numerical_checkpoint.json', previous)
    assert checkpoint.load(job) is not None
    original_data = Path(previous['results_path']).read_bytes()
    changed = copy.deepcopy(items)
    changed[0]['stages']['animation'] = 'failed'

    def interrupt(path, value):
        path = Path(path)
        if ((failure == 'snapshot' and path.parent.name == '.checkpoints') or
            (failure == 'manifest' and path.name == 'numerical_checkpoint.json') or
            (failure == 'publication' and path == output/'batch_results.json')):
            raise OSError('simulated write interruption')
        atomic_json(path, value)

    with patch.object(checkpoint, 'atomic_json', side_effect=interrupt):
        with pytest.raises(OSError):
            checkpoint.save(job, changed, output)
    loaded = checkpoint.load(job)
    assert loaded is not None
    expected = changed if failure == 'publication' else items
    assert loaded['items'] == expected
    assert Path(previous['results_path']).read_bytes() == original_data
    api.store.finish(job['id'], {**loaded, 'status': 'failed', 'success': False})
    assert api.call('plan_reports', {'source_job_id': job['id'],
        'output_dir': str(tmp_path/'retry')})['success']


@pytest.mark.parametrize('error', [OSError, KeyboardInterrupt])
def test_failed_atomic_manifest_replace_keeps_previous_checkpoint(tmp_path, error):
    api, job, output = analysis_job(tmp_path)
    output.mkdir()
    items = numerical_items()
    previous = checkpoint.save(job, items, output)
    changed = copy.deepcopy(items)
    changed[0]['stages']['animation'] = 'failed'
    original_replace = os.replace

    def interrupt(source, destination):
        if Path(destination).name == 'numerical_checkpoint.json':
            raise error('simulated replacement interruption')
        return original_replace(source, destination)

    with patch('stiffness_post.util.os.replace', side_effect=interrupt):
        with pytest.raises(error):
            checkpoint.save(job, changed, output)
    loaded = checkpoint.load(job)
    assert loaded['items'] == items
    assert loaded['results_path'] == previous['results_path']
    assert not list(Path(job['request']['directory']).glob('*.tmp'))


@pytest.mark.parametrize('change', ['result', 'job', 'plan', 'code', 'path', 'snapshot'])
def test_checkpoint_corruption_or_binding_change_is_rejected(tmp_path, change):
    api, job, output = analysis_job(tmp_path)
    output.mkdir()
    saved = checkpoint.save(job, numerical_items(), output)
    manifest = Path(job['request']['directory'])/'numerical_checkpoint.json'
    if change == 'result':
        Path(saved['results_path']).write_text('{}', encoding='utf-8')
    elif change == 'snapshot':
        saved['snapshot_id'] = '../outside'
        atomic_json(manifest, saved)
    else:
        key = {'job': 'job_id', 'plan': 'plan_id', 'code': 'code_sha256',
               'path': 'results_path'}[change]
        saved[key] = 'changed'
        atomic_json(manifest, saved)
    assert checkpoint.load(job) is None


def test_worker_blocks_before_native_launch_or_output_creation(tmp_path):
    api, old, output = analysis_job(tmp_path)
    api.store.finish(old['id'], {'status': 'failed', 'success': False,
                                'cleanup_required': True})
    directory = tmp_path/'new-job'; directory.mkdir()
    identifier = 'e'*24
    api.store.create(identifier, 'analysis', {**old['request'], 'directory': str(directory)},
                     api.config.dump())
    with patch.object(worker, 'NativeExecutor') as native, patch.object(worker, 'recover') as recover:
        with pytest.raises(ExecutionError) as blocked:
            worker.execute_job(api.store, api.store.get(identifier), native,
                               exporter=lambda *args: {}, reporter=lambda *args: {})
        assert blocked.value.code == 'RECOVERY_REQUIRED'
        native.assert_not_called()
        recover.assert_not_called()
    assert not output.exists()

