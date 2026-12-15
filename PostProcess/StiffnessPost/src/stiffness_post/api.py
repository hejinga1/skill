"""Local standard API for inspected/confirmed stiffness workflows."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from .config import Config
from . import core, checkpoint
from .executor import code_digest, digest, REPORTS
from .store import Store, TERMINAL, startup_expired, terminal_receipt
from .util import atomic_json, hidden_process, process_identity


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
        from .contracts import TOOLS, validate
        try:
            args = validate(name, {} if arguments is None else arguments)
            if name == "runtime_info":
                return envelope(name, True, "configured" if self.config.abaqus_executable else "needs_configuration",
                    {"units": dict(core.UNITS), "config": self.config.dump(), "native_verified": False, "tools": len(TOOLS)})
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
                if not job['result'] or not job['result'].get('results_path'):
                    raise ValueError('Use registered numerical results for report rebuilding')
                path = Path(job["result"]["results_path"])
                if digest(path) != job['result'].get('results_sha256'):
                    raise ValueError('Registered numerical results changed; report rebuilding is refused')
                media = {}
                for item in job['result'].get('items',[]):
                    media.update(item.get('media_sha256',{}))
                if any(digest(location) != expected for location,expected in media.items()):
                    raise ValueError('Registered animation changed; report rebuilding is refused')
                saved_parameters = core.parameters(json.loads(path.read_text(encoding='utf-8'))['parameters'])
                plan = self._plan("reports", [], args["output_dir"], saved_parameters, [],
                                  {"job_id": job['id'], "path": str(path), "sha256": digest(path), "media_sha256": media})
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
                if (job['result'] or {}).get('cleanup_required'):
                    from .worker import recover
                    from .util import file_lock
                    with file_lock(Path(self.config.runtime_directory)/'native.lock',self.config.timeout_seconds):
                        recover(job['request']['directory'])
                        result=dict(job['result']);result['cleanup_required']=False
                        atomic_json(Path(job['request']['directory'])/'result.json',result)
                        self.store.finish(job['id'],result)
                return envelope(name,True,'recovered',{'job_id':job['id'],'cleanup_required':False})
            if name in {"job_status", "job_result", "job_log", "cancel_job"}:
                job = self._observe(args["job_id"])
                if name == "cancel_job":
                    return envelope(name, True, "requested", {"cancel_requested": self.store.cancel(job["id"]), "job_id": job["id"]})
                if name == "job_log":
                    folder = Path(job["request"]["directory"])
                    logs = {}
                    for path in folder.rglob("*.log"):
                        with path.open("rb") as stream:
                            stream.seek(max(0, path.stat().st_size - 512000))
                            logs[str(path.relative_to(folder))] = '\n'.join(stream.read().decode('utf-8', 'replace').splitlines()[-args["lines"]:])
                    return envelope(name, True, "read", {"logs": logs})
                return envelope(name, True, job["status"], {"job_id": job["id"], "result": job["result"]})
            raise ValueError("Unknown operation")
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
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
        job = self.store.get(identifier)
        dead = (job['owner_pid'] and process_identity(job['owner_pid']) != job['owner_identity']) or (not job['owner_pid'] and startup_expired(job))
        if job["status"] in {"queued", "running"} and dead:
            value = terminal_receipt(job)
            if value is not None:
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
        identifier = uuid.uuid4().hex[:24]
        directory = Path(self.config.runtime_directory) / "jobs" / identifier
        directory.mkdir(parents=True, exist_ok=False)
        request = {**request, "directory": str(directory), "code_sha256": code_digest()}
        atomic_json(directory / "request.json", request)
        self.store.create(identifier, operation, request, self.config.dump())
        env = __import__('os').environ.copy()
        env['PYTHONPATH'] = str(Path(__file__).resolve().parent.parent) + __import__('os').pathsep + env.get('PYTHONPATH', '')
        try:
            with (directory / "worker.log").open("ab") as log:
                process = subprocess.Popen([sys.executable, "-m", "stiffness_post.worker", "--runtime", self.config.runtime_directory, "--job-id", identifier],
                                           stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, cwd=directory, env=env, **hidden_process(detached=True))
        except OSError as exc:
            self.store.finish(identifier, {'job_id':identifier,'status':'failed','success':False,'error':'Worker start failed: '+str(exc)})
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
            if not source_job['result'] or source_job['result'].get('results_path') != plan['source_results']['path']:
                raise ValueError('Report source is not the registered numerical result')
            if source_job['result'].get('results_sha256') != plan['source_results']['sha256']:
                raise ValueError('Report source digest differs from the committed numerical result')
            expected_media = {}
            for item in source_job['result'].get('items',[]):
                expected_media.update(item.get('media_sha256',{}))
            if plan['source_results'].get('media_sha256') != expected_media or any(digest(path) != value for path,value in expected_media.items()):
                raise ValueError('Committed animation media changed')
            if not plan['source_results'] or digest(plan['source_results']['path']) != plan['source_results']['sha256']:
                raise ValueError("Saved numerical/report source changed")
        if len(plan['inputs']) != len(plan['selections']):
            raise ValueError("Missing per-input selections")
        return json.loads(json.dumps(plan))
