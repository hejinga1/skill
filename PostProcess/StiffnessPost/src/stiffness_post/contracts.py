"""Shared schema for CLI/MCP/API; no native-script or arbitrary-command arguments."""
import copy


def spec(name, properties, required=()):
    return {"name": "stiffness_" + name, "description": name.replace('_', ' '),
            "inputSchema": {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}}


def field(kind, default=...):
    result = {"type": kind}
    if default is not ...:
        result['default'] = default
    return result


TOOLS = [
    spec('runtime_info', {}),
    spec('inspect_odb', {'input_files': field('array'), 'parameters': field('object', {})}, ('input_files',)),
    spec('plan_analysis', {'inspection_job_id': field('string'), 'output_dir': field('string'),
        'parameters': field('object', {}), 'selections': field('array', [])}, ('inspection_job_id','output_dir')),
    spec('run_analysis', {'plan': field('object'), 'confirmed': field('boolean', False)}, ('plan',)),
    spec('plan_reports', {'source_job_id': field('string'), 'output_dir': field('string')}, ('source_job_id','output_dir')),
    spec('run_reports', {'plan': field('object'), 'confirmed': field('boolean', False)}, ('plan',)),
    spec('job_status', {'job_id': field('string')}, ('job_id',)),
    spec('job_result', {'job_id': field('string')}, ('job_id',)),
    spec('job_log', {'job_id': field('string'), 'lines': field('integer',100)}, ('job_id',)),
    spec('recover_job', {'job_id': field('string'), 'confirmed': field('boolean',False)}, ('job_id',)),
    spec('cancel_job', {'job_id': field('string')}, ('job_id',)),
]
MAP = {value['name'].removeprefix('stiffness_'): value for value in TOOLS}


def validate(name, args):
    name = name.removeprefix('stiffness_')
    if name not in MAP or not isinstance(args, dict):
        raise ValueError('Unknown operation or arguments must be an object')
    schema = MAP[name]['inputSchema']
    if set(args) - set(schema['properties']) or set(schema['required']) - set(args):
        raise ValueError('Unknown or missing arguments')
    result = {}
    for key, definition in schema['properties'].items():
        if key not in args and 'default' not in definition:
            continue
        value = args.get(key, definition.get('default'))
        kind = {str:'string',dict:'object',list:'array',bool:'boolean',int:'integer'}.get(type(value))
        if kind != definition['type']:
            raise ValueError('Invalid type for ' + key)
        result[key] = copy.deepcopy(value)
    if 'lines' in result and not 1 <= result['lines'] <= 2000:
        raise ValueError('lines must be in 1..2000')
    return result
