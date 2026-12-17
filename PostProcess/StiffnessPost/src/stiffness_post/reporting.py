"""Explicit report backend and owned Office cleanup around the preserved media/template engine."""
from __future__ import annotations

import json
import os
import posixpath
from pathlib import Path
import shutil
import subprocess
import zipfile
import xml.etree.ElementTree as ET

import psutil
from .executor import REPORTS, ProcessRunner, ExecutionError, digest
from .util import atomic_json, process_identity, terminate_owned
from .native.diagnostics import require_odb_validation


def recover_office(directory):
    for path in Path(directory).rglob('powerpoint-process.json'):
        record = json.loads(path.read_text(encoding='utf-8-sig'))
        if not record.get('identity'):
            raise ExecutionError('PROCESS_CLEANUP_FAILED', 'Office process ownership is not verified')
        terminate_owned(int(record['pid']), str(record['identity']))


def verify_ppt(path, expected_animations, expected_slides):
    from .ppt_validation import verify_ppt as validate
    return validate(path, expected_animations, expected_slides)


class ReportAbort(BaseException):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class SubprocessProxy:
    def __init__(self, config, directory, cancelled):
        self.config = config
        self.directory = Path(directory)
        self.runner = ProcessRunner(self.directory/'processes',cancelled)
        self.returns = []
    def __getattr__(self,name):
        return getattr(subprocess,name)
    def run(self, command, **kwargs):
        command = list(command)
        if '-ConfigPath' in command:
            path = Path(command[command.index('-ConfigPath')+1])
            request = json.loads(path.read_text(encoding='utf-8-sig'))
            request['owner_manifest'] = str(self.directory/'powerpoint-process.json')
            atomic_json(path,request)
            atomic_json(self.directory/'report-request.json',request)
        try:
            result = self.runner.run(command,self.config.report_timeout_seconds,kwargs.get('cwd'),kwargs.get('env'))
            self.returns.append(result.returncode)
            return result
        except ExecutionError as exc:
            if exc.code in {'CANCELLED','PROCESS_CLEANUP_FAILED'}:
                raise ReportAbort(exc.code,str(exc)) from exc
            raise
        finally:
            try:
                recover_office(self.directory)
            except Exception as exc:
                raise ReportAbort('PROCESS_CLEANUP_FAILED',str(exc)) from exc


def generate_report(items, output, config, cancelled=lambda: False, *, task_directory=None):
    successful = [item for item in items if item.get('success')]
    try:
        if not successful:
            raise ValueError('No successful numerical result for the report')
        for item in successful:
            require_odb_validation(item.get('result',{}).get('odb_validation'))
            for key in ('animation_file','reverse_animation_file'):
                value = item['result']['summary'].get(key)
                if not value or not Path(value).is_file() or not Path(value).stat().st_size:
                    raise ValueError('Playable-animation report requires both verified AVI views for every successful ODB')
        if os.name != 'nt':
            raise ValueError('The preserved Office media pipeline requires Windows PowerPoint')
        if any(process.info.get('name','').lower() == 'powerpnt.exe' for process in psutil.process_iter(['name'])):
            raise ValueError('An existing PowerPoint session is active; no user session was touched')
        output = Path(output)
        target = output/'三杆弯仿真报告.pptx'
        if target.exists():
            raise ValueError('Report output already exists; choose a new output directory')
        if task_directory is None:
            raise ValueError('A registered private task directory is required for report process journals')
        task_directory = Path(task_directory).resolve()
        if (not task_directory.is_dir() or output.resolve().is_relative_to(task_directory)
                or task_directory.is_relative_to(output.resolve())):
            raise ValueError('Report process journals must be in the separate private task workspace')
        from .reports import ppt_report as legacy
        proxy = SubprocessProxy(config,task_directory/'report_diagnostics',cancelled)
        original_subprocess, original_paths = legacy.subprocess, legacy._runtime_paths
        def runtime_paths():
            if config.report_backend != 'node':
                raise RuntimeError('Explicit Office backend: no Codex runtime discovery')
            if not Path(config.node_executable).is_file() or not Path(config.node_modules).is_dir():
                raise RuntimeError('Explicit Node/node_modules configuration missing')
            return config.node_executable,config.node_modules
        legacy.subprocess = proxy
        legacy._runtime_paths = runtime_paths
        try:
            path = legacy.generate_ppt_report(items,str(output),str(REPORTS/'三杆弯模板.pptx'))
        finally:
            legacy.subprocess = original_subprocess
            legacy._runtime_paths = original_paths
        result = verify_ppt(path,2*len(successful),len(successful)+3)
        return {'status':'passed' if not any(proxy.returns) else 'partial','path':path,'sha256':digest(path),
                'template_sha256':digest(REPORTS/'三杆弯模板.pptx'), **result}
    except Exception as exc:
        if getattr(exc,'code',None) in {'CANCELLED','PROCESS_CLEANUP_FAILED'}:
            raise
        return {'status':'failed','error':str(exc),'playback_validation':'not_run'}
