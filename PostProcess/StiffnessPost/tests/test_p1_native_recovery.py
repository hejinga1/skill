"""P1 native interruption receipts and numerical-only report recovery."""
import copy
import json
from pathlib import Path
import sys
from unittest.mock import Mock, patch

import pytest
from stiffness_post import checkpoint, executor, worker
from stiffness_post.exports import export_item
from test_p1_durability import analysis_job


def receipt(request):
    value = {key: request[key] for key in ('job_id', 'input_sha256', 'algorithm_sha256')}
    value.update(success=True, summary={'stiffness':18, 'signed_stiffness':18, 'intercept':0,
        'r_squared':1, 'fit_time_start':1, 'fit_time_end':8, 'fit_start_force_n':20,
        'fit_end_force_n':140, 'animation_status':'success',
        'animation_file':'unregistered.avi', 'reverse_animation_file':'unregistered-back.avi'},
        history_data=[[0,0,0,0,False],[1,1,18,18,True]])
    return value


def interrupted_runner(code, mutate=lambda value: value):
    class Runner:
        def __init__(self, directory, *args): self.folder = Path(directory).parent
        def run(self, *args, **kwargs):
            request = json.loads((self.folder/'request.json').read_text(encoding='utf-8'))
            value = mutate(receipt(request))
            (self.folder/'numeric.json').write_text(json.dumps(value), encoding='utf-8')
            raise executor.ExecutionError(code, 'simulated after native numerical receipt')
    return Runner


def finish_worker(api, job, native_factory=executor.NativeExecutor):
    exporter = Mock(return_value={'csv':'passed','excel':'passed','curves':'passed'})
    reporter = Mock(return_value={'status':'failed'})
    original = worker.execute_job
    def execute(store, value):
        return original(store, value, native_factory, exporter, reporter)
    with patch.object(worker, 'execute_job', execute), patch.object(sys, 'argv',
        ['worker','--runtime',api.config.runtime_directory,'--job-id',job['id']]):
        worker.main()
    return api.store.get(job['id'])['result'], exporter, reporter


@pytest.mark.parametrize('code', ['CANCELLED', 'TIMEOUT', 'PROCESS_CLEANUP_FAILED'])
def test_native_error_keeps_numeric_result_and_stops_all_later_stages(tmp_path, code):
    api, job, output = analysis_job(tmp_path)
    with patch.object(executor, 'ProcessRunner', interrupted_runner(code)):
        result, exporter, reporter = finish_worker(api, job)
    assert result['status'] == ('cancelled' if code == 'CANCELLED' else 'failed')
    assert result['error_code'] == code and result['success'] is False
    assert result['cleanup_required'] is (code == 'PROCESS_CLEANUP_FAILED')
    assert result['items'][0]['stages']['numerical'] == 'passed'
    assert result['numerical_checkpoint_validated'] is True
    assert Path(result['results_path']).is_file()
    assert checkpoint.load(job) is not None
    assert result['items'][0]['result']['summary'].get('animation_file', '') == ''
    exporter.assert_not_called(); reporter.assert_not_called()
    if code == 'PROCESS_CLEANUP_FAILED':
        assert not api.call('plan_reports', {'source_job_id':job['id'],
            'output_dir':str(tmp_path/'reports')})['success']
        with patch.object(worker, 'recover') as recover:
            assert api.call('recover_job', {'job_id':job['id'], 'confirmed':True})['success']
            recover.assert_called_once()
    plan = api.call('plan_reports', {'source_job_id':job['id'],
        'output_dir':str(tmp_path/'reports')})['data']['plan']
    directory = tmp_path/'reports-job'; directory.mkdir(); identifier = 'e'*24
    api.store.create(identifier, 'reports', {'directory':str(directory), 'plan':plan,
        'code_sha256':executor.code_digest()}, api.config.dump())
    rebuilt = worker.execute_job(api.store, api.store.get(identifier), exporter=export_item,
                                 reporter=lambda *args:{'status':'failed'})
    assert rebuilt['status'] == 'partial'
    assert rebuilt['items'][0]['stages']['csv'] == 'passed'
    assert rebuilt['items'][0]['stages']['excel'] == 'passed'
    assert (Path(plan['output_dir'])/'001_model/history.csv').is_file()


def test_first_checkpoint_interruption_can_rebuild_numerical_exports(tmp_path):
    api, job, output = analysis_job(tmp_path)
    original_save = checkpoint.save
    class Native:
        def __init__(self, *args): pass
        def execute(self, action, source, sha, params, selection, folder, job_id):
            folder = Path(folder); folder.mkdir()
            result = receipt({'job_id':job_id, 'input_sha256':sha, 'algorithm_sha256':'fixture'})
            for key, name in [('animation_file','front.avi'),('reverse_animation_file','back.avi')]:
                path = folder/name; path.write_bytes(b'RIFF\x04\x00\x00\x00AVI ')
                result['summary'][key] = str(path)
            return result
    def interrupt(*args, **kwargs):
        original_save(*args, **kwargs)
        raise executor.ExecutionError('CANCELLED', 'simulated after first checkpoint commit')
    with patch.object(checkpoint, 'save', interrupt):
        saved, exporter, reporter = finish_worker(api, job, Native)
    assert saved['items'][0]['stages']['numerical'] == 'passed'
    assert not saved['items'][0]['result']['summary'].get('animation_file')
    assert not saved['items'][0]['result']['summary'].get('reverse_animation_file')
    assert saved['items'][0]['media_sha256'] == {}
    exporter.assert_not_called(); reporter.assert_not_called()
    plan = api.call('plan_reports', {'source_job_id':job['id'],
        'output_dir':str(tmp_path/'reports')})['data']['plan']
    directory = tmp_path/'reports-job'; directory.mkdir(); identifier = 'e'*24
    api.store.create(identifier, 'reports', {'directory':str(directory), 'plan':plan,
        'code_sha256':executor.code_digest()}, api.config.dump())
    result = worker.execute_job(api.store, api.store.get(identifier), exporter=export_item,
                                reporter=lambda *args:{'status':'failed'})
    assert result['items'][0]['stages']['csv'] == 'passed'
    assert result['items'][0]['stages']['excel'] == 'passed'
    assert result['items'][0]['stages']['curves'] == 'passed'


def test_checkpoint_detaches_unregistered_media_without_changing_live_result(tmp_path):
    api, job, output = analysis_job(tmp_path); output.mkdir()
    value = receipt({'job_id':job['id'], 'input_sha256':'input', 'algorithm_sha256':'algorithm'})
    items = [{'success':True, 'result':value, 'stages':{'numerical':'passed','animation':'not_run'},
              'media_sha256':{}}]
    before = copy.deepcopy(items)
    saved = checkpoint.save(job, items, output)
    assert items == before
    assert not saved['items'][0]['result']['summary'].get('animation_file')
    items[0]['stages']['animation'] = 'passed'
    items[0]['media_sha256'] = {value['summary'][key]:'registered-sha'
        for key in ('animation_file','reverse_animation_file')}
    registered = checkpoint.save(job, items, output)
    assert registered['items'] == items
    assert checkpoint.load(job)['items'] == items


@pytest.mark.parametrize('code', ['CANCELLED', 'TIMEOUT', 'PROCESS_CLEANUP_FAILED'])
@pytest.mark.parametrize('invalid', ['job_id', 'input_sha256', 'algorithm_sha256', 'success',
    'summary', 'history', 'nonfinite', 'fit', 'nonobject'])
def test_invalid_native_receipt_never_attached_to_error(tmp_path, code, invalid):
    api, job, output = analysis_job(tmp_path)
    params = job['request']['plan']['parameters']
    def corrupt(value):
        if invalid in {'job_id','input_sha256','algorithm_sha256'}: value[invalid] = 'wrong'
        elif invalid == 'success': value['success'] = False
        elif invalid == 'summary': value['summary'] = None
        elif invalid == 'history': value['history_data'] = [[0,0,0]]
        elif invalid == 'nonfinite': value['summary']['stiffness'] = float('nan')
        elif invalid == 'fit': value['summary']['fit_end_force_n'] = 999
        elif invalid == 'nonobject': return []
        return value
    with patch.object(executor, 'ProcessRunner', interrupted_runner(code, corrupt)):
        with pytest.raises(executor.ExecutionError) as error:
            executor.NativeExecutor(api.config, Path(job['request']['directory'])).execute(
                'analysis', tmp_path/'model.odb', 'expected-input', params, {}, tmp_path/'native', job['id'])
    assert error.value.code == code
    assert not hasattr(error.value, 'numerical_result')
    assert checkpoint.load(job) is None


@pytest.mark.parametrize('code', ['CANCELLED', 'TIMEOUT', 'PROCESS_CLEANUP_FAILED'])
def test_inspection_error_never_uses_numerical_recovery(tmp_path, code):
    api, job, output = analysis_job(tmp_path)
    with patch.object(executor, 'ProcessRunner', interrupted_runner(code)):
        with pytest.raises(executor.ExecutionError) as error:
            executor.NativeExecutor(api.config, Path(job['request']['directory'])).execute(
                'inspect', tmp_path/'model.odb', 'expected-input', job['request']['plan']['parameters'],
                None, tmp_path/'native', job['id'])
    assert error.value.code == code
    assert not hasattr(error.value, 'numerical_result')


@pytest.mark.parametrize('code', ['CANCELLED', 'TIMEOUT', 'PROCESS_CLEANUP_FAILED'])
def test_checkpoint_write_failure_does_not_hide_native_cleanup_requirement(tmp_path, code):
    api, job, output = analysis_job(tmp_path)
    with patch.object(executor, 'ProcessRunner', interrupted_runner(code)), \
         patch.object(checkpoint, 'save', side_effect=OSError('simulated disk failure')):
        saved, exporter, reporter = finish_worker(api, job)
    assert saved['error_code'] == code
    assert saved['cleanup_required'] is (code == 'PROCESS_CLEANUP_FAILED')
    assert saved['status'] == ('cancelled' if code == 'CANCELLED' else 'failed')
    exporter.assert_not_called(); reporter.assert_not_called()


