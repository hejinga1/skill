"""Local standard API for inspected/confirmed stiffness workflows."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import uuid
import psutil

from .config import Config
from .software_discovery import discover_abaqus, software_report
from . import core, checkpoint, delivery
from .executor import code_digest, digest, REPORTS
from .store import Store, TERMINAL, startup_expired, terminal_receipt
from .util import atomic_json, hidden_process, process_identity, worker_exited, job_lock


PLAN_FIELDS = {"plan_id", "kind", "inputs", "output_dir", "parameters", "selections", "units",
               "code_sha256", "algorithm_sha256", "template_sha256", "configuration", "source_results"}


def token(plan):
    return hashlib.sha256(json.dumps({k: v for k, v in plan.items() if k != "plan_id"}, ensure_ascii=False,
                                    sort_keys=True, allow_nan=False).encode()).hexdigest()


def envelope(operation, success, status, data=None, error=None):
    return {"schema_version": "1.0", "operation": operation, "success": success, "status": status,
            "data": data or {}, "error": error}


class API:
    def __init__(self, config_path=None):
        self.config = Config.load(config_path)
    @property
    def store(self):
        return Store(self.config.runtime_directory)

    def call(self, name, arguments=None):
        name = name.removeprefix('stiffness_')
        from .contracts import SCOPE, TOOLS, validate
        try:
            args = validate(name, {} if arguments is None else arguments)
            if name == "runtime_info":
                candidates = discover_abaqus()
                report = software_report(self.config.abaqus_executable, candidates)
                ready = bool(self.config.abaqus_executable and Path(self.config.abaqus_executable).is_file())
                return envelope(name, True, "configured" if ready else "needs_configuration",
                    {"units": dict(core.UNITS), "config": self.config.dump(), "native_verified": False, "tools": len(TOOLS),
                     "scope": SCOPE, "gui_allowed": False,
                     "software_discovery": {"abaqus": report},
                     "result_extensions": sorted(delivery.RESULT_EXTENSIONS),
                     "temporary_files": "delete_on_every_terminal_state"})
            if name == "inspect_odb":
                self.config.native_ready()
                inputs = self._inputs(args["input_files"])
                return self._submit("inspect", {"inputs": inputs, "parameters": core.parameters(args["parameters"])})
            if name == "plan_analysis":
                job = self._completed(args["inspection_job_id"])
                result = job["result"]
                if job["operation"] != "inspect":
                    raise ValueError("Use a completed ODB inspection job")
                inputs = result["items"]
                if any(not item.get("success") for item in inputs):
                    raise ValueError("Inspect all inputs successfully before planning")
                for item in inputs:
                    core.require_odb_validation(item['inspection'].get('result_validation'))
                original_params = job['request']['parameters']
                params = core.parameters({**original_params, **args["parameters"]})
                if not args['selections'] and any(params[key] != original_params[key] for key in ('node_set','displacement_node_set','step_name')):
                    raise ValueError('Inspect the changed measurement selection or provide explicit qualified selections')
                choices = args["selections"] or [item["inspection"].get("proposed_selection") for item in inputs]
                self._selections(inputs, choices)
                plan = self._plan("analysis", [{key: item[key] for key in ("path", "sha256", "size_bytes")} for item in inputs],
                                  args["output_dir"], params, choices)
                return envelope(name, True, "planned", {"plan": plan})
            if name == "plan_reports":
                job = self._observe(args["source_job_id"])
                checkpoint.source_ready(job)
                body = checkpoint.results(job)
                saved_parameters = core.parameters(body['parameters'])
                plan = self._plan("reports", [], args["output_dir"], saved_parameters, [],
                                  checkpoint.source_manifest(job))
                return envelope(name, True, "planned", {"plan": plan})
            if name in {"run_analysis", "run_reports"}:
                if args["confirmed"] is not True:
                    raise ValueError("Explicit user confirmation of this plan is required")
                plan = self._validate_plan(args["plan"], "analysis" if name == "run_analysis" else "reports")
                if plan["kind"] == "analysis":
                    self.config.native_ready()
                return self._submit(plan["kind"], {"plan": plan})
            if name == 'recover_job':
                job = self._observe(args['job_id'])
                if args['confirmed'] is not True:
                    raise ValueError('Explicit confirmation required before owned-process recovery')
                if job['status'] not in TERMINAL:
                    raise ValueError('Cancel/finish the active worker before recovery')
                if ((job['result'] or {}).get('cleanup_required')
                        or (job['result'] or {}).get('intermediate_files') != 'cleaned'):
                    from .worker import recover
                    from .util import file_lock
                    with file_lock(Path(self.config.runtime_directory)/'native.lock',self.config.timeout_seconds):
                        with job_lock(self.config.runtime_directory, job['id'], self.config.timeout_seconds):
                            job = self.store.get(job['id'])
                            if job['status'] not in TERMINAL:
                                raise ValueError('The worker is still active')
                            result = dict(job.get('result') or {})
                            if result.get('intermediate_files') != 'cleaned' or result.get('cleanup_required'):
                                if (job.get('owner_pid') or job['status'] == 'cancelled') and not worker_exited(job, process_identity, startup_expired):
                                    raise ValueError('The worker is still active or its exit cannot be proved')
                                if result.get('cleanup_required'):
                                    recover(job['request']['directory'], job=job)
                                result['cleanup_required'] = False
                                result = delivery.prepare_result(job, result)
                                self.store.save_result(job['id'], result)
                                result = delivery.finalize_result(job, result)
                                if Path(job['request']['directory']).exists():
                                    atomic_json(Path(job['request']['directory'])/'result.json',result)
                                self.store.finish(job['id'],result)
                                if result.get('cleanup_required'):
                                    raise RuntimeError(result.get('cleanup_error', 'Task file cleanup is still required'))
                return envelope(name,True,'recovered',{'job_id':job['id'],'cleanup_required':False})
            if name in {"job_status", "job_result", "job_log", "cancel_job"}:
                job = self._observe(args["job_id"])
                if name == "cancel_job":
                    requested = self.store.cancel(job["id"])
                    job = self._observe(job['id'])
                    return envelope(name, True, "requested", {"cancel_requested": requested, "job_id": job["id"],
                        "cleanup_complete": (job.get('result') or {}).get('intermediate_files') == 'cleaned',
                        "completion_requires": "job_result.data.result.intermediate_files=cleaned"})
                if name == "job_log":
                    folder = Path(job["request"]["directory"])
                    logs = {}
                    for path in folder.rglob("*.log"):
                        with path.open("rb") as stream:
                            stream.seek(max(0, path.stat().st_size - 512000))
                            logs[str(path.relative_to(folder))] = '\n'.join(stream.read().decode('utf-8', 'replace').splitlines()[-args["lines"]:])
                    return envelope(name, True, "read", {"logs": logs})
                return envelope(name, True, job["status"], {"job_id": job["id"], "result": delivery.public_result(job["result"])})
            raise ValueError("Unknown operation")
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, sqlite3.Error) as exc:
            return envelope(name, False, "failed", error={"code": getattr(exc, "code", "REQUEST_FAILED"), "message": str(exc)})

    def _inputs(self, paths):
        if not paths or len(paths) > 32 or len(set(paths)) != len(paths):
            raise ValueError("Provide 1..32 distinct explicit ODB files")
        result = []
        for value in paths:
            path = Path(value).expanduser().resolve(strict=True)
            if not path.is_file() or path.suffix.lower() != ".odb" or not path.stat().st_size:
                raise ValueError("Input must be an existing nonempty ODB")
            result.append({"path": str(path), "sha256": digest(path), "size_bytes": path.stat().st_size})
        return result

    def _completed(self, identifier):
        job = self._observe(identifier)
        if job["status"] != "completed" or not job["result"]:
            raise ValueError("The source job must be completed successfully")
        return job

    def _observe(self, identifier):
        if not isinstance(identifier, str) or len(identifier) != 24 or any(c not in '0123456789abcdef' for c in identifier):
            raise ValueError("Invalid job ID")
        self.store.get(identifier)
        with job_lock(self.config.runtime_directory, identifier, self.config.timeout_seconds):
            return self._observe_locked(identifier)

    def _observe_locked(self, identifier):
        job = self.store.get(identifier)
        dead = worker_exited(job, process_identity, startup_expired)
        if (job['status'] == 'cancelled'
                and (job.get('result') or {}).get('intermediate_files') != 'cleaned'):
            if dead:
                value = {**(checkpoint.load(job) or {}), **(job.get('result') or {}),
                         'job_id': identifier, 'status': 'cancelled', 'success': False}
                try:
                    value = delivery.prepare_result(job, value)
                    value['cleanup_required'] = False
                    self.store.save_result(identifier, value)
                    value = delivery.finalize_result(job, value)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    value.update(cleanup_required=True, intermediate_files='cleanup_required', cleanup_error=str(exc))
                self.store.save_result(identifier, value)
                self.store.finish(identifier, value)
                job = self.store.get(identifier)
            else:
                job['result'] = {**(job.get('result') or {}), 'intermediate_files': 'cleanup_pending'}
        if job["status"] in {"queued", "running"} and dead:
            value = terminal_receipt(job)
            if value is None and (job.get('result') or {}).get('intermediate_files'):
                value = job['result']
            if value is not None:
                if value.get('intermediate_files') != 'cleaned' and not value.get('cleanup_required'):
                    value = delivery.prepare_result(job, value)
                    self.store.save_result(identifier, value)
                    value = delivery.finalize_result(job, value)
                self.store.finish(identifier,value)
            else:
                saved = checkpoint.load(job) or {}
                self.store.finish(identifier, {**saved, "job_id":identifier,"status": "interrupted", "success": False, "cleanup_required": True,
                                              "error": "Worker exited; owned process cleanup required"})
            job = self.store.get(identifier)
        if job['status'] in {'queued','running'}:
            saved = checkpoint.load(job)
            if saved:
                job['result'] = {**saved,'status':job['status'],'success':False}
        return job

    def _submit(self, operation, request):
        from .contracts import OutOfScopeError
        if operation not in {'inspect', 'analysis', 'reports'}:
            raise OutOfScopeError('Only three-point-bending post-processing jobs are accepted')
        identifier = uuid.uuid4().hex[:24]
        directory = Path(self.config.runtime_directory) / "jobs" / identifier
        directory.mkdir(parents=True, exist_ok=False)
        request = {**request, "directory": str(directory), "code_sha256": code_digest()}
        try:
            atomic_json(directory / "request.json", request)
            self.store.create(identifier, operation, request, self.config.dump())
        except (OSError, ValueError, sqlite3.Error) as exc:
            job = {'id': identifier, 'operation': operation, 'request': request, 'config': self.config.dump()}
            result = delivery.finalize_result(job, {'job_id': identifier, 'status': 'failed', 'success': False})
            if result.get('cleanup_required'):
                raise RuntimeError('Worker preparation failed; cleanup blocked: ' + result['cleanup_error']) from exc
            raise
        env = __import__('os').environ.copy()
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        env['PYTHONPATH'] = str(Path(__file__).resolve().parent.parent) + __import__('os').pathsep + env.get('PYTHONPATH', '')
        try:
            process = subprocess.Popen([sys.executable, "-B", "-m", "stiffness_post.worker", "--runtime", self.config.runtime_directory, "--job-id", identifier],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                                       cwd=self.config.runtime_directory, env=env, **hidden_process(detached=True))
        except OSError as exc:
            job = self.store.get(identifier)
            result = delivery.finalize_result(job, {'job_id':identifier,'status':'failed','success':False,
                                                   'error':'Worker start failed: '+str(exc)})
            self.store.finish(identifier, result)
            raise
        identity = process_identity(process.pid)
        if identity:
            self.store.set_owner(identifier, process.pid, identity)
        return envelope(operation, True, "queued", {"job_id": identifier, "completion_requires": "job_result.data.result stage states"})

    def _selections(self, inputs, choices):
        if not isinstance(choices, list) or len(choices) != len(inputs):
            raise ValueError("Provide one explicit selection per ODB")
        keys = {"step_name", "force_ref", "displacement_ref", "force_region", "displacement_region"}
        for item, selection in zip(inputs, choices):
            if not isinstance(selection, dict) or set(selection) != keys or any(not isinstance(value, str) or not value or any(c in value for c in '\r\n\x00') for value in selection.values()):
                raise ValueError("History/set selection is missing or ambiguous; inspect and choose explicitly")
            inventory = item['inspection']
            sets = {row['ref']: row for row in inventory['sets']}
            if selection['force_ref'] not in sets or selection['displacement_ref'] not in sets:
                raise ValueError("Selected sets are not in the inspected ODB")
            if sets[selection['force_ref']]['node_count'] != 1 or sets[selection['displacement_ref']]['node_count'] != 1:
                raise ValueError("No implicit multi-node aggregation; select a single reference-node set")
            step = next((step for step in inventory['steps'] if step['name'] == selection['step_name']), None)
            if step is None:
                raise ValueError("Selected analysis step was not inspected")
            regions = {row['name']: row for row in step['regions']}
            if selection['force_region'] not in regions or selection['displacement_region'] not in regions:
                raise ValueError("Selected history region was not inspected")
            if not {'RF3', 'CF3'} & set(regions[selection['force_region']]['outputs']) or 'U3' not in regions[selection['displacement_region']]['outputs']:
                raise ValueError("Selected histories lack force/U3")

    def _plan(self, kind, inputs, output, params, selections, source_results=None):
        location = Path(output).expanduser().resolve()
        if location.exists() or location.is_symlink() or not location.parent.is_dir():
            raise ValueError("Output directory must be new with an existing parent")
        if any(Path(item['path']).resolve().is_relative_to(location) for item in inputs):
            raise ValueError("Output cannot overlap an input")
        for item in inputs:
            if digest(item['path']) != item['sha256']:
                raise ValueError("Input changed since inspection")
        required = sum(item['size_bytes'] for item in inputs)
        parent = Path(self.config.runtime_directory)
        while not parent.exists():
            parent = parent.parent
        if shutil.disk_usage(parent).free < required * 1.2:
            raise ValueError("Not enough runtime disk space for isolated ODB snapshots")
        plan = {'kind': kind, 'inputs': inputs, 'output_dir': str(location), 'parameters': params,
                'selections': selections, 'units': dict(core.UNITS), 'code_sha256': code_digest(),
                'algorithm_sha256': digest(Path(__file__).with_name('native') / 'legacy_post.py'),
                'template_sha256': digest(REPORTS / '三杆弯模板.pptx'), 'configuration': self.config.dump(),
                'source_results': source_results}
        plan['plan_id'] = token(plan)
        return plan

    def _validate_plan(self, plan, kind):
        if not isinstance(plan, dict) or set(plan) != PLAN_FIELDS or plan['plan_id'] != token(plan) or plan['kind'] != kind:
            raise ValueError("Plan has changed or is invalid")
        if core.parameters(plan['parameters']) != plan['parameters'] or plan['units'] != core.UNITS:
            raise ValueError("Only the unchanged algorithm with N/mm/ms units is supported")
        if kind == 'analysis' and self._inputs([item['path'] for item in plan['inputs']]) != plan['inputs']:
            raise ValueError('Input manifest changed or is invalid')
        current = self._plan(kind, plan['inputs'], plan['output_dir'], plan['parameters'], plan['selections'], plan['source_results'])
        if current != plan:
            raise ValueError("Inputs, code, configuration or template changed; create and confirm a new plan")
        if kind == 'reports':
            source_job = self._observe(plan['source_results']['job_id'])
            checkpoint.source_ready(source_job)
            if checkpoint.source_manifest(source_job) != plan['source_results']:
                raise ValueError('Report source differs from the registered numerical data or media')
        if len(plan['inputs']) != len(plan['selections']):
            raise ValueError("Missing per-input selections")
        return json.loads(json.dumps(plan))
