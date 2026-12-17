"""Persistent workers preserve numerical/Excel/media/report states separately."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import os
import sys
import tempfile
import uuid
from contextlib import contextmanager

from .config import Config
from .avi import verify_avi
from . import core, checkpoint, delivery
from .executor import NativeExecutor, ExecutionError, code_digest, digest
from .store import Store, startup_expired, terminal_receipt
from .util import atomic_json, file_lock, process_identity, terminate_owned, worker_exited, job_lock


def recover(directory, *, job=None):
    directories = delivery.process_directories(job) if job is not None else (Path(directory),)
    if Path(directory).absolute() != directories[0].absolute():
        raise ValueError('Recovery directory differs from the registered task')
    from .reporting import recover_office
    for root in directories:
        for manifest in root.rglob('process.json'):
            record = json.loads(manifest.read_text(encoding='utf-8'))
            if not record.get('identity') and process_identity(record['pid']):
                raise ExecutionError('PROCESS_CLEANUP_FAILED', 'Unrecorded live process needs manual cleanup')
            terminate_owned(record['pid'], record.get('identity'))
        recover_office(root)
        delivery._require_stopped(root)


def reap(store, current):
    for candidate in store.all():
        if candidate['id'] == current:
            continue
        with job_lock(candidate['config']['runtime_directory'], candidate['id'], candidate['config']['timeout_seconds']):
            job = store.get(candidate['id'])
            pending = ((job['result'] or {}).get('cleanup_required')
                       or (job['result'] or {}).get('intermediate_files') in {'cleanup_pending','cleanup_required'})
            dead = job['status'] in {'queued','running'} and worker_exited(job, process_identity, startup_expired)
            if dead:
                receipt = terminal_receipt(job)
                if receipt is None and (job.get('result') or {}).get('intermediate_files'):
                    receipt = job['result']
                if receipt is not None:
                    if receipt.get('intermediate_files') != 'cleaned' and not receipt.get('cleanup_required'):
                        receipt = delivery.prepare_result(job, receipt)
                        store.save_result(job['id'], receipt)
                        receipt = delivery.finalize_result(job, receipt)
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


def copy_verified_media(source, target, expected):
    """Publish only a complete AVI matching its pre-existing registered digest."""
    source,target = Path(source),Path(target)
    if (not isinstance(expected,str) or len(expected)!=64
            or any(char not in '0123456789abcdef' for char in expected)):
        raise ValueError('A registered animation digest is required')
    if digest(source)!=expected:
        raise ValueError('Saved animation changed before copying')
    if target.exists() or target.is_symlink():
        raise ValueError('Animation destination already exists')
    temporary=target.with_name(target.name+'.copy-'+uuid.uuid4().hex+'.tmp')
    try:
        shutil.copy2(source,temporary)
        if digest(temporary)!=expected:
            raise ValueError('Animation changed during copying; registered digest was not preserved')
        verify_avi(temporary.read_bytes())
        if target.exists() or target.is_symlink():
            raise ValueError('Animation destination changed before publication')
        temporary.rename(target)
        return expected
    finally:
        temporary.unlink(missing_ok=True)


def execute_job(store, job, native_factory=NativeExecutor, exporter=None, reporter=None):
    from .contracts import OutOfScopeError
    if job['operation'] not in {'inspect', 'analysis', 'reports'}:
        raise OutOfScopeError('Only three-point-bending post-processing jobs are accepted')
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
    if job['operation'] != 'inspect' and request.get('plan',{}).get('kind') != job['operation']:
        raise OutOfScopeError('The requested job does not match its three-point-bending post-processing plan')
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
                    inspection = value['inspection']
                    validation = inspection.get('result_validation')
                    try:
                        core.require_odb_validation(validation)
                        items.append({**item, 'success': True, 'inspection': inspection})
                    except ValueError as exc:
                        items.append({**item, 'success': False, 'inspection': inspection,
                                      'error': str(exc), 'error_code': 'ODB_VALIDATION_FAILED'})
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
            def reporter(items, output, config, cancelled):
                return generate_report(items, output, config, cancelled, task_directory=directory)
        output = Path(plan['output_dir'])
        output.mkdir(exist_ok=False)
        output = output.resolve()
        delivery.mark_output(job, output)
        atomic_json(directory / 'progress.json', {'stage': 'snapshot' if plan['kind']=='analysis' else 'reports'})
        items = []
        if plan['kind'] == 'analysis':
            for index, (item, selection) in enumerate(zip(plan['inputs'], plan['selections']), 1):
                version()
                folder = output / ('%03d_' % index + Path(item['path']).stem)
                folder.mkdir()
                folder = folder.resolve()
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
                    published_media = {}
                    try:
                        if result['summary'].get('animation_status') != 'success':
                            raise ValueError(result['summary'].get('animation_error') or 'Animation did not complete')
                        for key in ('animation_file','reverse_animation_file'):
                            media = Path(result['summary'].get(key, '')).resolve()
                            if not media.is_file() or media.suffix.lower() != '.avi' or not media.stat().st_size or not media.is_relative_to(native_folder.resolve()):
                                raise ValueError('Animation path is not a verified native artifact')
                            data=media.read_bytes()
                            verify_avi(data)
                            expected=hashlib.sha256(data).hexdigest()
                            published = folder / media.name
                            accepted=copy_verified_media(media,published,expected)
                            result['summary'][key] = str(published)
                            published_media[str(published)] = accepted
                        stages['animation'] = 'passed'
                    except Exception as animation_error:
                        stages['animation'] = 'failed'
                        result['summary']['animation_error'] = str(animation_error)
                        result['summary']['animation_status'] = 'failed'
                        result['summary']['animation_file'] = ''
                        result['summary']['reverse_animation_file'] = ''
                        published_media.clear()
                    version()
                    if digest(item['path']) != item['sha256']:
                        raise ValueError('Original input changed during analysis')
                    item_result['media_sha256'] = published_media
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
            source_job = store.get(source['job_id'])
            checkpoint.source_ready(source_job)
            if checkpoint.source_manifest(source_job) != source:
                raise ValueError('Saved results changed')
            items = checkpoint.results(source_job)['items']
            for index, item in enumerate(items,1):
                if not item.get('success'):
                    continue
                version()
                previous=dict(item.get('stages',{}))
                summary=item['result']['summary']
                errors={key:item[key] for key in ('error','export_error','post_numerical_error') if key in item}
                errors.update({key:summary[key] for key in ('animation_error','curve_export_error') if summary.get(key)})
                history=item.setdefault('source_provenance',[])
                history.append({'job_id':source_job['id'],'status':source_job['status'],'stages':previous,
                                'errors':errors})
                for key in ('error','export_error','post_numerical_error'):
                    item.pop(key,None)
                item['stages']={'numerical':previous.get('numerical','not_run'),'animation':'not_run'}
                summary.update(animation_status='not_run',animation_error='')
                folder = output / ('%03d_' % index + item.get('filename','result'))
                folder.mkdir()
                folder = folder.resolve()
                registered=item.get('media_sha256',{})
                copied={}
                for key in ('animation_file','reverse_animation_file'):
                    original = item['result']['summary'].get(key)
                    if not original:
                        continue
                    target = folder / Path(original).name
                    accepted=copy_verified_media(original,target,registered.get(original))
                    item['result']['summary'][key] = str(target)
                    copied[str(target)]=accepted
                item['media_sha256'] = copied
                if len(copied)==2 and all(item['result']['summary'].get(key) for key in ('animation_file','reverse_animation_file')):
                    item['stages']['animation']='passed'
                    summary['animation_status']='success'
                item['stages'].update(exporter(item['result'],folder))
                checkpoint.save(job,items,output)
        version()
        if not checkpoint.has_numerical(items):
            saved = checkpoint.save(job,items,output,report={'status':'not_run','error':'No successful numerical result'})
            return {**saved,'success':False,'status':'failed'}
        results_path = output / 'batch_results.json'
        atomic_json(results_path, {'items': items, 'parameters': plan['parameters'], 'units': core.UNITS})
        summary_sha256 = None
        if exporter is not None:
            try:
                from .exports import export_summary
                summary_sha256 = export_summary(items, output)
                summary_status = 'passed'
            except Exception:
                summary_status = 'failed'
        checkpoint.save(job,items,output,summary_status,{'status':'running'},summary_sha256)
        atomic_json(directory / 'progress.json', {'stage': 'report'})
        report_result = reporter(items, output, config, cancelled)
        version()
        complete = all(item['success'] and all(stage == 'passed' for stage in item['stages'].values()) for item in items) and summary_status == 'passed' and report_result['status'] == 'passed'
        saved = checkpoint.save(job,items,output,summary_status,report_result,summary_sha256)
        return {**saved, 'success': complete, 'status': 'completed' if complete else 'partial'}


@contextmanager
def task_environment(job):
    directory = delivery._owned_directory(job) / 'temporary'
    directory.mkdir(exist_ok=True)
    keys = ('TEMP', 'TMP', 'TMPDIR')
    previous = {key: os.environ.get(key) for key in keys}
    cached = tempfile.tempdir
    try:
        for key in keys:
            os.environ[key] = str(directory)
        tempfile.tempdir = str(directory)
        yield
    finally:
        tempfile.tempdir = cached
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def complete_job(store, job, result, close_stdio=False):
    with job_lock(job['config']['runtime_directory'], job['id'], job['config']['timeout_seconds']):
        current = store.get(job['id'])
        saved = current.get('result') or {}
        if saved.get('intermediate_files') == 'cleaned' and not saved.get('cleanup_required'):
            return
        _complete_job_locked(store, current, result, close_stdio)


def _complete_job_locked(store, job, result, close_stdio=False):
    try:
        result = delivery.prepare_result(job, result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result = {**result, 'success': False, 'cleanup_required': True,
                  'intermediate_files': 'cleanup_required', 'cleanup_error': str(exc)}
        if result.get('status') == 'completed':
            result['status'] = 'partial'
    store.save_result(job['id'], result)
    directory = Path(job['request']['directory'])
    try:
        owned = delivery._owned_directory(job)
        if owned.exists():
            atomic_json(owned / 'result.json', result)
    except (OSError, ValueError):
        pass
    if close_stdio:
        # Discard remaining stdio and leave the task cwd before Windows file cleanup.
        os.chdir(job['config']['runtime_directory'])
        sys.stdout.flush(); sys.stderr.flush()
        with open(os.devnull, 'w') as sink:
            os.dup2(sink.fileno(), 1); os.dup2(sink.fileno(), 2)
    result = delivery.finalize_result(job, result)
    if directory.exists() and not result.get('intermediate_files') == 'cleaned':
        try:
            atomic_json(delivery._owned_directory(job) / 'result.json', result)
        except (OSError, ValueError):
            pass
    store.finish(job['id'], result)


def main(close_stdio=False):
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime', required=True); parser.add_argument('--job-id', required=True)
    args = parser.parse_args()
    store = Store(args.runtime); job = store.get(args.job_id)
    if not store.claim(job['id'], os.getpid(), process_identity(os.getpid())):
        job = store.get(job['id'])
        if job['status'] == 'cancelled' and job['owner_pid'] in (0, os.getpid()):
            complete_job(store, job, job['result'], close_stdio)
        return
    try:
        with task_environment(job):
            result = execute_job(store, job)
    except BaseException as exc:
        code = getattr(exc, 'code', 'JOB_FAILED')
        saved = checkpoint.load(job) or {}
        result = {**saved, 'job_id': job['id'], 'success': False, 'status': 'cancelled' if code=='CANCELLED' or isinstance(exc,InterruptedError) else 'failed',
                  'error': str(exc), 'error_code': code, 'cleanup_required': code=='PROCESS_CLEANUP_FAILED'}
        if saved:
            result['report'] = {'status':'cancelled' if result['status']=='cancelled' else 'failed','error':str(exc)}
        print('%s: %s' % (code, exc), flush=True)
    complete_job(store, job, result, close_stdio)


if __name__ == '__main__':
    main(close_stdio=True)
