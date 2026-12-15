"""Shared offline API; operation success is not native/model readiness."""
import json
from pathlib import Path

from . import __version__
from . import jobs as jobkernel
from .config import load_config
from .helpindex import build_index, find_entry, load_index, search_entries, write_index
from .plan import PlanError, plan_from_spec


def _file_info(path):
    valid = path is not None and path.is_file()
    return {'path': str(path) if path is not None else None, 'configured': path is not None,
            'exists': valid, 'bytes': path.stat().st_size if valid else None}


def _dir_info(path):
    valid = path is not None and path.is_dir()
    return {'path': str(path) if path is not None else None, 'configured': path is not None,
            'exists': valid}


def runtime_info(config_path=None):
    config = load_config(config_path)
    hmbatch = _file_info(config.hmbatch_path)
    help_index = _file_info(config.help_index)
    test_model = _file_info(config.test_hm)
    configured = (hmbatch['exists'] and hmbatch['bytes'] > 0 and config.hmbatch_path.suffix.lower() == '.exe'
                  and help_index['exists'] and help_index['bytes'] > 0
                  and config.help_index.suffix.lower() in {'.htm', '.html'})
    native = config.execution_mode == 'native'
    return {
        'success': True,
        'status': 'configuration_present' if configured else 'needs_configuration',
        'package_version': __version__, 'declared_hypermesh_version': config.declared_version,
        'actual_version': None, 'license_status': 'not_checked',
        'native_status': 'configured_not_verified' if native else 'not_verified',
        'execution_mode': config.execution_mode, 'native_execution_allowed': native,
        'checks': {'hmbatch': hmbatch, 'help_index': help_index, 'test_model': test_model,
                   'help_reference_dir': _dir_info(config.help_reference_dir),
                   'state_dir': _dir_info(config.state_dir),
                   'workspace_dir': _dir_info(config.workspace_dir)},
        'capabilities': {'runtime_info': True, 'api_search': True, 'model_inventory': False,
                         'script_plan': True, 'dry_run_jobs': True,
                         'execute_script': native, 'job_control': True,
                         'mcp_registered': False},
        'message': 'Only local path/configuration checks performed; no HyperMesh process or model inspection.',
    }


def _needs_api_docs(detail, config):
    return {'success': False, 'status': 'needs_api_docs', 'error': detail,
            'hypermesh_version': config.declared_version, 'native_execution_allowed': False,
            'message': 'No API signatures indexed; commands are not guessed without local help.'}


def _usable(index):
    return not index.get('error') and index.get('pages_scanned', 0) > 0


def _cached_index(config):
    """Load the persisted index when present and matching; never writes here."""
    if config.index_path is None or not config.index_path.is_file():
        return None
    try:
        index = load_index(config.index_path)
    except (OSError, ValueError):
        return None
    if index.get('hypermesh_version') != config.declared_version:
        return None
    if (config.help_reference_dir is not None
            and index.get('source_root') != str(config.help_reference_dir)):
        return None
    return index


def build_api_index(config_path=None):
    config = load_config(config_path)
    index = build_index(config.help_reference_dir, config.declared_version)
    if not _usable(index):
        return _needs_api_docs(index.get('error') or 'no hm_*.htm pages found under '
                               'software.help_reference_dir', config)
    written = None
    if config.index_path is not None:
        try:
            written = str(write_index(index, config.index_path))
        except OSError as exc:
            return {'success': False, 'status': 'index_write_failed', 'error': str(exc),
                    'hypermesh_version': config.declared_version,
                    'native_execution_allowed': False}
    return {
        'success': True, 'status': 'index_built',
        'hypermesh_version': config.declared_version,
        'source_dir': index.get('source_root'), 'index_path': written,
        'pages_scanned': index['pages_scanned'], 'command_pages': index['command_pages'],
        'other_pages': index['other_pages'], 'native_execution_allowed': False,
        'message': 'Index stores command signatures and source provenance only; '
                   'no scripts executed and no HyperMesh process started.',
    }


def _index_for_query(config):
    index = _cached_index(config)
    if index is not None:
        return index, None
    built = build_index(config.help_reference_dir, config.declared_version)
    if not _usable(built):
        return None, built.get('error') or 'no hm_*.htm pages found under software.help_reference_dir'
    return built, None


def search_api(query, config_path=None):
    config = load_config(config_path)
    index, detail = _index_for_query(config)
    if index is None:
        return _needs_api_docs(detail, config)
    matches = search_entries(index, query)
    return {
        'success': True, 'status': 'ok' if matches else 'not_found', 'query': query,
        'hypermesh_version': index.get('hypermesh_version'), 'count': len(matches),
        'matches': matches, 'native_execution_allowed': False,
        'message': 'Matches are documentation signatures, not verified native behavior.',
    }


def api_command(name, config_path=None):
    config = load_config(config_path)
    index, detail = _index_for_query(config)
    if index is None:
        return _needs_api_docs(detail, config)
    entry = find_entry(index, name)
    return {
        'success': True, 'status': 'ok' if entry else 'not_found', 'name': name,
        'hypermesh_version': index.get('hypermesh_version'), 'command': entry,
        'native_execution_allowed': False,
        'message': 'Documentation signature only; not a verified native invocation.',
    }


def _job_resp(success, status, native_allowed=False, **extra):
    payload = {'success': success, 'status': status,
               'native_execution_allowed': bool(native_allowed)}
    payload.update(extra)
    return payload


def _api_evidence(config, names):
    index, detail = _index_for_query(config)
    if index is None:
        return None, detail
    evidence = []
    for name in names:
        entry = find_entry(index, name)
        if entry is None:
            return None, 'unknown_api_command: ' + str(name)
        evidence.append({key: entry.get(key) for key in
                         ('name', 'syntax', 'source', 'source_sha256', 'hypermesh_version')})
    return evidence, None


def create_job(spec_path, config_path=None):
    config = load_config(config_path)
    native = config.execution_mode == 'native'
    try:
        spec = json.loads(Path(spec_path).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as exc:
        return _job_resp(False, 'invalid_spec', native_allowed=native,
                         error='spec cannot be read as JSON: ' + str(exc))
    if not isinstance(spec, dict):
        return _job_resp(False, 'invalid_spec', native_allowed=native,
                         error='spec must be a JSON object')
    names = spec.get('api_commands') or []
    evidence = None
    if names:
        if not isinstance(names, list):
            return _job_resp(False, 'invalid_spec', native_allowed=native,
                             error='api_commands must be a list')
        evidence, detail = _api_evidence(config, names)
        if evidence is None:
            if detail.startswith('unknown_api_command:'):
                return _job_resp(False, 'unknown_api_command', native_allowed=native, error=detail)
            return _needs_api_docs(detail, config)
    try:
        plan = plan_from_spec(spec, Path(spec_path).resolve().parent,
                              config.declared_version, evidence)
    except (PlanError, OSError) as exc:
        return _job_resp(False, 'invalid_spec', native_allowed=native, error=str(exc))
    if config.state_dir is None:
        return _job_resp(False, 'needs_state_dir', native_allowed=native,
                         message='Set paths.state_dir in the private configuration before creating a job.')
    try:
        store = jobkernel.JobStore(config.state_dir)
        job = store.create(plan)
    except (OSError, ValueError) as exc:
        return _job_resp(False, 'job_store_failed', native_allowed=native, error=str(exc))
    return _job_resp(True, 'job_created', native_allowed=native, job=job, plan={
        'plan_sha256': plan['plan_sha256'], 'hypermesh_version': plan['hypermesh_version'],
        'inputs': len(plan['inputs']), 'outputs': len(plan['outputs']),
        'script_sha256': plan['script']['sha256'],
        'acceptance': len(plan['acceptance'])},
        message='Plan frozen. Native execution is not performed until a matching trusted approval is supplied.')


def run_job(job_id, approval_path=None, resume=False, config_path=None):
    try:
        return jobkernel.run_job(job_id, approval_path=approval_path, resume=resume,
                                 config_path=config_path)
    except (OSError, ValueError) as exc:
        return _job_resp(False, 'invalid_job', error=str(exc))


def inspect_job(job_id, config_path=None):
    try:
        return jobkernel.inspect_job(job_id, config_path=config_path)
    except (OSError, ValueError) as exc:
        return _job_resp(False, 'invalid_job', error=str(exc))


def cancel_job(job_id, config_path=None):
    try:
        return jobkernel.cancel_job(job_id, config_path=config_path)
    except (OSError, ValueError) as exc:
        return _job_resp(False, 'invalid_job', error=str(exc))


def resolve_job(job_id, decision, reason, config_path=None):
    try:
        return jobkernel.resolve_job(job_id, decision, reason, config_path=config_path)
    except (OSError, ValueError) as exc:
        return _job_resp(False, 'invalid_job', error=str(exc))


def break_lock(reason, confirm=False, config_path=None):
    try:
        return jobkernel.break_lock(reason, confirm=confirm, config_path=config_path)
    except (OSError, ValueError) as exc:
        return _job_resp(False, 'lock_error', error=str(exc))
