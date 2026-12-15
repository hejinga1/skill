"""Report P1: terminal errors must not remove registered validated numerical results."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest
from stiffness_post import worker
from stiffness_post.executor import code_digest
from stiffness_post.reporting import ReportAbort
from test_api_runtime import service


class Native:
    def __init__(self,*args):pass
    def execute(self,*args):
        return {'success':True,'summary':{'stiffness':18,'signed_stiffness':18,'intercept':0,'r_squared':1,
            'fit_time_start':1.0,'fit_time_end':8.0,'fit_start_force_n':20,'fit_end_force_n':140,'animation_status':'failed'},
            'history_data':[(0,0,0,0,False),(1,1,18,18,True)]}


@pytest.mark.parametrize('code',['PROCESS_CLEANUP_FAILED','CANCELLED'])
def test_report_abort_keeps_numerical_registry_and_rebuild_after_recovery(tmp_path, code):
    api,source,inspection,choice=service(tmp_path)
    plan=api.call('plan_analysis',{'inspection_job_id':inspection,'output_dir':str(tmp_path/'out')})['data']['plan']
    directory=tmp_path/'job';directory.mkdir();identifier='c'*24
    api.store.create(identifier,'analysis',{'plan':plan,'directory':str(directory),'code_sha256':code_digest()},api.config.dump())
    original=worker.execute_job
    def abort(*args):raise ReportAbort(code,'simulated report abort')
    fake=lambda store,job:original(store,job,Native,exporter=lambda *args:{'csv':'passed','excel':'passed','curves':'passed'},reporter=abort)
    with patch.object(worker,'execute_job',fake),patch.object(sys,'argv',['worker','--runtime',api.config.runtime_directory,'--job-id',identifier]):
        worker.main()
    saved=api.store.get(identifier)['result']
    assert saved['status']==('cancelled' if code=='CANCELLED' else 'failed')
    assert saved['items'][0]['stages']['numerical']=='passed'
    assert Path(saved['results_path']).is_file() and saved['results_sha256']
    assert saved['numerical_checkpoint_validated'] is True
    if code=='PROCESS_CLEANUP_FAILED':
        assert not api.call('plan_reports',{'source_job_id':identifier,'output_dir':str(tmp_path/'retry')})['success']
        with patch.object(worker,'recover',side_effect=RuntimeError('cleanup still unconfirmed')):
            blocked=api.call('recover_job',{'job_id':identifier,'confirmed':True})
        assert not blocked['success'] and api.store.get(identifier)['result']['cleanup_required'] is True
        with patch.object(worker,'recover') as recover:
            assert not api.call('recover_job',{'job_id':identifier})['success']
            recover.assert_not_called()
            recovered=api.call('recover_job',{'job_id':identifier,'confirmed':True})
        assert recovered['success']
    planned=api.call('plan_reports',{'source_job_id':identifier,'output_dir':str(tmp_path/'retry')})
    assert planned['success']
    # Original P2 remains: all-numerical-failed partial/report policy is not changed by this fix.


def test_no_valid_checkpoint_cannot_grant_failed_report_rebuild(tmp_path):
    api,source,inspection,choice=service(tmp_path)
    identifier='d'*24
    directory=tmp_path/'failed';directory.mkdir()
    api.store.create(identifier,'analysis',{'directory':str(directory)},api.config.dump())
    api.store.finish(identifier,{'status':'failed','success':False,'results_path':str(tmp_path/'unverified.json')})
    assert not api.call('plan_reports',{'source_job_id':identifier,'output_dir':str(tmp_path/'retry')})['success']
