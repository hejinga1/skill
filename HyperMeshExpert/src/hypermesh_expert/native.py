"""Native HyperMesh batch executor; user-authorized local execution only.

Runs a frozen Tcl plan with hmbatch inside the configured workspace, captures
logs, verifies declared outputs and records a receipt. It does not interpret
success as physical/CAE acceptance. CPU limiting is best-effort via a Windows
Job Object and is recorded as enforced or not.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from datetime import datetime, timezone

from .plan import verify_plan_sha


class NativeError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _append_log(log_path, message):
    with open(log_path, 'a', encoding='utf-8') as handle:
        handle.write(_now() + ' ' + message + '\n')


def _atomic_write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temp, path)


def _within(path, parent):
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
        return True
    except ValueError:
        return False


def _process_exists(pid):
    """Check PID existence without treating an unreaped Windows handle as alive."""
    if os.name == 'nt':
        # A terminated Windows process remains queryable until its last handle
        # closes. WaitForSingleObject on that handle observes actual teardown.
        try:
            kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel32.WaitForSingleObject.restype = wintypes.DWORD
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            SYNCHRONIZE = 0x00100000
            handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
            if not handle:
                return ctypes.get_last_error() == 5  # access denied: cannot prove exit
            try:
                return kernel32.WaitForSingleObject(handle, 0) != 0
            finally:
                kernel32.CloseHandle(handle)
        except (OSError, AttributeError):
            return True  # fail closed
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _terminate_tree(pid):
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return
    try:
        os.kill(pid, 9)
    except OSError:
        pass


def _apply_cpu_limit(pid, percent):
    """Best-effort Windows Job Object hard CPU cap. Returns a job handle or None."""
    if os.name != 'nt' or not percent:
        return None
    try:
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        job_cpu_rate_control = 15
        enable = 0x1
        hard_cap = 0x4

        class CpuRate(ctypes.Structure):
            _fields_ = [('ControlFlags', wintypes.DWORD), ('CpuRate', wintypes.DWORD)]

        kernel32.CreateJobObjectW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                                     ctypes.c_void_p, wintypes.DWORD]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = CpuRate(enable | hard_cap, int(percent * 100))
        if not kernel32.SetInformationJobObject(job, job_cpu_rate_control,
                                                ctypes.byref(info), ctypes.sizeof(info)):
            kernel32.CloseHandle(job)
            return None
        process_set_quota, process_terminate = 0x0100, 0x0001
        handle = kernel32.OpenProcess(process_set_quota | process_terminate, False, pid)
        if not handle:
            kernel32.CloseHandle(job)
            return None
        ok = bool(kernel32.AssignProcessToJobObject(job, handle))
        kernel32.CloseHandle(handle)
        if not ok:
            kernel32.CloseHandle(job)
            return None
        return job
    except (OSError, AttributeError):
        return None


def _close_job(handle):
    if handle is None or os.name != 'nt':
        return
    try:
        ctypes.WinDLL('kernel32').CloseHandle(handle)
    except OSError:
        pass


def _run_process(argv, cwd, env, stdout_path, stderr_path, should_cancel, cpu_percent=0):
    stdout_path, stderr_path = Path(stdout_path), Path(stderr_path)
    cpu_handle = None
    cancelled = False
    rc = None
    try:
        with open(stdout_path, 'wb') as out, open(stderr_path, 'wb') as err:
            try:
                proc = subprocess.Popen(argv, cwd=str(cwd), env=env,
                                        stdin=subprocess.DEVNULL, stdout=out, stderr=err)
            except OSError as exc:
                raise NativeError('hmbatch could not be started: ' + str(exc)) from exc
            if cpu_percent:
                cpu_handle = _apply_cpu_limit(proc.pid, cpu_percent)
            while True:
                try:
                    rc = proc.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    if should_cancel():
                        cancelled = True
                        _terminate_tree(proc.pid)
                        try:
                            rc = proc.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            try:
                                proc.kill()
                            except OSError:
                                pass
                            rc = proc.wait()
                        # taskkill /F returns before kernel teardown necessarily
                        # completes. Never report cancelled while the root/children
                        # can still write outputs; wait and fail closed if they remain.
                        deadline = time.monotonic() + 10
                        while _process_exists(proc.pid):
                            if time.monotonic() >= deadline:
                                raise NativeError('cancelled hmbatch process is still alive; outputs remain unsafe')
                            time.sleep(0.05)
                        break
    finally:
        _close_job(cpu_handle)
    return {'returncode': rc, 'cancelled': cancelled,
            'cpu_limit_enforced': bool(cpu_handle)}


def _output_record(path):
    item = Path(path)
    if not item.is_file():
        raise NativeError('declared output missing or not a file: ' + str(item))
    raw = item.read_bytes()
    return {'path': str(item), 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}


def native_executor(job_dir, plan, log_path, should_cancel, config, runner=None):
    if not verify_plan_sha(plan):
        raise NativeError('plan_sha256 mismatch: refusing to execute an unbound plan')
    if config.execution_mode != 'native':
        raise NativeError('native executor requires execution.mode = native')
    hmbatch = config.hmbatch_path
    if hmbatch is None or not hmbatch.is_file():
        raise NativeError('software.hmbatch_path is not an existing file')
    if hmbatch.suffix.lower() != '.exe':
        raise NativeError('software.hmbatch_path must be a Windows .exe')
    if config.workspace_dir is None:
        raise NativeError('paths.workspace_dir is not configured')
    workspace = Path(config.workspace_dir)
    try:
        workspace.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise NativeError('workspace cannot be created: ' + str(exc)) from exc
    if not workspace.is_dir():
        raise NativeError('paths.workspace_dir is not a directory')

    script = plan.get('script') or {}
    extension = str(script.get('extension') or '.tcl').lower()
    if extension != '.tcl':
        raise NativeError('native hmbatch execution currently requires a .tcl script')
    content = script.get('content')
    if not isinstance(content, str) or not content.strip():
        raise NativeError('script content is missing or empty')
    if script.get('source') not in {'file', 'inline'}:
        raise NativeError('script identity is missing or invalid')
    origin = script.get('origin')
    if script['source'] == 'file' and (not isinstance(origin, str) or not origin.strip()):
        raise NativeError('script file origin is missing')
    raw = content.encode('utf-8')
    if (not isinstance(script.get('sha256'), str) or
            script['sha256'] != hashlib.sha256(raw).hexdigest()):
        raise NativeError('script content does not match frozen script sha256')
    if script.get('bytes') != len(raw):
        raise NativeError('script byte length does not match frozen identity')
    job_dir = Path(job_dir)
    frozen = job_dir / 'frozen-script.tcl'
    frozen.write_bytes(raw)

    for item in plan.get('outputs', []):
        if not _within(item['path'], workspace):
            raise NativeError('declared output is outside the configured workspace: ' + item['path'])
        if os.path.lexists(item['path']):
            raise NativeError('declared output already exists before run: ' + item['path'])
    if should_cancel():
        return {'status': 'cancelled', 'native_run': True, 'cancelled': True}

    env = os.environ.copy()
    env['HMEXPERT_JOB_ID'] = job_dir.name
    env['HMEXPERT_JOB_DIR'] = str(job_dir)
    env['HMEXPERT_PLAN_SHA256'] = str(plan.get('plan_sha256'))
    env['HMEXPERT_WORKSPACE'] = str(workspace)
    env['HMEXPERT_CPU_PERCENT'] = str(config.cpu_percent)
    for index, item in enumerate(plan.get('inputs', [])):
        env['HMEXPERT_INPUT_' + str(index)] = item['path']
        env['HMEXPERT_INPUT_' + str(index) + '_SHA256'] = item['sha256']
    for index, item in enumerate(plan.get('outputs', [])):
        env['HMEXPERT_OUTPUT_' + str(index)] = item['path']

    hm_inputs = [item['path'] for item in plan.get('inputs', [])
                 if Path(item['path']).suffix.lower() == '.hm']
    if len(hm_inputs) > 1:
        raise NativeError('native executor supports at most one .hm input to auto-load')
    argv = [str(hmbatch)]
    if hm_inputs:
        argv.append(hm_inputs[0])
    argv += ['-nocommand', '-tcl', str(frozen)]

    stdout_path = job_dir / 'stdout.log'
    stderr_path = job_dir / 'stderr.log'
    _append_log(log_path, 'native hmbatch starting; workspace=' + str(workspace))
    started = _now()
    run = (runner or _run_process)(argv, workspace, env, stdout_path, stderr_path,
                                   should_cancel, config.cpu_percent)
    finished = _now()
    if config.cpu_percent and not run.get('cpu_limit_enforced'):
        _append_log(log_path, 'warning: requested CPU cap was not enforced by the OS')
    if run.get('cancelled'):
        receipt = {'receipt_format': 1, 'native_run': True, 'cancelled': True,
                   'started_at': started, 'finished_at': finished,
                   'plan_sha256': plan.get('plan_sha256'),
                   'cpu_percent_requested': config.cpu_percent,
                   'cpu_limit_enforced': bool(run.get('cpu_limit_enforced')),
                   'stdout': str(stdout_path), 'stderr': str(stderr_path)}
        target = job_dir / 'artifacts' / 'native-receipt.json'
        _atomic_write_json(target, receipt)
        _append_log(log_path, 'native job cancelled')
        return {'status': 'cancelled', 'native_run': True, 'cancelled': True,
                'receipt': str(target), 'stdout': str(stdout_path), 'stderr': str(stderr_path)}
    if run.get('returncode') != 0:
        _append_log(log_path, 'native hmbatch failed with code ' + str(run.get('returncode')))
        raise NativeError('hmbatch exited with code ' + str(run.get('returncode'))
                          + '; see ' + str(stdout_path) + ' and ' + str(stderr_path))
    outputs = [_output_record(item['path']) for item in plan.get('outputs', [])]
    receipt = {
        'receipt_format': 1, 'native_run': True, 'cancelled': False,
        'started_at': started, 'finished_at': finished,
        'plan_sha256': plan.get('plan_sha256'),
        'hypermesh_version': plan.get('hypermesh_version'),
        'workspace': str(workspace), 'hmbatch': str(hmbatch),
        'script_sha256': script.get('sha256'),
        'argv': argv,
        'inputs': [{'path': item['path'], 'sha256': item['sha256']} for item in plan.get('inputs', [])],
        'outputs': outputs,
        'returncode': run.get('returncode'),
        'cpu_percent_requested': config.cpu_percent,
        'cpu_limit_enforced': bool(run.get('cpu_limit_enforced')),
        'network_allowed': True, 'external_programs_allowed': True,
        'stdout': str(stdout_path), 'stderr': str(stderr_path),
        'message': 'Native batch run recorded. Exit code and outputs are facts; physical/CAE acceptance is separate.',
    }
    target = job_dir / 'artifacts' / 'native-receipt.json'
    _atomic_write_json(target, receipt)
    _append_log(log_path, 'native hmbatch completed; receipt=' + str(target))
    return {'status': 'completed', 'native_run': True, 'receipt': str(target),
            'returncode': run.get('returncode'), 'cpu_limit_enforced': bool(run.get('cpu_limit_enforced')),
            'stdout': str(stdout_path), 'stderr': str(stderr_path)}
