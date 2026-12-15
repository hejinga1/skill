"""P2 failure status and report admission regressions."""
from pathlib import Path
from stiffness_post import worker
from stiffness_post.executor import code_digest, ExecutionError, digest
from test_api_runtime import service


def test_all_failed_is_failed_and_cannot_plan_reports(tmp_path):
    api,source,inspection,choice=service(tmp_path)
    plan=api.call('plan_analysis',{'inspection_job_id':inspection,'output_dir':str(tmp_path/'out')})['data']['plan']
    directory=tmp_path/'job';directory.mkdir();identifier='e'*24
    api.store.create(identifier,'analysis',{'directory':str(directory),'plan':plan,'code_sha256':code_digest()},api.config.dump())
    class Native:
        def __init__(self,*args):pass
        def execute(self,*args):raise ExecutionError('NATIVE_RECEIPT_FAILED','simulated all failure')
    result=worker.execute_job(api.store,api.store.get(identifier),Native,exporter=lambda *args:{},reporter=lambda *args:{'status':'failed'})
    assert result['status']=='failed' and not any(item['success'] for item in result['items'])
    api.store.finish(identifier,result)
    assert not api.call('plan_reports',{'source_job_id':identifier,'output_dir':str(tmp_path/'retry')})['success']


def test_legacy_partial_without_numerical_success_cannot_plan_reports(tmp_path):
    api,source,inspection,choice=service(tmp_path)
    directory=tmp_path/'job';directory.mkdir();identifier='e'*24
    from stiffness_post.util import atomic_json
    path=tmp_path/'results.json'
    atomic_json(path,{'items':[],'parameters':{},'units':{}})
    api.store.create(identifier,'analysis',{'directory':str(directory)},api.config.dump())
    api.store.finish(identifier,{'status':'partial','success':False,'results_path':str(path),'results_sha256':digest(path),'items':[]})
    assert not api.call('plan_reports',{'source_job_id':identifier,'output_dir':str(tmp_path/'retry')})['success']

