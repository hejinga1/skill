"""Persistent workers preserve numerical/Excel/media/report states separately."""
import argparse
import json
from pathlib import Path
import shutil
import os

from .config import Config
from .avi import verify_avi
from . import core, checkpoint
from .executor import NativeExecutor, ExecutionError, code_digest, digest
from .store import Store, startup_expired, terminal_receipt
from .util import atomic_json, file_lock, process_identity, terminate_owned


def recover(directory):
    for manifest in Path(directory).rglob('process.json'):
        record = json.loads(manifest.read_text(encoding='utf-8'))
        if not record.get('identity') and process_identity(record['pid']):
            raise ExecutionError('PROCESS_CLEANUP_FAILED', 'Unrecorded live process needs manual cleanup')
        terminate_owned(record['pid'], record.get('identity'))
    from .reporting import recover_office
    recover_office(directory)


def reap(store, current):
    for job in store.all():
        if job['id'] == current:
            continue
        pending = (job['result'] or {}).get('cleanup_required')
        dead = job['status'] in {'queued','running'} and (
            (job['owner_pid'] and process_identity(job['owner_pid']) != job['owner_identity']) or
            (not job['owner_pid'] and startup_expired(job)))
        if dead:
            receipt = terminal_receipt(job)
            if receipt is not None:
                store.finish(job['id'], receipt)
                if not receipt.get('cleanup_required'):
                    continue
                pending = True
        if not pending and not dead:
            continue
        if dead and not pending:
            result = {**(job['result'] or checkpoint.load(job) or {}),
                      'success': False, 'status': 'interrupted', 'job_id': job['id'],
                      'cleanup_required': True,
                      'error': 'Worker exited; explicitly recover owned processes before new native work'}
            atomic_json(Path(job['request']['directory'])/'result.json',result)
            store.finish(job['id'], result)
        raise ExecutionError('RECOVERY_REQUIRED',
            'Job %s requires explicit recover_job confirmation before new native work' % job['id'])


def execute_job(store, job, native_factory=NativeExecutor, exporter=None, reporter=None):
    config = Config(**job['config'])
    request = job['request']
    directory = Path(request['directory'])
    def cancelled():
        return bool(store.get(job['id'])['cancel'])
    def version():
        if code_digest() != request['code_sha256']:
            raise ExecutionError('CODE_CHANGED', 'Code changed after submission')
        if cancelled():
            raise ExecutionError('CANCELLED', 'Cancelled before accepting the next stage')
    version()
    with file_lock(Path(config.runtime_directory) / 'native.lock', config.timeout_seconds, cancelled):
        reap(store, job['id'])
        version()
        if job['operation'] == 'inspect':
            items = []
            for index, item in enumerate(request['inputs'], 1):
                version()
                try:
                    if digest(item['path']) != item['sha256']:
                        raise ValueError('Input changed before inspection')
                    value = native_factory(config, directory, cancelled).execute('inspect', item['path'], item['sha256'], request['parameters'], None,
                        directory / ('inspect_%03d' % index), job['id'])
                    if digest(item['path']) != item['sha256']:
                        raise ValueError('Input changed during inspection')
                    items.append({**item, 'success': True, 'inspection': value['inspection']})
                except Exception as exc:
                    if getattr(exc, 'code', None) in {'CANCELLED','PROCESS_CLEANUP_FAILED','CODE_CHANGED'}:
                        raise
                    items.append({**item, 'success': False, 'error': str(exc)})
            return {'job_id': job['id'], 'status': 'completed' if all(item['success'] for item in items) else 'failed',
                    'success': all(item['success'] for item in items), 'items': items, 'parameters': request['parameters']}
        plan = request['plan']
        if exporter is None:
            from .exports import export_item, export_summary
            exporter = export_item
        if reporter is None:
            from .reporting import generate_report
            reporter = generate_report
        output = Path(plan['output_dir'])
        output.mkdir(exist_ok=False)
        atomic_json(directory / 'progress.json', {'stage': 'snapshot' if plan['kind']=='analysis' else 'reports'})
        items = []
        if plan['kind'] == 'analysis':
            for index, (item, selection) in enumerate(zip(plan['inputs'], plan['selections']), 1):
                version()
                folder = output / ('%03d_' % index + Path(item['path']).stem)
                folder.mkdir()
                item_result = None
                native_error = None
                try:
                    frozen_folder = directory / 'inputs' / ('input_%03d' % index)
                    frozen_folder.mkdir(parents=True)
                    frozen = frozen_folder / Path(item['path']).name
                    shutil.copy2(item['path'], frozen)
                    if digest(frozen) != item['sha256'] or digest(item['path']) != item['sha256']:
                        raise ValueError('Input changed while freezing')
                    atomic_json(directory / 'progress.json', {'stage': 'numerical_and_animation', 'item': index})
                    native_folder = directory / ('analysis_%03d' % index)
                    try:
                        result = native_factory(config, directory, cancelled).execute('analysis', frozen, item['sha256'], plan['parameters'], selection, native_folder, job['id'])
                    except ExecutionError as exc:
                        result = getattr(exc, 'numerical_result', None)
                        if result is None:
                            raise
                        native_error = exc
                    core.normalize(result, plan['parameters'])
                    result['summary']['odb_name'] = Path(item['path']).name
                    stages = {'numerical': 'passed', 'animation': 'not_run'}
                    item_result = {'success': True, 'filename': Path(item['path']).stem, 'result': result,
                                   'media_sha256': {}, 'input_sha256': item['sha256'], 'stages': stages, 'order': index}
                    items.append(item_result)
                    if native_error:
                        stages['animation'] = 'failed'
                        try:
                            checkpoint.save(job,items,output)
                        except BaseException as save_error:
                            raise native_error from save_error
                        raise native_error
                    checkpoint.save(job,items,output)
                    try:
                        if result['summary'].get('animation_status') != 'success':
                            raise ValueError(result['summary'].get('animation_error') or 'Animation did not complete')
                        for key in ('animation_file','reverse_animation_file'):
                            media = Path(result['summary'].get(key, '')).resolve()
                            if not media.is_file() or media.suffix.lower() != '.avi' or not media.stat().st_size or not media.is_relative_to(native_folder.resolve()):
                                raise ValueError('Animation path is not a verified native artifact')
                            verify_avi(media.read_bytes())
                            published = folder / media.name
                            shutil.copy2(media, published)
                            result['summary'][key] = str(published)
                        stages['animation'] = 'passed'
                    except Exception as animation_error:
                        stages['animation'] = 'failed'
                        result['summary']['animation_error'] = str(animation_error)
                        result['summary']['animation_status'] = 'failed'
                        result['summary']['animation_file'] = ''
                        result['summary']['reverse_animation_file'] = ''
                    version()
                    if digest(item['path']) != item['sha256']:
                        raise ValueError('Original input changed during analysis')
                    item_result['media_sha256'] = {result['summary'][key]: digest(result['summary'][key]) for key in ('animation_file','reverse_animation_file') if result['summary'].get(key)}
                    checkpoint.save(job,items,output)
                    atomic_json(folder / 'result.json', result)
                    try:
                        stages.update(exporter(result, folder))
                    except Exception as export_error:
                        stages['exports'] = 'failed'; item_result['export_error'] = str(export_error)
                    checkpoint.save(job,items,output)
                except Exception as exc:
                    if exc is native_error or getattr(exc, 'code', None) in {'CANCELLED','PROCESS_CLEANUP_FAILED','CODE_CHANGED'}:
                        raise
                    if item_result is not None:
                        item_result['post_numerical_error'] = str(exc)
                        item_result['stages']['post_numerical'] = 'failed'
                    else:
                        items.append({'success': False, 'filename': Path(item['path']).stem, 'stages': {'numerical': 'failed'}, 'error': str(exc), 'order': index})
                    checkpoint.save(job,items,output)
        else:
            source = plan['source_results']
            if digest(source['path']) != source['sha256']:
                raise ValueError('Saved results changed')
            items = json.loads(Path(source['path']).read_text(encoding='utf-8'))['items']
            for index, item in enumerate(items,1):
                if not item.get('success'):
                    continue
                version()
                folder = output / ('%03d_' % index + item.get('filename','result'))
                folder.mkdir()
                for key in ('animation_file','reverse_animation_file'):
                    original = item['result']['summary'].get(key)
                    if not original:
                        continue
                    if item.get('media_sha256',{}).get(original) != digest(original):
                        raise ValueError('Saved animation changed; report rebuild refused')
                    target = folder / Path(original).name
                    shutil.copy2(original,target)
                    item['result']['summary'][key] = str(target)
                item['media_sha256'] = {item['result']['summary'][key]:digest(item['result']['summary'][key]) for key in ('animation_file','reverse_animation_file') if item['result']['summary'].get(key)}
                item['stages'].update(exporter(item['result'],folder))
                checkpoint.save(job,items,output)
        version()
        if not checkpoint.has_numerical(items):
            saved = checkpoint.save(job,items,output,report={'status':'not_run','error':'No successful numerical result'})
            return {**saved,'success':False,'status':'failed'}
        results_path = output / 'batch_results.json'
        atomic_json(results_path, {'items': items, 'parameters': plan['parameters'], 'units': core.UNITS})
        if exporter is not None:
            try:
                from .exports import export_summary
                export_summary(items, output)
                summary_status = 'passed'
            except Exception:
                summary_status = 'failed'
        checkpoint.save(job,items,output,summary_status,{'status':'running'})
        atomic_json(directory / 'progress.json', {'stage': 'report'})
        report_result = reporter(items, output, config, cancelled)
        version()
        complete = all(item['success'] and all(stage == 'passed' for stage in item['stages'].values()) for item in items) and summary_status == 'passed' and report_result['status'] == 'passed'
        saved = checkpoint.save(job,items,output,summary_status,report_result)
        return {**saved, 'success': complete, 'status': 'completed' if complete else 'partial'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime', required=True); parser.add_argument('--job-id', required=True)
    args = parser.parse_args()
    store = Store(args.runtime); job = store.get(args.job_id)
    if not store.claim(job['id'], os.getpid(), process_identity(os.getpid())):
        return
    try:
        result = execute_job(store, job)
    except BaseException as exc:
        code = getattr(exc, 'code', 'JOB_FAILED')
        saved = checkpoint.load(job) or {}
        result = {**saved, 'job_id': job['id'], 'success': False, 'status': 'cancelled' if code=='CANCELLED' or isinstance(exc,InterruptedError) else 'failed',
                  'error': str(exc), 'error_code': code, 'cleanup_required': code=='PROCESS_CLEANUP_FAILED'}
        if saved:
            result['report'] = {'status':'cancelled' if result['status']=='cancelled' else 'failed','error':str(exc)}
        print('%s: %s' % (code, exc), flush=True)
    atomic_json(Path(job['request']['directory']) / 'result.json', result)
    store.finish(job['id'], result)


if __name__ == '__main__':
    main()
