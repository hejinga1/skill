"""Shared schema for CLI/MCP/API; no native-script or arbitrary-command arguments."""
import copy


SCOPE = 'three_point_bending_postprocessing'


class OutOfScopeError(ValueError):
    code = 'OUT_OF_SCOPE'


def spec(name, properties, required=()):
    descriptions = {'inspect_odb':'只读检查 ODB 求解状态、分析错误/警告和历史输出，诊断不明不准入',
                    'plan_analysis':'仅使用通过 ODB 求解诊断检查的输入制定分析计划',
                    'plan_reports':'仅使用带有效 ODB 诊断和绑定摘要的数值重建报告计划'}
    return {"name": "stiffness_" + name, "description": '仅三杆弯仿真后处理；无 GUI；' + descriptions.get(name,name.replace('_', ' ')),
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
    if name not in MAP:
        raise OutOfScopeError('Only three-point-bending ODB inspection, result validation, stiffness analysis, reporting and owned-job cleanup are supported')
    if not isinstance(args, dict):
        raise ValueError('Arguments must be an object')
    schema = MAP[name]['inputSchema']
    if set(args) - set(schema['properties']):
        raise OutOfScopeError('Unsupported task/arguments; no GUI, arbitrary scripts, modelling, meshing, solving or HPC operations are accepted')
    if set(schema['required']) - set(args):
        raise ValueError('Missing arguments')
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
