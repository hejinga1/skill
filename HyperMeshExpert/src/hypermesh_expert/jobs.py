"""Private job store, serial lock, ledger, approval checks and dry-run worker.

Native execution is never performed here. Only the explicit offline dry-run
path is implemented; real HyperMesh execution stays gated on a later approval
and a chosen isolation environment.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import shutil
from datetime import datetime, timezone
import subprocess

from .config import load_config
from .plan import verify_frozen, verify_plan_sha

JOB_FORMAT = 1
APPROVAL_FORMAT = 1
_SAFE_ID = re.compile(r'^[A-Za-z0-9._-]{1,120}$')
_APPROVAL_FIELDS = {'approval_format', 'plan_sha256', 'approved_by', 'approved_at', 'scope', 'note'}


class JobError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _atomic_write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temp, path)


def _new_job_id():
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return stamp + '-' + secrets.token_hex(4)


def _resp(success, status, native_allowed=False, **extra):
    payload = {'success': success, 'status': status,
               'native_execution_allowed': bool(native_allowed)}
    payload.update(extra)
    return payload


def _within(path, parent):
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
        return True
    except ValueError:
        return False


def _valid_timestamp(value):
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return False
    return True


def _process_identity(pid):
    """Return an identity or confirmed absence; raise if the query is uncertain."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        raise OSError('Invalid process ID')
    if os.name == 'nt':
        # CreationTime identifies the process instance, not a later PID reuse.
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                                 "$ErrorActionPreference = 'Stop'; "
                                 "$p = Get-CimInstance Win32_Process -Filter 'ProcessId=%d' -ErrorAction Stop; "
                                 "if ($null -eq $p) { Write-Output '__absent__'; exit 0 }; "
                                 "if ($null -eq $p.CreationDate) { throw 'Missing process creation time' }; "
                                 "$p.CreationDate.ToUniversalTime().ToString('o')" % pid],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, encoding='utf-8', errors='replace',
                                timeout=10, check=False,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        value = result.stdout.strip()
        if result.returncode != 0 or not value:
            raise OSError('Process identity query failed; process exit is unconfirmed')
        return None if value == '__absent__' else value
    try:
        raw = Path('/proc') / str(pid) / 'stat'
        fields = raw.read_text(encoding='ascii').rsplit(')', 1)[1].split()
        return 'linux-proc-start:' + fields[19]
    except (OSError, IndexError, UnicodeError):
        try:
            result = subprocess.run(['ps', '-p', str(pid), '-o', 'lstart='],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    text=True, encoding='utf-8', errors='replace',
                                    timeout=5, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            raise OSError('Process identity query failed') from exc
        value = result.stdout.strip()
        if result.returncode == 0 and value:
            return 'ps-start:' + value
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        except OSError as exc:
            raise OSError('Process exit could not be confirmed') from exc
        raise OSError('Live process identity could not be queried')


def _lock_state(owner):
    if not isinstance(owner, dict) or not isinstance(owner.get('job_id'), str) or not owner['job_id']:
        return 'unknown'
    identity = owner.get('process_identity')
    try:
        current = _process_identity(owner.get('pid'))
    except (OSError, subprocess.SubprocessError):
        return 'unknown'
    if current is None:
        return 'stale'
    if identity is not None and identity == current:
        return 'active'
    # Legacy records lack an identity. Require the recorded start time to agree
    # with the current process before treating a PID-only owner as active.
    if identity is None and owner.get('pid') == os.getpid():
        return 'active'
    return 'unknown'


class JobStore:
    def __init__(self, state_dir):
        self.root = Path(state_dir)
        self.jobs_dir = self.root / 'jobs'
        self.lock_dir = self.root / 'lock'
        self.ledger_path = self.root / 'ledger.jsonl'

    def ensure(self):
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    def job_dir(self, job_id):
        if not isinstance(job_id, str) or not _SAFE_ID.match(job_id):
            raise JobError('invalid job id')
        target = (self.jobs_dir / job_id).resolve()
        if target.parent != self.jobs_dir.resolve():
            raise JobError('invalid job id')
        return target

    def create(self, plan):
        self.ensure()
        job_id = _new_job_id()
        target = self.job_dir(job_id)
        target.mkdir()
        (target / 'artifacts').mkdir()
        _atomic_write_json(target / 'plan.json', plan)
        job = {
            'job_format': JOB_FORMAT, 'job_id': job_id,
            'plan_id': plan['plan_sha256'], 'status': 'prepared',
            'created_at': _now(), 'updated_at': _now(),
            'attempts': [], 'last_error': None, 'cancel_requested': False,
            'worker': None, 'result': None,
        }
        _atomic_write_json(target / 'job.json', job)
        self.log_event('job_created', job_id, plan['plan_sha256'])
        return job

    def load_job(self, job_id):
        path = self.job_dir(job_id) / 'job.json'
        if not path.is_file():
            raise JobError('job not found')
        return _read_json(path)

    def load_plan(self, job_id):
        path = self.job_dir(job_id) / 'plan.json'
        if not path.is_file():
            raise JobError('plan not found for job')
        return _read_json(path)

    def save_job(self, job):
        job['updated_at'] = _now()
        _atomic_write_json(self.job_dir(job['job_id']) / 'job.json', job)

    def log_event(self, event, job_id=None, plan_id=None, detail=None):
        self.root.mkdir(parents=True, exist_ok=True)
        line = json.dumps({'ts': _now(), 'event': event, 'job_id': job_id,
                           'plan_id': plan_id, 'detail': detail}, ensure_ascii=False)
        with open(self.ledger_path, 'a', encoding='utf-8') as handle:
            handle.write(line + '\n')
            handle.flush()
            os.fsync(handle.fileno())

    def events(self, job_id, limit=50):
        if not self.ledger_path.is_file():
            return []
        found = []
        for line in self.ledger_path.read_text(encoding='utf-8').splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if item.get('job_id') == job_id:
                found.append(item)
        return found[-limit:]

    def acquire_lock(self, job_id):
        try:
            self.lock_dir.mkdir(parents=True)
        except FileExistsError:
            owner = self.lock_owner()
            if owner is not None:
                owner = dict(owner)
                owner['lock_state'] = _lock_state(owner)
                owner['lock_stale'] = owner['lock_state'] == 'stale'
            return False, owner
        try:
            identity = _process_identity(os.getpid())
            if identity is None:
                raise OSError('Lock owner identity could not be established')
            owner = {'job_id': job_id, 'pid': os.getpid(), 'started_at': _now(),
                     'process_identity': identity}
            _atomic_write_json(self.lock_dir / 'owner.json', owner)
        except Exception:
            shutil.rmtree(self.lock_dir, ignore_errors=True)
            raise
        return True, owner

    def lock_owner(self):
        path = self.lock_dir / 'owner.json'
        if not self.lock_dir.exists():
            return None
        if not path.is_file():
            return {'unreadable': True}
        try:
            return _read_json(path)
        except (OSError, ValueError):
            return {'unreadable': True}

    def release_lock(self):
        try:
            shutil.rmtree(self.lock_dir)
        except FileNotFoundError:
            pass


def _load_approval(path, job_dir, plan_id, mode):
    if not path:
        return None, 'approval_required'
    source = Path(path).expanduser()
    if not source.is_file():
        return None, 'approval_required'
    if _within(source, job_dir):
        return None, 'approval_source_untrusted'
    try:
        data = _read_json(source)
    except (OSError, ValueError):
        return None, 'invalid_approval'
    if not isinstance(data, dict) or set(data) - _APPROVAL_FIELDS:
        return None, 'invalid_approval'
    if data.get('approval_format') != APPROVAL_FORMAT:
        return None, 'invalid_approval'
    if data.get('plan_sha256') != plan_id:
        return None, 'approval_plan_mismatch'
    if not isinstance(data.get('approved_by'), str) or not data['approved_by'].strip():
        return None, 'invalid_approval'
    if not _valid_timestamp(data.get('approved_at')):
        return None, 'invalid_approval'
    scope = data.get('scope')
    if scope not in {'dry-run', 'native'}:
        return None, 'invalid_approval'
    if scope != mode:
        return None, 'approval_scope_mismatch'
    return data, None


def _append_log(log_path, message):
    with open(log_path, 'a', encoding='utf-8') as handle:
        handle.write(_now() + ' ' + message + '\n')


def dry_run_executor(job_dir, plan, log_path, should_cancel):
    """Offline receipt writer; never starts HyperMesh or writes declared outputs."""
    if should_cancel():
        return {'status': 'cancelled', 'native_run': False}
    existing = [item['path'] for item in plan.get('outputs', [])
                if os.path.lexists(item.get('path', ''))]
    if existing:
        raise JobError('declared outputs appeared before dry-run: ' + ', '.join(existing))
    artifacts = Path(job_dir) / 'artifacts'
    artifacts.mkdir(parents=True, exist_ok=True)
    receipt = {
        'receipt_format': 1, 'dry_run': True, 'native_run': False,
        'created_at': _now(), 'plan_sha256': plan.get('plan_sha256'),
        'hypermesh_version': plan.get('hypermesh_version'),
        'inputs': [{'path': item['path'], 'sha256': item['sha256']} for item in plan.get('inputs', [])],
        'outputs': [{'path': item['path'], 'created': False} for item in plan.get('outputs', [])],
        'message': 'Dry-run only: no HyperMesh process, native script or output files were created.',
    }
    target = artifacts / 'dry-run-receipt.json'
    _atomic_write_json(target, receipt)
    _append_log(log_path, 'dry-run completed; no native execution; receipt=' + str(target))
    return {'status': 'completed', 'native_run': False, 'receipt': str(target)}


def run_job(job_id, approval_path=None, resume=False, config_path=None, executor=None):
    config = load_config(config_path)
    native = config.execution_mode == 'native'
    if config.state_dir is None:
        return _resp(False, 'needs_state_dir', native_allowed=native,
                     message='Set paths.state_dir in the private configuration to create or run jobs.')
    store = JobStore(config.state_dir)
    job = store.load_job(job_id)
    plan = store.load_plan(job_id)
    if not verify_plan_sha(plan):
        store.log_event('drift', job_id, plan.get('plan_sha256'), {'issues': ['plan_sha256 mismatch']})
        return _resp(False, 'drift', native_allowed=native, issues=['plan_sha256 mismatch'])
    issues = verify_frozen(plan)
    if issues:
        store.log_event('drift', job_id, plan.get('plan_sha256'), {'issues': issues})
        return _resp(False, 'drift', native_allowed=native, issues=issues)
    if config.execution_mode == 'disabled':
        return _resp(False, 'execution_disabled', native_allowed=False,
                     message='execution.mode is disabled; only offline plan/ledger operations are allowed.')
    if config.execution_mode not in {'dry-run', 'native'}:
        return _resp(False, 'native_not_implemented', native_allowed=False)
    approval, error = _load_approval(approval_path, store.job_dir(job_id),
                                     plan['plan_sha256'], config.execution_mode)
    if error:
        return _resp(False, error, native_allowed=native,
                     message='A valid trusted-host approval record is required.')
    status = job.get('status')
    if status == 'running':
        return _resp(False, 'unknown_execution', native_allowed=native,
                     message='Job is marked running. Inspect it and resolve explicitly; do not rerun blindly.')
    if status == 'completed':
        return _resp(False, 'already_completed', native_allowed=native)
    if status in {'failed', 'cancelled'} and not resume:
        return _resp(False, 'resume_required', native_allowed=native, job_status=status)
    if status not in {'prepared', 'approved', 'failed', 'cancelled'}:
        return _resp(False, 'invalid_state', native_allowed=native, job_status=status)
    acquired, owner = store.acquire_lock(job_id)
    if not acquired:
        return _resp(False, 'locked', native_allowed=native, lock_owner=owner)
    log_path = store.job_dir(job_id) / 'log.txt'
    try:
        job = store.load_job(job_id)
        if job.get('status') == 'running':
            return _resp(False, 'unknown_execution', native_allowed=native, job_status='running')
        started = _now()
        attempt = {'started_at': started, 'executor': config.execution_mode,
                   'approval': {'approved_by': approval['approved_by'],
                                'approved_at': approval['approved_at'],
                                'scope': approval['scope']}}
        job['status'] = 'running'
        job['cancel_requested'] = False
        job['worker'] = {'pid': os.getpid(), 'started_at': started}
        store.save_job(job)
        store.log_event('job_started', job_id, plan['plan_sha256'],
                        {'executor': config.execution_mode, 'approved_by': approval['approved_by']})
        _append_log(log_path, 'job started; mode=' + config.execution_mode
                    + '; plan_sha256=' + plan['plan_sha256'])

        def should_cancel():
            try:
                return bool(store.load_job(job_id).get('cancel_requested'))
            except (OSError, ValueError, JobError):
                return True

        executor_fn = executor
        if executor_fn is None:
            if native:
                from .native import native_executor

                def executor_fn(job_dir, plan, log_path, should_cancel):
                    return native_executor(job_dir, plan, log_path, should_cancel, config=config)
            else:
                executor_fn = dry_run_executor
        try:
            result = executor_fn(store.job_dir(job_id), plan, log_path, should_cancel)
        except Exception as exc:
            job = store.load_job(job_id)
            job['status'] = 'failed'
            job['worker'] = None
            job['last_error'] = type(exc).__name__ + ': ' + str(exc)
            attempt.update(finished_at=_now(), status='failed', error=job['last_error'])
            job.setdefault('attempts', []).append(attempt)
            store.save_job(job)
            store.log_event('job_failed', job_id, plan['plan_sha256'], {'error': job['last_error']})
            _append_log(log_path, 'job failed: ' + job['last_error'])
            return _resp(False, 'job_failed', native_allowed=native, error=job['last_error'], job=job)
        job = store.load_job(job_id)
        cancelled = bool(job.get('cancel_requested')) or result.get('status') == 'cancelled'
        job['status'] = 'cancelled' if cancelled else 'completed'
        job['worker'] = None
        job['result'] = result
        attempt.update(finished_at=_now(), status=job['status'])
        job.setdefault('attempts', []).append(attempt)
        store.save_job(job)
        store.log_event('job_cancelled' if cancelled else 'job_completed',
                        job_id, plan['plan_sha256'], {'result': result})
        _append_log(log_path, 'job ' + job['status'])
        return _resp(True, job['status'], native_allowed=native, job=job, result=result)
    finally:
        store.release_lock()


def inspect_job(job_id, config_path=None):
    config = load_config(config_path)
    native = config.execution_mode == 'native'
    if config.state_dir is None:
        return _resp(False, 'needs_state_dir', native_allowed=native)
    store = JobStore(config.state_dir)
    job = store.load_job(job_id)
    plan = store.load_plan(job_id)
    script = plan.get('script', {})
    log_path = store.job_dir(job_id) / 'log.txt'
    log_tail = []
    if log_path.is_file():
        log_tail = log_path.read_text(encoding='utf-8', errors='replace').splitlines()[-40:]
    summary = {
        'plan_sha256': plan.get('plan_sha256'), 'hypermesh_version': plan.get('hypermesh_version'),
        'created_at': plan.get('created_at'),
        'script': {key: script.get(key) for key in ('source', 'origin', 'sha256', 'bytes', 'extension')},
        'inputs': plan.get('inputs', []), 'outputs': plan.get('outputs', []),
        'parameters': plan.get('parameters', {}), 'resources': plan.get('resources', {}),
        'acceptance': plan.get('acceptance', []), 'api_commands': plan.get('api_commands', []),
        'note': plan.get('note'),
    }
    return _resp(True, 'ok', native_allowed=native, job=job, plan=summary,
                 ledger=store.events(job_id), log_tail=log_tail, lock_owner=store.lock_owner())


def cancel_job(job_id, config_path=None):
    config = load_config(config_path)
    native = config.execution_mode == 'native'
    if config.state_dir is None:
        return _resp(False, 'needs_state_dir', native_allowed=native)
    store = JobStore(config.state_dir)
    job = store.load_job(job_id)
    status = job.get('status')
    if status == 'completed':
        return _resp(False, 'not_cancellable', native_allowed=native, job_status=status)
    if status == 'running':
        job['cancel_requested'] = True
        store.save_job(job)
        store.log_event('cancel_requested', job_id, job.get('plan_id'))
        return _resp(True, 'cancel_requested', native_allowed=native, job=job)
    if status == 'cancelled':
        return _resp(True, 'already_cancelled', native_allowed=native, job=job)
    job['status'] = 'cancelled'
    job['cancel_requested'] = True
    job['worker'] = None
    store.save_job(job)
    store.log_event('job_cancelled', job_id, job.get('plan_id'), {'by': 'cancel'})
    return _resp(True, 'cancelled', native_allowed=native, job=job)


def resolve_job(job_id, decision, reason, config_path=None):
    if decision not in {'failed', 'cancelled'}:
        return _resp(False, 'invalid_decision', message='decision must be failed or cancelled')
    if not isinstance(reason, str) or not reason.strip():
        return _resp(False, 'reason_required')
    config = load_config(config_path)
    native = config.execution_mode == 'native'
    if config.state_dir is None:
        return _resp(False, 'needs_state_dir', native_allowed=native)
    store = JobStore(config.state_dir)
    if store.lock_dir.exists():
        return _resp(False, 'lock_held', native_allowed=native, lock_owner=store.lock_owner(),
                     message='Break the stale lock explicitly after inspection before resolving.')
    job = store.load_job(job_id)
    if job.get('status') != 'running':
        return _resp(False, 'not_unknown', native_allowed=native, job_status=job.get('status'))
    job['status'] = decision
    job['worker'] = None
    job['last_error'] = 'resolved as ' + decision + ': ' + reason
    store.save_job(job)
    store.log_event('job_resolved', job_id, job.get('plan_id'),
                    {'decision': decision, 'reason': reason})
    return _resp(True, decision, native_allowed=native, job=job)


def break_lock(reason, confirm=False, config_path=None):
    if not confirm:
        return _resp(False, 'confirmation_required',
                     message='Re-run with --confirm after inspecting the lock owner.')
    if not isinstance(reason, str) or not reason.strip():
        return _resp(False, 'reason_required')
    config = load_config(config_path)
    native = config.execution_mode == 'native'
    if config.state_dir is None:
        return _resp(False, 'needs_state_dir', native_allowed=native)
    store = JobStore(config.state_dir)
    if not store.lock_dir.exists():
        return _resp(False, 'no_lock', native_allowed=native)
    owner = store.lock_owner()
    state = _lock_state(owner)
    if state == 'active':
        return _resp(False, 'lock_owner_active', native_allowed=native,
                     lock_owner=owner,
                     message='Lock owner is still alive; wait for it to finish instead of breaking the lock.')
    if state == 'unknown':
        return _resp(False, 'lock_owner_unknown', native_allowed=native,
                     lock_owner=owner,
                     message='Lock owner identity cannot be established; inspect the worker before recovery.')
    shutil.rmtree(store.lock_dir)
    store.log_event('lock_broken', (owner or {}).get('job_id'), None,
                    {'reason': reason, 'owner': owner})
    return _resp(True, 'lock_broken', native_allowed=native, lock_owner=owner)
