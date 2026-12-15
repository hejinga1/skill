"""Job-bound numerical checkpoints survive later export/report/cancellation failures."""
import copy
import json
from pathlib import Path
import uuid

from . import core
from .executor import digest
from .util import atomic_json


def has_numerical(items):
    return isinstance(items,(list,tuple)) and any(isinstance(item,dict) and item.get('success') is True
               and isinstance(item.get('stages'),dict) and item['stages'].get('numerical')=='passed' for item in items)


def save(job, items, output, summary_status='not_run', report=None):
    output=Path(output)
    items=copy.deepcopy(items)
    for item in items:
        summary=item.get('result',{}).get('summary',{})
        keys=('animation_file','reverse_animation_file')
        media=item.get('media_sha256',{})
        if any(summary.get(key) for key in keys) and (
            item.get('stages',{}).get('animation')!='passed'
            or any(not summary.get(key) or not media.get(summary[key]) for key in keys)):
            # Numerical-only snapshots must not expose uncommitted native media.
            summary.update(animation_file='',reverse_animation_file='',animation_status='not_run')
            item['media_sha256']={}
            item['stages']['animation']='not_run'
    snapshot_id=uuid.uuid4().hex
    path=output/'.checkpoints'/('batch_'+snapshot_id+'.json')
    path.parent.mkdir(exist_ok=True)
    body={'items':items,'parameters':job['request']['plan']['parameters'],'units':core.UNITS}
    atomic_json(path,body)
    validated=any(item.get('success') is True and item.get('stages',{}).get('numerical')=='passed' for item in items)
    value={'checkpoint_version':2,'snapshot_id':snapshot_id,'job_id':job['id'],'plan_id':job['request']['plan']['plan_id'],
           'code_sha256':job['request']['code_sha256'],'items':items,
           'results_path':str(path),'results_sha256':digest(path),'units':dict(core.UNITS),
           'summary_status':summary_status,'report':report or {'status':'not_run'},
           'numerical_checkpoint_validated':validated}
    # Commit the immutable result before updating the user-facing batch export.
    atomic_json(Path(job['request']['directory'])/'numerical_checkpoint.json',value)
    atomic_json(output/'batch_results.json',body)
    return value


def load(job):
    path=Path(job['request']['directory'])/'numerical_checkpoint.json'
    try:
        value=json.loads(path.read_text(encoding='utf-8'))
        output=Path(job['request']['plan']['output_dir'])
        if value.get('checkpoint_version')==1:
            expected=output/'batch_results.json'
        elif value.get('checkpoint_version')==2:
            snapshot_id=value.get('snapshot_id')
            if not isinstance(snapshot_id,str) or len(snapshot_id)!=32 or any(c not in '0123456789abcdef' for c in snapshot_id):
                return None
            expected=output/'.checkpoints'/('batch_'+snapshot_id+'.json')
        else:
            return None
        if (value.get('job_id')!=job['id']
            or value.get('plan_id')!=job['request']['plan']['plan_id']
            or value.get('code_sha256')!=job['request']['code_sha256']
            or value.get('results_path')!=str(expected) or digest(expected)!=value.get('results_sha256')):
            return None
        body=json.loads(expected.read_text(encoding='utf-8'))
        if body.get('items')!=value.get('items') or body.get('parameters')!=job['request']['plan']['parameters'] or body.get('units')!=core.UNITS:
            return None
        actual=any(item.get('success') is True and item.get('stages',{}).get('numerical')=='passed' for item in value['items'])
        if value.get('numerical_checkpoint_validated') is not actual:
            return None
        return value
    except (OSError,ValueError,KeyError,TypeError):
        return None


def source_ready(job):
    result=job.get('result') or {}
    if result.get('cleanup_required'):
        raise ValueError('Source cleanup is unconfirmed; explicitly recover owned processes before report rebuilding')
    if not has_numerical(result.get('items',[])):
        raise ValueError('No successful numerical result for report rebuilding')
    if job['status'] in {'completed','partial'}:
        return result
    if job['status'] in {'failed','cancelled','interrupted'}:
        checked=load(job)
        if checked and checked.get('numerical_checkpoint_validated') and result.get('results_sha256')==checked['results_sha256']:
            return result
    raise ValueError('Use registered numerical results from a completed/partial job or a validated recovered checkpoint')
