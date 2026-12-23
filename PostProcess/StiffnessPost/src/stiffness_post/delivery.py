"""Requested report artifacts and cleanup of controller-owned task directories."""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

import psutil
from . import checkpoint
from .executor import digest
from .util import atomic_json, process_identity
from .curve_excel import FILENAME as CURVE_FILENAME


_PRIVATE = {'results_path', 'results_sha256', 'results_data', 'checkpoint_version',
            'snapshot_id', 'numerical_checkpoint_validated'}
RESULT_EXTENSIONS = frozenset({'.pptx', '.xlsx', '.csv', '.avi'})


def public_result(value):
    if isinstance(value, dict):
        return {key: public_result(item) for key, item in value.items()
                if key not in _PRIVATE and not key.startswith('_')}
    if isinstance(value, (list, tuple)):
        return [public_result(item) for item in value]
    return value


def _link(path):
    return path.is_symlink() or bool(getattr(path.lstat(), 'st_file_attributes', 0) & 0x400)


def mark_output(job, output):
    output = Path(output)
    if _link(output) or not output.is_dir():
        raise ValueError('Output must be a newly created ordinary task directory')
    stat = output.stat()
    owner = {'job_id': job['id'], 'plan_id': job['request']['plan']['plan_id'],
             'output_dir': str(output.resolve()), 'device': stat.st_dev, 'inode': stat.st_ino}
    atomic_json(Path(job['request']['directory']) / 'delivery.json', owner)


def _output(job, result):
    location = job['request'].get('plan', {}).get('output_dir')
    if not location:
        return None
    output = Path(location)
    if not output.exists() and not output.is_symlink():
        return None
    owner = result.get('_output_owner')
    if owner is None:
        owner = json.loads((Path(job['request']['directory']) / 'delivery.json').read_text(encoding='utf-8'))
    if not isinstance(owner, dict):
        raise ValueError('Invalid output ownership record')
    stat = output.stat()
    if (_link(output) or not output.is_dir() or owner.get('job_id') != job['id']
            or owner.get('plan_id') != job['request']['plan']['plan_id']
            or owner.get('output_dir') != str(output.resolve())
            or (owner.get('device'), owner.get('inode')) != (stat.st_dev, stat.st_ino)):
        raise ValueError('Output ownership changed; no user files were removed')
    canonical = output.resolve()
    if any(_link(path) for path in canonical.rglob('*')):
        raise ValueError('Task output contains a link or junction; cleanup refused')
    return canonical


def collect_files(job, result, strict=True):
    output = _output(job, result)
    if output is None:
        return []
    files = {}

    def add(path, kind, expected=None, require_digest=False):
        path = Path(path).resolve()
        if (not path.is_relative_to(output)
                or path.suffix.lower() not in RESULT_EXTENSIONS):
            raise ValueError('Artifact is outside the owned output or requested file types')
        if (kind == 'animation' and path.suffix.lower() != '.avi') or (kind == 'ppt' and path.suffix.lower() != '.pptx'):
            raise ValueError('Artifact type differs from its declared kind')
        if not path.is_file() or not path.stat().st_size:
            message = 'A passed artifact is missing or empty: ' + path.name
            if strict:
                raise ValueError(message)
            result.setdefault('delivery_errors', []).append(message)
            result['success'] = False
            if result.get('status') == 'completed':
                result['status'] = 'partial'
            return
        if require_digest and (not isinstance(expected, str) or len(expected) != 64
                               or any(char not in '0123456789abcdef' for char in expected)):
            raise ValueError('No valid export-time digest is registered: ' + path.name)
        actual = digest(path)
        if expected and expected != actual:
            raise ValueError('Registered artifact changed: ' + path.name)
        files[str(path)] = {'path': str(path), 'kind': kind, 'sha256': actual}

    for index, item in enumerate(result.get('items', []), 1):
        if item.get('success') is not True:
            continue
        name = item.get('filename', 'result')
        if Path(name).name != name or name in {'.', '..'}:
            raise ValueError('Invalid item directory')
        folder = (output / ('%03d_' % index + name)).resolve()
        stages = item.get('stages', {})
        for stage, name, kind in (('csv', 'history.csv', 'csv'), ('excel', 'stiffness.xlsx', 'excel'),
                                  ('curve_excel', CURVE_FILENAME, 'excel')):
            if stages.get(stage) == 'passed':
                expected = item.get('result',{}).get('artifact_sha256',{}).get(name)
                add(folder / name, kind, expected, require_digest=True)
        for location, expected in item.get('media_sha256', {}).items():
            add(location, 'animation', expected)
    if result.get('summary_status') == 'passed':
        add(output / 'stiffness_summary.xlsx', 'excel', result.get('summary_sha256'), require_digest=True)
    report = result.get('report') or {}
    if report.get('status') in {'passed', 'partial'}:
        add(report['path'], 'ppt', report.get('sha256'))
    return [files[key] for key in sorted(files)]


def prepare_result(job, result):
    """Archive registered numerical data in the ledger before deleting its files."""
    value = copy.deepcopy(result)
    _owned_directory(job)
    marker = Path(job['request']['directory']) / 'delivery.json'
    if marker.is_file() and not _link(marker):
        value['_output_owner'] = json.loads(marker.read_text(encoding='utf-8'))
    needs_results = (bool(value.get('items')) and job.get('operation') != 'inspect') or value.get('numerical_checkpoint_validated') is True
    if not isinstance(value.get('results_data'), dict) and (value.get('results_path') or needs_results):
        registered = checkpoint.load(job)
        if registered is None or (value.get('results_path') and
                                  registered.get('results_sha256') != value.get('results_sha256')):
            raise ValueError('Numerical results cannot be archived from a missing or untrusted checkpoint')
        value['results_data'] = json.loads(Path(registered['results_path']).read_text(encoding='utf-8'))
        encoded = json.dumps(value['results_data'], ensure_ascii=False, allow_nan=False, indent=2).encode('utf-8')
        value['results_sha256'] = hashlib.sha256(encoded).hexdigest()
        value['results_path'] = ''
    value['intermediate_files'] = 'cleanup_pending'
    return value


def _owned_directory(job):
    directory = Path(job['request']['directory'])
    identifier = job['id']
    if not isinstance(identifier, str) or len(identifier) != 24 or any(char not in '0123456789abcdef' for char in identifier):
        raise ValueError('Invalid task directory identifier')
    expected = Path(job['config']['runtime_directory']) / 'jobs' / identifier
    if directory.absolute() != expected.absolute():
        raise ValueError('Task directory is not owned by this runtime/job')
    for path in (expected.parent, directory):
        if path.exists() and _link(path):
            raise ValueError('Task directory contains a link or junction')
    if directory.exists():
        if not directory.is_dir() or any(_link(path) for path in directory.rglob('*')):
            raise ValueError('Task workspace is not an ordinary owned directory')
    output = job['request'].get('plan', {}).get('output_dir')
    if output and (Path(output).resolve().is_relative_to(directory.resolve())
                   or directory.resolve().is_relative_to(Path(output).resolve())):
        raise ValueError('Output overlaps the private task workspace')
    return directory


def process_directories(job, result=None):
    """Include old output-side journals only after verifying the task's ownership."""
    directory = _owned_directory(job)
    output = _output(job, result if result is not None else (job.get('result') or {}))
    return (directory, output) if output is not None else (directory,)


def _require_stopped(directory):
    def check_entry(pid, expected_identity):
        if type(pid) is not int or pid < 1:
            raise ValueError('Invalid process ownership record')
        actual = process_identity(pid)
        if actual and (not expected_identity or actual == expected_identity):
            raise ValueError('An owned process is still running; cleanup refused')
        if actual is None and psutil.pid_exists(pid):
            raise ValueError('Process exit cannot be proved; cleanup refused')

    for name in ('process.json', 'powerpoint-process.json'):
        for path in directory.rglob(name):
            record = json.loads(path.read_text(encoding='utf-8-sig'))
            check_entry(record.get('pid'), record.get('identity'))
            for child in record.get('children') or []:
                if isinstance(child, dict):
                    check_entry(child.get('pid'), child.get('identity'))


def finalize_result(job, result):
    """Keep requested artifacts and remove only controller-owned task files."""
    value = copy.deepcopy(result)
    value.setdefault('files', [])
    if value.get('status') == 'completed' and job.get('operation') != 'inspect':
        if not isinstance(value.get('results_data'), dict) and not value.get('results_path'):
            value.update(status='partial', success=False, cleanup_required=True,
                         intermediate_files='cleanup_required',
                         cleanup_error='Completed result has no registered numerical evidence')
            return value
    try:
        value = prepare_result(job, value)
        directory = _owned_directory(job)
        if value.get('cleanup_required'):
            raise ValueError('Owned-process recovery must be confirmed before file cleanup')
        for process_directory in process_directories(job, value):
            _require_stopped(process_directory)
        output = _output(job, value)
        if output is None and job['request'].get('plan') and value.get('status') == 'completed':
            value.update(status='partial', success=False)
            value.setdefault('delivery_errors', []).append('The requested output directory is missing')
        value['files'] = collect_files(job, value, strict=False)
        keep = {Path(item['path']).resolve() for item in value['files']}
        if output is not None:
            paths = sorted(output.rglob('*'), key=lambda path: len(path.parts), reverse=True)
            canonical = {path:path.resolve() for path in paths}
            if any(not path.is_relative_to(output) for path in canonical.values()):
                raise ValueError('Task output changed or escaped its owned directory')
            existing = {canonical[path] for path in paths if path.is_file()}
            if not keep.issubset(existing):
                raise ValueError('Registered artifacts disappeared before cleanup; no files were removed')
            for path in paths:
                if path.is_file() and canonical[path] not in keep:
                    path.unlink()
                elif path.is_dir() and not any(path.iterdir()):
                    path.rmdir()
            actual = {path.resolve() for path in output.rglob('*') if path.is_file()}
            if actual != keep:
                raise ValueError('Final output differs from the requested artifact manifest')
        if directory.exists():
            shutil.rmtree(directory)
        value.update(intermediate_files='cleaned', cleanup_required=False, results_path='')
        value.pop('cleanup_error', None)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        value.update(success=False, cleanup_required=True, intermediate_files='cleanup_required',
                     cleanup_error=str(exc))
        if value.get('status') == 'completed':
            value['status'] = 'partial'
    return value
