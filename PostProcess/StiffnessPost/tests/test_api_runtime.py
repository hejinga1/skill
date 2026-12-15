"""Offline API/worker checks; native process execution is replaced explicitly."""
from pathlib import Path
from unittest.mock import patch
import sys

import pytest
from stiffness_post.api import API
from stiffness_post.executor import code_digest, digest
from stiffness_post.worker import execute_job


def service(tmp_path):
    config = tmp_path / 'config.toml'
    config.write_text('[software]\nabaqus_executable="' + sys.executable.replace('\\','/') + '"\n[storage]\nruntime_directory="' + str(tmp_path/'runtime').replace('\\','/') + '"\n')
    api = API(config)
    source = tmp_path / 'model.odb'; source.write_bytes(b'offline ODB')
    inputs = api._inputs([str(source)])
    selection = {'step_name':'Step-1','force_ref':'assembly:REF-LOADROD','displacement_ref':'assembly:REF-LOADROD',
                 'force_region':'Node RP.1','displacement_region':'Node RP.1'}
    inventory = {'sets':[{'ref':'assembly:REF-LOADROD','name':'REF-LOADROD','node_count':1}],
        'steps':[{'name':'Step-1','regions':[{'name':'Node RP.1','outputs':['RF3','CF3','U3']}]}], 'proposed_selection':selection}
    identifier = 'a'*24
    directory = tmp_path/'inspection'; directory.mkdir()
    api.store.create(identifier,'inspect',{'directory':str(directory),'parameters':{'node_set':'REF-LOADROD','displacement_node_set':'','step_name':'',
        'cutoff_frequency_khz':3.0,'fit_start_force_n':20.0,'fit_end_force_n':140.0}},api.config.dump())
    api.store.finish(identifier,{'status':'completed','success':True,'items':[{**inputs[0],'success':True,'inspection':inventory}]})
    return api, source, identifier, selection


def test_plan_confirmation_source_binding_and_no_process(tmp_path):
    api, source, inspected, selection = service(tmp_path)
    planned = api.call('plan_analysis',{'inspection_job_id':inspected,'output_dir':str(tmp_path/'out')})
    assert planned['success']
    with patch('stiffness_post.api.subprocess.Popen') as spawn:
        refused = api.call('run_analysis',{'plan':planned['data']['plan']})
        assert not refused['success'] and 'confirmation' in refused['error']['message']
        source.write_bytes(b'changed')
        refused = api.call('run_analysis',{'plan':planned['data']['plan'],'confirmed':True})
    spawn.assert_not_called()
    assert not (tmp_path/'out').exists()


def test_ambiguous_selections_cannot_be_planned(tmp_path):
    api, source, inspected, selection = service(tmp_path)
    job = api.store.get(inspected)
    job['result']['items'][0]['inspection']['proposed_selection'] = None
    api.store.finish(inspected,job['result'])
    assert not api.call('plan_analysis',{'inspection_job_id':inspected,'output_dir':str(tmp_path/'out')})['success']
    assert api.call('plan_analysis',{'inspection_job_id':inspected,'output_dir':str(tmp_path/'out'),'selections':[selection]})['success']


def test_numeric_results_survive_animation_failure(tmp_path):
    api, source, inspected, selection = service(tmp_path)
    plan = api.call('plan_analysis',{'inspection_job_id':inspected,'output_dir':str(tmp_path/'out')})['data']['plan']
    directory = tmp_path/'job'; directory.mkdir()
    identifier = 'b'*24
    request = {'plan':plan,'directory':str(directory),'code_sha256':code_digest()}
    api.store.create(identifier,'analysis',request,api.config.dump())
    class Native:
        def __init__(self,*args): pass
        def execute(self,action,input_path,source_sha,params,choice,folder,job_id):
            return {'success':True,'summary':{'stiffness':18,'signed_stiffness':18,'intercept':0,'r_squared':1,
                'animation_status':'failed','animation_error':'simulation only'}, 'history_data':[(0,0,0,0,False),(1,1,18,18,True)]}
    result = execute_job(api.store, api.store.get(identifier), Native,
        exporter=lambda *args:{'excel':'passed','csv':'passed','curves':'passed'},
        reporter=lambda *args:{'status':'failed','error':'no animation'})
    assert result['status']=='partial'
    assert result['items'][0]['success'] and result['items'][0]['stages']['numerical']=='passed'
    assert Path(result['results_path']).is_file()
    api.store.finish(identifier,result)
    reports = api.call('plan_reports',{'source_job_id':identifier,'output_dir':str(tmp_path/'report_retry')})
    assert reports['success']
