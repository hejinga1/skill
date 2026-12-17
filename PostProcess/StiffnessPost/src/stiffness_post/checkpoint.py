"""Job-bound numerical checkpoints survive later export/report/cancellation failures."""
import copy
import hashlib
import json
from pathlib import Path
import uuid

from . import core
from .executor import digest
from .util import atomic_json


def has_numerical(items):
    return isinstance(items,(list,tuple)) and any(isinstance(item,dict) and item.get('success') is True
               and isinstance(item.get('stages'),dict) and item['stages'].get('numerical')=='passed' for item in items)


def save(job, items, output, summary_status='not_run', report=None, summary_sha256=None):
    output=Path(output).resolve()
    items=copy.deepcopy(items)
    for item in items:
        summary=item.get('result',{}).get('summary',{})
        if summary.get('curve_excel_file') and item.get('stages',{}).get('curve_excel') != 'passed':
            summary.update(curve_excel_file='', curve_export_status='not_run')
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
           'summary_status':summary_status,'summary_sha256':summary_sha256,'report':report or {'status':'not_run'},
           'numerical_checkpoint_validated':validated}
    # Commit the immutable result before updating the user-facing batch export.
    atomic_json(Path(job['request']['directory'])/'numerical_checkpoint.json',value)
    atomic_json(output/'batch_results.json',body)
    return value


def load(job):
    path=Path(job['request']['directory'])/'numerical_checkpoint.json'
    try:
        value=json.loads(path.read_text(encoding='utf-8'))
        output=Path(job['request']['plan']['output_dir']).resolve()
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
            or Path(value.get('results_path')).resolve()!=expected.resolve() or digest(expected)!=value.get('results_sha256')):
            return None
        body=json.loads(expected.read_text(encoding='utf-8'))
        if body.get('items')!=value.get('items') or body.get('parameters')!=job['request']['plan']['parameters'] or body.get('units')!=core.UNITS:
            return None
        actual=any(item.get('success') is True and item.get('stages',{}).get('numerical')=='passed' for item in value['items'])
        if value.get('numerical_checkpoint_validated') is not actual:
            return None
        value['results_path']=str(expected.resolve())
        return value
    except (OSError,ValueError,KeyError,TypeError):
        return None


def results(job):
    """Read a bound snapshot from the private ledger or an existing checkpoint."""
    result = job.get('result') or {}
    body = result.get('results_data')
    if isinstance(body, dict):
        encoded = json.dumps(body, ensure_ascii=False, allow_nan=False, indent=2).encode('utf-8')
        if (hashlib.sha256(encoded).hexdigest() != result.get('results_sha256')
                or result.get('job_id') != job['id']
                or result.get('plan_id') != job['request']['plan']['plan_id']
                or result.get('code_sha256') != job['request']['code_sha256']
                or result.get('numerical_checkpoint_validated') is not True):
            raise ValueError('Registered ledger snapshot binding or digest changed')
    else:
        location = result.get('results_path')
        if not location:
            raise ValueError('Registered numerical results changed or are missing')
        location = Path(location).resolve()
        if digest(location) != result.get('results_sha256'):
            raise ValueError('Registered numerical results changed or are missing')
        body = json.loads(Path(location).read_text(encoding='utf-8'))
    expected_items = json.loads(json.dumps(result.get('items', []), ensure_ascii=False, allow_nan=False))
    if (body.get('items') != expected_items
            or body.get('parameters') != job['request']['plan']['parameters']
            or body.get('units') != core.UNITS):
        raise ValueError('Registered numerical data differs from the confirmed job')
    return body


def source_manifest(job):
    body = results(job)
    media = {}
    for item in body['items']:
        media.update(item.get('media_sha256', {}))
    if any(digest(path) != expected for path, expected in media.items()):
        raise ValueError('Registered animation changed; report rebuilding is refused')
    result = job['result']
    return {'job_id': job['id'], 'path': result.get('results_path', ''),
            'sha256': result['results_sha256'], 'media_sha256': media}


def source_ready(job):
    result=job.get('result') or {}
    if result.get('cleanup_required'):
        raise ValueError('Source cleanup is unconfirmed; explicitly recover owned processes before report rebuilding')
    if result.get('intermediate_files') in {'cleanup_pending','cleanup_required'}:
        raise ValueError('Source file cleanup is unfinished; explicitly recover the source job first')
    if not has_numerical(result.get('items',[])):
        raise ValueError('No successful numerical result for report rebuilding')
    for item in result['items']:
        if item.get('success') is True:
            core.require_odb_validation(item.get('result',{}).get('odb_validation'))
    if result.get('results_data') is not None:
        results(job)
        if job['status'] in {'completed','partial','failed','cancelled','interrupted'}:
            return result
    if job['status'] in {'completed','partial'}:
        return result
    if job['status'] in {'failed','cancelled','interrupted'}:
        checked=load(job)
        if checked and checked.get('numerical_checkpoint_validated') and result.get('results_sha256')==checked['results_sha256']:
            return result
    raise ValueError('Use registered numerical results from a completed/partial job or a validated recovered checkpoint')
