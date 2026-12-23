# -*- coding: utf-8 -*-
"""Abaqus Python 2/3 bridge around the byte-preserved legacy algorithm."""
from __future__ import unicode_literals
import io
import json
import math
import os
import re
import runpy
import sys
import traceback

try:
    _NUMERIC_TYPES = (int, float, long)
except NameError:
    _NUMERIC_TYPES = (int, float)


def _resource_directory():
    """Locate sibling resources when Abaqus executes this file without __file__."""
    candidates = [globals().get('__file__')] + list(sys.argv)
    for candidate in candidates:
        if not candidate:
            continue
        path = os.path.abspath(str(candidate))
        if os.path.basename(path).lower() in {'bridge.py', 'run.py'} and os.path.isfile(path):
            return os.path.dirname(path)
    raise RuntimeError('Cannot locate stiffness native resources from the Abaqus script path')


def _load_namespace(path, name):
    """Execute into a persistent namespace without inheriting caller future flags."""
    namespace = {'__name__': name, '__file__': path}
    with open(path, 'rb') as stream:
        code = compile(stream.read(), path, 'exec', 0, True)
    eval(code, namespace)
    return namespace


def _isfinite(value):
    return not math.isnan(value) and not math.isinf(value)


_RESOURCE_DIRECTORY = _resource_directory()
_DIAGNOSTICS = _load_namespace(os.path.join(_RESOURCE_DIRECTORY, 'diagnostics.py'),
                               'stiffness_diagnostics')


def load_legacy():
    return _load_namespace(os.path.join(_RESOURCE_DIRECTORY, 'legacy_post.py'), 'stiffness_legacy')


def install_safe_curve_export(legacy, native_directory):
    """Keep entity names out of filenames without modifying the source algorithm."""
    function = legacy.get('stiffness_post', legacy['export_curve_excel'])
    namespace = getattr(function, '__globals__', getattr(function, 'func_globals', None))
    root = os.path.normcase(os.path.realpath(os.path.abspath(native_directory)))
    if namespace.get('_stiffness_curve_root') is not None:
        if namespace['_stiffness_curve_root'] != root:
            raise ValueError('Curve exporter is already bound to a different task')
        return
    original_export = namespace['export_curve_excel']
    original_write = namespace['_write_curve_xlsx']
    prefix = b'stiffness' if isinstance(root, bytes) else 'stiffness'
    filename = b'stiffness_FU_curve.xlsx' if isinstance(root, bytes) else 'stiffness_FU_curve.xlsx'
    expected = os.path.normcase(os.path.join(root, filename))
    def scoped_write(path, *args):
        suffix = b'.tmp' if isinstance(path, bytes) else '.tmp'
        if os.path.normcase(os.path.abspath(path)) != expected:
            raise ValueError('Curve export is outside the registered task artifact')
        for candidate in (path, path + suffix):
            if os.path.normcase(os.path.realpath(candidate)) != os.path.normcase(os.path.abspath(candidate)):
                raise ValueError('Curve export target or temporary file is a link')
        return original_write(path, *args)
    def scoped_export(name, outpath, calculated, force_output='RF3'):
        if os.path.normcase(os.path.realpath(os.path.abspath(outpath))) != root:
            raise ValueError('Curve export directory differs from the registered task')
        return original_export(prefix, root, calculated, force_output)
    namespace.update(export_curve_excel=scoped_export, _write_curve_xlsx=scoped_write, _stiffness_curve_root=root)


def sets_inventory(odb, legacy):
    rows = []
    containers = [('assembly', odb.rootAssembly.nodeSets)]
    for name in list(odb.rootAssembly.instances.keys()):
        containers.append((str(name), odb.rootAssembly.instances[name].nodeSets))
    for scope, repository in containers:
        for name in list(repository.keys()):
            nodes = legacy['_flatten_nodes'](repository[name].nodes)
            rows.append({'ref': scope + ':' + str(name), 'name': str(name), 'scope': scope,
                         'node_count': len(nodes), 'identities': [(str(getattr(node, 'instanceName', '') or (scope if scope != 'assembly' else '')).upper(), int(node.label)) for node in nodes]})
    return rows


def inspect(odb, params, legacy):
    validation = _DIAGNOSTICS['inspect_odb_diagnostics'](odb)
    sets = sets_inventory(odb, legacy)
    steps = []
    for name in list(odb.steps.keys()):
        step = odb.steps[name]
        steps.append({'name': str(name), 'frame_count': len(step.frames), 'regions': [
            {'name': str(key), 'outputs': [str(value).upper() for value in list(step.historyRegions[key].historyOutputs.keys())]}
            for key in list(step.historyRegions.keys())]})
    proposed = None
    error = ''
    try:
        selected = legacy['_select_history_outputs'](
            odb,
            legacy['_abaqus_text'](params.get('step_name', '')),
            legacy['_abaqus_text'](params.get('node_set', 'REF-LOADROD')),
            legacy['_abaqus_text'](params.get('displacement_node_set', '')),
        )
        force = [row for row in sets if row['name'].upper() == selected['force_node_set'].upper()]
        displacement = [row for row in sets if row['name'].upper() == selected['displacement_node_set'].upper()]
        if len(force) != 1 or len(displacement) != 1 or force[0]['node_count'] != 1 or displacement[0]['node_count'] != 1:
            raise ValueError('Choose a qualified single-reference-node set; no implicit multi-node aggregation')
        step = odb.steps[legacy['_abaqus_text'](selected['step_name'])]
        rf_candidates = legacy['_history_output_candidates'](step, 'RF3', force[0]['name'], force[0]['identities'])
        if len([candidate for candidate in rf_candidates if candidate[0] > 0]) > 1:
            raise ValueError('RF3 region choice is ambiguous before CF3 fallback; explicit selection required')
        for variable, row in ((selected['force_output'], force[0]), ('U3', displacement[0])):
            candidates = legacy['_history_output_candidates'](step, variable, row['name'], row['identities'])
            if len([candidate for candidate in candidates if candidate[0] > 0]) != 1:
                raise ValueError('History region is ambiguous; explicit region selection required')
        require_history_identity(selected['force_region_key'], selected['force_region'], force[0])
        require_history_identity(selected['displacement_region_key'], selected['displacement_region'], displacement[0])
        proposed = {'step_name': str(selected['step_name']), 'force_ref': force[0]['ref'], 'displacement_ref': displacement[0]['ref'],
                    'force_region': selected['force_region_key'], 'displacement_region': selected['displacement_region_key']}
    except Exception as exc:
        error = str(exc)
    if validation['status'] != 'passed':
        proposed = None
        error = '; '.join(validation['reasons'])
    return {'sets': sets, 'steps': steps,
            'selection_status': ('ready' if proposed else 'requires_selection') if validation['status'] == 'passed' else 'blocked',
            'proposed_selection': proposed, 'selection_error': error, 'result_validation': validation,
            'units_assumed': {'force': 'N', 'length': 'mm', 'time': 'ms'}}


def history_node_identity(region_key, region):
    """Prefer ODB HistoryPoint identity; only an exact canonical node key can fill missing metadata."""
    text = str(region_key)
    matched = re.match(r'^Node\s+(.+)\.([1-9][0-9]*)$', text, re.IGNORECASE)
    key_identity = (matched.group(1).upper(), int(matched.group(2))) if matched and matched.end() == len(text) else None
    point = getattr(region, 'point', None)
    node = getattr(point, 'node', None) if point is not None else None
    if node is not None:
        label = int(node.label)
        if label <= 0:
            raise ValueError('Invalid history point node identity')
        instance = str(getattr(node, 'instanceName', '') or '')
        if not instance:
            instance_object = getattr(point, 'instance', None)
            instance = str(getattr(instance_object, 'name', '') or '')
        if instance:
            identity = (instance.upper(), label)
            if key_identity is not None and identity != key_identity:
                raise ValueError('History point and region key node identities disagree')
            return identity
        if key_identity is not None and key_identity[1] == label:
            return key_identity
        raise ValueError('History point instance identity cannot be proved')
    if key_identity is None:
        raise ValueError('History region node identity cannot be proved')
    return key_identity


def require_history_identity(region_key, region, node_set):
    identities = node_set['identities']
    if len(identities) != 1:
        raise ValueError('Require one selected node identity')
    instance, label = identities[0]
    instance = str(instance or ('ASSEMBLY' if node_set['scope'] == 'assembly' else node_set['scope'])).upper()
    expected = (instance, int(label))
    actual = history_node_identity(region_key, region)
    if actual != expected:
        raise ValueError('History region instance/node identity differs from the selected set')


def exact_selection(odb, selection, legacy):
    inventory = sets_inventory(odb, legacy)
    force_sets = [row for row in inventory if row['ref'] == selection['force_ref']]
    displacement_sets = [row for row in inventory if row['ref'] == selection['displacement_ref']]
    if len(force_sets) != 1 or len(displacement_sets) != 1 or force_sets[0]['node_count'] != 1 or displacement_sets[0]['node_count'] != 1:
        raise ValueError('Selection requires unique single-reference-node sets')
    force_set, displacement_set = force_sets[0], displacement_sets[0]
    step_name = legacy['_abaqus_text'](selection['step_name'])
    force_region_key = legacy['_abaqus_text'](selection['force_region'])
    displacement_region_key = legacy['_abaqus_text'](selection['displacement_region'])
    step = odb.steps[step_name]
    force = step.historyRegions[force_region_key]
    displacement = step.historyRegions[displacement_region_key]
    require_history_identity(force_region_key, force, force_set)
    require_history_identity(displacement_region_key, displacement, displacement_set)
    key = legacy['_history_output_key'](force.historyOutputs, 'RF3')
    output = legacy['_abaqus_text']('RF3')
    if key is None or legacy['_history_output_is_zero'](force.historyOutputs[key]):
        alternate = legacy['_history_output_key'](force.historyOutputs, 'CF3')
        if alternate is not None:
            key, output = alternate, legacy['_abaqus_text']('CF3')
    u3 = legacy['_history_output_key'](displacement.historyOutputs, 'U3')
    if key is None or u3 is None:
        raise ValueError('Selected regions lack RF3/CF3 or U3; inspect/select again')
    return {'step_name': step_name, 'force_region_key': force_region_key, 'force_region': force,
            'force_key': key, 'force_output': output, 'force_node_set': legacy['_abaqus_text'](force_set['name']),
            'displacement_region_key': displacement_region_key, 'displacement_region': displacement,
            'u3_key': u3, 'displacement_node_set': legacy['_abaqus_text'](displacement_set['name']),
            'u3_range': legacy['_output_value_range'](displacement.historyOutputs[u3])}


def require_finite_history(data):
    for item in data:
        if len(item) >= 2:
            values = (float(item[0]), float(item[1]))
            if not all(_isfinite(value) for value in values):
                raise _DIAGNOSTICS['ODBValidationError']('History time and force values must be finite (non-finite time/force)')


def require_finite_result(value):
    summary = value.get('summary')
    if not isinstance(summary, dict):
        raise _DIAGNOSTICS['ODBValidationError']('Native result summary must be an object')
    optional_peaks = ('cracking_limit_force_n', 'cracking_peak_time', 'cracking_peak_displacement_mm')
    for key in optional_peaks:
        number = summary.get(key)
        if number is not None and (type(number) not in _NUMERIC_TYPES or not _isfinite(number)):
            raise _DIAGNOSTICS['ODBValidationError']('Native peak value must be finite or None: ' + key)
    for key in ('cutoff_frequency_hz', 'intercept'):
        number = summary.get(key, 0)
        if type(number) not in _NUMERIC_TYPES or not _isfinite(number):
            raise _DIAGNOSTICS['ODBValidationError']('Native numerical value must be finite: ' + key)
    history = value.get('history_data')
    if not isinstance(history, (list, tuple)) or not history:
        raise _DIAGNOSTICS['ODBValidationError']('Native result history is incomplete')
    for row in history:
        if (not isinstance(row, (list, tuple)) or len(row) != 5
                or any(type(number) not in _NUMERIC_TYPES or not _isfinite(number) for number in row[:4])):
            raise _DIAGNOSTICS['ODBValidationError']('Native history values must be finite')


def write(path, value):
    if value.get('success') is not True or 'inspection' in value:
        text = json.dumps(value, ensure_ascii=False, allow_nan=False,
                          default=lambda item: float(item) if hasattr(item, '__float__') else str(item))
    else:
        require_finite_result(value)
        text = json.dumps(value, ensure_ascii=False, allow_nan=False,
                          default=lambda item: float(item) if hasattr(item, '__float__') else str(item))
    if not isinstance(text, type(u'')):
        text = text.decode('utf-8')
    with io.open(path, 'w', encoding='utf-8') as stream:
        stream.write(text)


def main():
    arguments = sys.argv[1:]
    if '--' in arguments:
        arguments = arguments[arguments.index('--') + 1:]
    path = next((value for value in arguments if os.path.basename(str(value)).lower() in ('request.json', 'request.jso') and os.path.isfile(value)), None)
    if path is None:
        path = next((value for value in arguments if str(value).lower().endswith('.json') and os.path.isfile(value)), None)
    if path is None:
        raise RuntimeError('No request.json argument was provided to the Abaqus bridge: ' + repr(sys.argv))
    with io.open(path, 'r', encoding='utf-8-sig') as stream:
        request = json.load(stream)
    result = {'success': False, 'job_id': request['job_id'], 'input_sha256': request['input_sha256'],
              'algorithm_sha256': request['algorithm_sha256']}
    legacy = load_legacy()
    params = request['parameters']
    g = legacy['stiffness_post'].__globals__
    try:
        if request['action'] == 'inspect':
            odb = legacy['session'].openOdb(legacy['_abaqus_text'](request['input_path']), readOnly=True)
            try:
                result['inspection'] = inspect(odb, params, legacy)
                result['success'] = True
            finally:
                odb.close()
        else:
            selection = request['selection']
            validation = {}
            def checked_selection(odb, *unused):
                checked = _DIAGNOSTICS['inspect_odb_diagnostics'](odb)
                _DIAGNOSTICS['require_odb_validation'](checked)
                validation.update(checked)
                history_regions = odb.steps[legacy['_abaqus_text'](selection['step_name'])].historyRegions
                for output_key in ('RF3', 'CF3', 'U3'):
                    for region_key in list(history_regions.keys()):
                        region = history_regions[region_key]
                        output = legacy['_history_output_key'](region.historyOutputs, output_key)
                        if output is not None:
                            require_finite_history(region.historyOutputs[output].data)
                install_safe_curve_export(legacy, legacy['_abaqus_text'](request['output_dir']))
                return exact_selection(odb, selection, legacy)
            g['_select_history_outputs'] = checked_selection
            peak_function = legacy['_initial_linear_peak']
            peak_code = getattr(peak_function, '__code__', getattr(peak_function, 'func_code', None))
            source = os.path.join(_RESOURCE_DIRECTORY, 'legacy_post.py')
            with io.open(source, 'r', encoding='utf-8') as stream:
                fallback_lines = set(index + 1 for index, line in enumerate(stream) if line.strip() == 'return series[fallback_index]')
            trace = {'fallback': None}
            def tracked_peak(data):
                require_finite_history(data)
                previous = sys.getprofile()
                def profiler(frame, event, value):
                    if frame.f_code is peak_code and event == 'return':
                        trace['fallback'] = frame.f_lineno in fallback_lines
                    if previous:
                        previous(frame, event, value)
                sys.setprofile(profiler)
                try:
                    return peak_function(data)
                finally:
                    sys.setprofile(previous)
            g['_initial_linear_peak'] = tracked_peak
            original_writer = legacy['_write_result_json']
            def tagged_writer(destination, value):
                value = dict(value)
                value.update(job_id=request['job_id'], input_sha256=request['input_sha256'], algorithm_sha256=request['algorithm_sha256'])
                value['odb_validation'] = dict(validation)
                value['summary']['peak_is_fallback'] = trace['fallback']
                require_finite_result(value)
                original_writer(destination, value)
            g['_write_result_json'] = tagged_writer
            value = legacy['stiffness_post'](legacy['_abaqus_text'](request['input_path']), legacy['_abaqus_text'](request['output_dir']),
                legacy['_abaqus_text'](params['node_set']), legacy['_abaqus_text'](selection['step_name']),
                params['cutoff_frequency_khz'], legacy['_abaqus_text'](params['displacement_node_set']),
                params['fit_start_force_n'], params['fit_end_force_n'], legacy['_abaqus_text'](request['numeric_path']))
            value['summary']['peak_is_fallback'] = trace['fallback']
            result.update(value)
            result['odb_validation'] = dict(validation)
            result['success'] = True
    except Exception as exc:
        result['error'] = str(exc)
        result['error_code'] = getattr(exc, 'code', 'NATIVE_FAILED')
        result['traceback'] = traceback.format_exc()
    write(request['result_path'], result)


if __name__ == '__main__':
    main()
