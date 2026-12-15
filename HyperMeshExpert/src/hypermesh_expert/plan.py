"""Deterministic script-plan freezing; never executes or starts software."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .config import ConfigError, _local_path

PLAN_FORMAT = 1
_MAX_SCRIPT_BYTES = 1024 * 1024
_SPEC_FIELDS = {'script', 'inputs', 'parameters', 'outputs', 'acceptance',
                'resources', 'api_commands', 'note'}


class PlanError(ValueError):
    pass


def _iso_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8')


def compute_plan_sha(plan):
    body = {key: value for key, value in plan.items() if key != 'plan_sha256'}
    return hashlib.sha256(_canonical(body)).hexdigest()


def verify_plan_sha(plan):
    stored = plan.get('plan_sha256')
    return isinstance(stored, str) and stored == compute_plan_sha(plan)


def _resolve(value, base, field):
    try:
        path = _local_path(value, base, field)
    except ConfigError as exc:
        raise PlanError(str(exc)) from exc
    if path is None:
        raise PlanError(field + ': a local path is required')
    return path


def _json_object(value, field):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PlanError(field + ': expected a JSON object')
    try:
        json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise PlanError(field + ': must be JSON-serializable') from exc
    if any(not isinstance(key, str) for key in value):
        raise PlanError(field + ': keys must be strings')
    return value


def _script(spec, base):
    script = spec.get('script')
    if not isinstance(script, dict) or set(script) - {'path', 'text'}:
        raise PlanError('script: provide an object with exactly one of path or text')
    has_path = 'path' in script and isinstance(script['path'], str) and script['path'].strip()
    has_text = 'text' in script
    if has_path == has_text:
        raise PlanError('script: provide exactly one of path or text')
    if has_path:
        origin = _resolve(script['path'], base, 'script.path')
        if not origin.is_file():
            raise PlanError('script.path: not an existing file')
        raw = origin.read_bytes()
        extension = origin.suffix or '.tcl'
    else:
        text = script['text']
        if not isinstance(text, str) or not text.strip():
            raise PlanError('script.text: non-empty string required')
        raw = text.encode('utf-8')
        origin, extension = None, '.tcl'
    if len(raw) > _MAX_SCRIPT_BYTES:
        raise PlanError('script: exceeds 1 MiB freeze limit')
    try:
        content = raw.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise PlanError('script: must be UTF-8 text') from exc
    return {'source': 'file' if has_path else 'inline',
            'origin': str(origin) if origin is not None else None,
            'extension': extension, 'sha256': hashlib.sha256(raw).hexdigest(),
            'bytes': len(raw), 'content': content}


def _inputs(spec, base):
    values = spec.get('inputs', [])
    if not isinstance(values, list):
        raise PlanError('inputs: expected a list of local paths')
    resolved, seen = [], set()
    for index, value in enumerate(values):
        path = _resolve(value, base, f'inputs[{index}]')
        if not path.is_file():
            raise PlanError(f'inputs[{index}]: not an existing file')
        if path in seen:
            raise PlanError(f'inputs[{index}]: duplicate input path')
        seen.add(path)
        raw = path.read_bytes()
        resolved.append({'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest(),
                         'bytes': len(raw), 'readonly': True})
    return resolved


def _outputs(spec, base):
    values = spec.get('outputs')
    if not isinstance(values, list) or not values:
        raise PlanError('outputs: at least one new output path is required')
    resolved, seen = [], set()
    for index, value in enumerate(values):
        if isinstance(value, str):
            value = {'path': value}
        if not isinstance(value, dict) or set(value) - {'path', 'description'}:
            raise PlanError(f'outputs[{index}]: expected a path string or {{path, description}}')
        path = _resolve(value.get('path'), base, f'outputs[{index}].path')
        if os.path.lexists(path):
            raise PlanError(f'outputs[{index}]: output already exists: {path}')
        if path in seen:
            raise PlanError(f'outputs[{index}]: duplicate output path')
        seen.add(path)
        description = value.get('description')
        if description is not None and not isinstance(description, str):
            raise PlanError(f'outputs[{index}].description: expected a string')
        resolved.append({'path': str(path), 'description': description, 'must_not_exist': True})
    return resolved


def _acceptance(spec):
    values = spec.get('acceptance')
    if not isinstance(values, list) or not values:
        raise PlanError('acceptance: at least one explicit criterion is required')
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise PlanError('acceptance: criteria must be non-empty strings')
    return list(values)


def _api_commands(spec, evidence):
    values = spec.get('api_commands', [])
    if not isinstance(values, list):
        raise PlanError('api_commands: expected a list of command names')
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise PlanError('api_commands: entries must be non-empty strings')
    if len(set(values)) != len(values):
        raise PlanError('api_commands: duplicate command name')
    if values:
        if not evidence:
            raise PlanError('api_commands: resolved signature evidence is missing; build the API index first')
        names = [item.get('name') for item in evidence]
        if sorted(names) != sorted(values):
            raise PlanError('api_commands: signature evidence does not match the requested commands')
    return list(values), list(evidence or [])


def plan_from_spec(spec, base_dir, declared_version, api_evidence=None):
    """Freeze an explicit spec into a deterministic, SHA-bound plan."""
    if not isinstance(spec, dict):
        raise PlanError('spec: expected a JSON object')
    unknown = set(spec) - _SPEC_FIELDS
    if unknown:
        raise PlanError('spec: unknown fields: ' + ', '.join(sorted(unknown)))
    base = Path(base_dir).resolve()
    note = spec.get('note')
    if note is not None and not isinstance(note, str):
        raise PlanError('note: expected a string')
    commands, evidence = _api_commands(spec, api_evidence)
    plan = {
        'plan_format': PLAN_FORMAT,
        'hypermesh_version': declared_version,
        'created_at': _iso_now(),
        'script': _script(spec, base),
        'inputs': _inputs(spec, base),
        'outputs': _outputs(spec, base),
        'parameters': _json_object(spec.get('parameters'), 'parameters'),
        'resources': _json_object(spec.get('resources'), 'resources'),
        'acceptance': _acceptance(spec),
        'api_commands': commands,
        'api_evidence': evidence,
        'note': note,
    }
    plan['plan_sha256'] = compute_plan_sha(plan)
    return plan


def verify_frozen(plan):
    """Return drift issues between a frozen plan and the current filesystem."""
    issues = []
    if not verify_plan_sha(plan):
        issues.append('plan_sha256 mismatch')
    script = plan.get('script') or {}
    content = script.get('content')
    if not isinstance(content, str):
        issues.append('script content missing')
    elif hashlib.sha256(content.encode('utf-8')).hexdigest() != script.get('sha256'):
        issues.append('script content does not match frozen sha256')
    for item in plan.get('inputs', []):
        path = Path(item.get('path', ''))
        if not path.is_file():
            issues.append('missing input: ' + str(path))
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() != item.get('sha256'):
            issues.append('input changed: ' + str(path))
    for item in plan.get('outputs', []):
        if os.path.lexists(item.get('path', '')):
            issues.append('declared output already exists: ' + str(item.get('path')))
    return issues
