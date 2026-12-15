# -*- coding: utf-8 -*-
"""Abaqus ODB 支反力刚度提取脚本。

读取 U3 与 RF3/CF3，先对实际使用的力分量做 Butterworth 滤波，再将 U3
与滤波力按时间配对，在 t=0 至滤波力峰值时刻内做最小二乘直线拟合。
"""

from abaqus import *
from abaqusConstants import *
from caeModules import *
import io
import json
import os
import re
import sys
import traceback

try:
    import __builtin__ as _python_builtins
except ImportError:
    import builtins as _python_builtins

try:
    text_type = unicode
except NameError:
    text_type = str


def _abaqus_text(value):
    """将 JSON Unicode 转为 Abaqus 2022 API 可接受的本地字节串。"""
    if value is None:
        return ''
    if sys.version_info[0] < 3 and isinstance(value, text_type):
        encoding = sys.getfilesystemencoding() or 'mbcs'
        return value.encode(encoding, 'replace')
    return str(value)


def _unicode_repr(value):
    """返回可由 io.open 写入的 Unicode，同时兼容 Abaqus Python 2。"""
    value_repr = repr(value)
    if isinstance(value_repr, text_type):
        return value_repr
    return value_repr.decode('utf-8', 'replace')


def _write_result_json(result_path, result):
    result_text = json.dumps(
        result,
        ensure_ascii=False,
        default=lambda value: float(value)
        if hasattr(value, '__float__')
        else _abaqus_text(value),
    )
    if not isinstance(result_text, text_type):
        result_text = result_text.decode('utf-8', 'replace')
    with io.open(result_path, 'w', encoding='utf-8') as result_file:
        result_file.write(result_text)


def _repository_keys(repository):
    """兼容 Abaqus Python 2/3 Repository 的 keys() 返回类型。"""
    return list(repository.keys())


def _history_output_key(history_outputs, variable_name):
    variable_name = variable_name.upper()
    for key in _repository_keys(history_outputs):
        if str(key).upper() == variable_name:
            return key
    return None


def _flatten_nodes(items):
    """展开装配节点集可能包含的 OdbMeshNodeArray 元组。"""
    result = []
    try:
        iterator = iter(items)
    except TypeError:
        return result

    for item in iterator:
        if hasattr(item, 'label'):
            result.append(item)
        else:
            result.extend(_flatten_nodes(item))
    return result


def _all_node_sets(odb_object):
    """收集装配级和实例级节点集，返回 [(名称, 节点列表)]。

    Abaqus 中节点集既可能挂在 rootAssembly 上，也可能挂在某个 instance 上
    （如 Node PART-1-1.REF-LOADROD），只查装配级会漏掉后者。
    """
    root_assembly = odb_object.rootAssembly
    collected = []
    for name in _repository_keys(root_assembly.nodeSets):
        collected.append((str(name), root_assembly.nodeSets[name].nodes))

    instances = getattr(root_assembly, 'instances', None)
    if instances is not None:
        for instance_key in _repository_keys(instances):
            instance_sets = getattr(instances[instance_key], 'nodeSets', None)
            if instance_sets is None:
                continue
            for name in _repository_keys(instance_sets):
                collected.append((str(name), instance_sets[name].nodes))
    return collected


def _target_node_identities(odb_object, node_set_name):
    if not node_set_name:
        return [], None

    wanted = str(node_set_name).upper()
    matched_names = []
    identities = []
    for name, nodes in _all_node_sets(odb_object):
        if str(name).upper() != wanted:
            continue
        matched_names.append(str(name))
        for node in _flatten_nodes(nodes):
            instance_name = getattr(node, 'instanceName', '')
            identities.append((str(instance_name).upper(), int(node.label)))
    if not matched_names:
        return [], None
    return identities, matched_names[0]


def _history_region_score(region_key, region, node_set_name, identities):
    region_text = '{} {}'.format(region_key, getattr(region, 'description', '')).upper()
    score = 0
    if node_set_name and str(node_set_name).upper() in region_text:
        score += 1000

    for instance_name, label in identities:
        label_pattern = r'(^|[^0-9]){}([^0-9]|$)'.format(label)
        if re.search(label_pattern, region_text):
            score += 10
            if instance_name and instance_name in region_text:
                score += 100
    return score


def _selected_step_names(odb_object, requested_step_name):
    step_names = _repository_keys(odb_object.steps)
    if not step_names:
        raise ValueError('ODB中没有分析步。')

    if requested_step_name:
        selected_names = [
            name for name in step_names
            if str(name).upper() == str(requested_step_name).upper()
        ]
        if not selected_names:
            raise ValueError(
                '未找到分析步 {}，可用分析步：{}'.format(
                    requested_step_name,
                    ', '.join(str(name) for name in step_names),
                )
            )
        return selected_names
    return list(reversed(step_names))


def _output_value_range(history_output):
    values = [float(item[1]) for item in history_output.data if len(item) >= 2]
    if not values:
        return 0.0
    return _python_builtins.max(values) - _python_builtins.min(values)


def _history_output_candidates(step, variable_name, node_set_name, identities):
    candidates = []
    for region_key in _repository_keys(step.historyRegions):
        region = step.historyRegions[region_key]
        output_key = _history_output_key(region.historyOutputs, variable_name)
        if output_key is None:
            continue
        output_range = _output_value_range(region.historyOutputs[output_key])
        score = _history_region_score(region_key, region, node_set_name, identities)
        candidates.append((
            score,
            output_range,
            str(region_key),
            region,
            output_key,
        ))
    return candidates


def _history_output_is_zero(history_output, tolerance=1.0e-12):
    values = [
        float(item[1])
        for item in history_output.data
        if len(item) >= 2
    ]
    return not values or _python_builtins.max(
        _python_builtins.abs(value) for value in values
    ) <= tolerance


def _replace_history_output_candidate(candidate, output_key):
    region = candidate[3]
    output = region.historyOutputs[output_key]
    return (
        candidate[0],
        _output_value_range(output),
        candidate[2],
        region,
        output_key,
    )


def _best_history_output(candidates, variable_name, node_set_name, matched_node_set,
                         automatic=False):
    if not candidates:
        raise ValueError('未找到 {} 历史输出。'.format(variable_name))

    if node_set_name and matched_node_set and not automatic:
        matched_candidates = [item for item in candidates if item[0] > 0]
        if not matched_candidates:
            raise ValueError(
                '找到了节点集 {}，但无法匹配其 {} 历史区域。'.format(
                    node_set_name,
                    variable_name,
                )
            )
        candidates = matched_candidates

    if automatic:
        candidates.sort(key=lambda item: (item[1], item[0], item[2]), reverse=True)
    else:
        candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return candidates[0]


def _select_history_outputs(odb_object, requested_step_name, force_node_set_name,
                            displacement_node_set_name=''):
    """选择 RF3/CF3 与 U3；RF3 全零时切换到 CF3。

    位移节点集留空时跟随支反力节点集，保证力和位移测在同一点。
    两个节点集都必须在 ODB 中存在，匹配不到直接报错，避免静默取错区域。
    """
    selected_step_names = _selected_step_names(odb_object, requested_step_name)
    force_identities, matched_force_set = _target_node_identities(
        odb_object,
        force_node_set_name,
    )
    if not matched_force_set:
        available_sets = ', '.join(sorted(set(
            str(name) for name, _ in _all_node_sets(odb_object)
        )))
        raise ValueError(
            'ODB中不存在支反力节点集 {}，无法计算刚度。'
            '已检索装配级和实例级节点集，可用：{}'.format(
                force_node_set_name,
                available_sets or '(无)',
            )
        )

    if not displacement_node_set_name:
        displacement_node_set_name = matched_force_set
    displacement_identities, matched_displacement_set = _target_node_identities(
        odb_object,
        displacement_node_set_name,
    )
    if not matched_displacement_set:
        available_sets = ', '.join(sorted(set(
            str(name) for name, _ in _all_node_sets(odb_object)
        )))
        raise ValueError(
            'ODB中不存在位移节点集 {}，无法计算刚度。'
            '已检索装配级和实例级节点集，可用：{}'.format(
                displacement_node_set_name,
                available_sets or '(无)',
            )
        )

    for step_name in selected_step_names:
        step = odb_object.steps[step_name]
        rf_candidates = _history_output_candidates(
            step,
            'RF3',
            force_node_set_name,
            force_identities,
        )
        cf_candidates = _history_output_candidates(
            step,
            'CF3',
            force_node_set_name,
            force_identities,
        )
        u3_candidates = _history_output_candidates(
            step,
            'U3',
            displacement_node_set_name,
            displacement_identities,
        )
        if not (rf_candidates or cf_candidates) or not u3_candidates:
            continue

        force_output_name = 'RF3'
        if rf_candidates:
            best_force = _best_history_output(
                rf_candidates,
                'RF3',
                force_node_set_name,
                matched_force_set,
            )
            best_force_output = best_force[3].historyOutputs[best_force[4]]
            if _history_output_is_zero(best_force_output) and cf_candidates:
                cf_key = _history_output_key(
                    best_force[3].historyOutputs,
                    'CF3',
                )
                if cf_key is not None:
                    best_force = _replace_history_output_candidate(
                        best_force,
                        cf_key,
                    )
                else:
                    best_force = _best_history_output(
                        cf_candidates,
                        'CF3',
                        force_node_set_name,
                        matched_force_set,
                    )
                force_output_name = 'CF3'
        else:
            best_force = _best_history_output(
                cf_candidates,
                'CF3',
                force_node_set_name,
                matched_force_set,
            )
            force_output_name = 'CF3'

        best_u3 = _best_history_output(
            u3_candidates,
            'U3',
            displacement_node_set_name,
            matched_displacement_set,
            automatic=False,
        )
        return {
            'step_name': step_name,
            'force_region_key': best_force[2],
            'force_region': best_force[3],
            'force_key': best_force[4],
            'force_output': force_output_name,
            'rf3_key': best_force[4] if force_output_name == 'RF3' else None,
            'cf3_key': best_force[4] if force_output_name == 'CF3' else None,
            'force_node_set': matched_force_set or force_node_set_name,
            'displacement_region_key': best_u3[2],
            'displacement_region': best_u3[3],
            'u3_key': best_u3[4],
            'displacement_node_set': matched_displacement_set,
            'u3_range': best_u3[1],
        }

    raise ValueError(
        '未找到可配对的 RF3/CF3 与 U3 历史输出。请检查支反力节点集、'
        '位移节点集和分析步设置。'
    )


def _select_history_region(odb_object, requested_step_name, node_set_name):
    """保留旧接口，用于兼容调用；U3 跟随支反力节点集。"""
    selected = _select_history_outputs(
        odb_object,
        requested_step_name,
        node_set_name,
        '',
    )
    return (
        selected['step_name'],
        selected['force_region_key'],
        selected['force_region'],
        selected['u3_key'],
        selected['force_key'],
        selected['force_node_set'],
    )


def _clean_history_series(data):
    values_by_time = {}
    for item in data:
        if len(item) >= 2:
            values_by_time[float(item[0])] = float(item[1])
    return sorted(values_by_time.items(), key=lambda item: item[0])


def _interpolate_value(series, time_value):
    if not series or time_value < series[0][0] or time_value > series[-1][0]:
        raise ValueError('时间 {} 超出历史数据范围。'.format(time_value))

    if time_value == series[0][0]:
        return series[0][1]
    for index in range(1, len(series)):
        t1, value1 = series[index]
        if time_value == t1:
            return value1
        if time_value < t1:
            t0, value0 = series[index - 1]
            ratio = (time_value - t0) / (t1 - t0)
            return value0 + ratio * (value1 - value0)
    return series[-1][1]


def _paired_history_data(u3_data, force_data):
    u3_series = _clean_history_series(u3_data)
    force_series = _clean_history_series(force_data)
    if len(u3_series) < 2 or len(force_series) < 2:
        raise ValueError('U3/力分量历史数据点不足，至少各需要2个点。')

    time_start = _python_builtins.max(u3_series[0][0], force_series[0][0])
    time_end = _python_builtins.min(u3_series[-1][0], force_series[-1][0])
    if time_end <= time_start:
        raise ValueError('U3 与力分量的历史时间范围没有有效交集。')

    paired = []
    force_index = 1
    for time_value, displacement in u3_series:
        if time_value < time_start or time_value > time_end:
            continue
        while (
            force_index < len(force_series)
            and force_series[force_index][0] < time_value
        ):
            force_index += 1
        if force_index >= len(force_series):
            reaction_force = force_series[-1][1]
        else:
            t1, value1 = force_series[force_index]
            if t1 == time_value:
                reaction_force = value1
            else:
                t0, value0 = force_series[force_index - 1]
                ratio = (time_value - t0) / (t1 - t0)
                reaction_force = value0 + ratio * (value1 - value0)
        paired.append((time_value, displacement, reaction_force))
    return paired, u3_series, force_series, time_start, time_end


def _linear_regression(points):
    if len(points) < 2:
        raise ValueError('拟合区间内数据点不足，无法计算刚度。')

    displacements = [item[1] for item in points]
    reaction_forces = [item[2] for item in points]
    count = float(len(points))
    x_mean = _python_builtins.sum(displacements) / count
    y_mean = _python_builtins.sum(reaction_forces) / count
    sxx = _python_builtins.sum((value - x_mean) ** 2 for value in displacements)
    if _python_builtins.abs(sxx) <= 1.0e-30:
        raise ValueError('拟合区间内 U3 没有有效变化，无法计算刚度。')

    sxy = _python_builtins.sum(
        (x_value - x_mean) * (y_value - y_mean)
        for x_value, y_value in zip(displacements, reaction_forces)
    )
    slope = sxy / sxx
    intercept = y_mean - slope * x_mean
    total_square = _python_builtins.sum((value - y_mean) ** 2 for value in reaction_forces)
    residual_square = _python_builtins.sum(
        (y_value - (slope * x_value + intercept)) ** 2
        for x_value, y_value in zip(displacements, reaction_forces)
    )
    if total_square <= 1.0e-30:
        r_squared = 1.0 if residual_square <= 1.0e-30 else 0.0
    else:
        r_squared = 1.0 - residual_square / total_square
    return slope, intercept, r_squared


def filter_reaction_force(force_data, cutoff_frequency=3.0):
    """用 Abaqus Butterworth 算子过滤力分量，参数与 CAE 表达式一致。"""
    cutoff_frequency = float(cutoff_frequency)
    if cutoff_frequency <= 0:
        raise ValueError('Butterworth截止频率必须大于0。')
    raw_name = 'FORCE_RAW_FOR_STIFFNESS'
    if hasattr(session, 'xyDataObjects') and raw_name in session.xyDataObjects:
        del session.xyDataObjects[raw_name]
    raw_xy = session.XYData(name=raw_name, data=tuple(force_data))
    filtered_xy = butterworthFilter(
        xyData=raw_xy,
        cutoffFrequency=cutoff_frequency,
    )
    return [(float(item[0]), float(item[1])) for item in filtered_xy.data]


def _median(values):
    ordered = sorted(float(value) for value in values)
    count = len(ordered)
    if not count:
        return 0.0
    middle = count // 2
    if count % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _moving_average(values, window_size):
    count = len(values)
    if count <= 2 or window_size <= 1:
        return list(values)
    half_window = window_size // 2
    smoothed = []
    for index in range(count):
        start = _python_builtins.max(0, index - half_window)
        end = _python_builtins.min(count, index + half_window + 1)
        smoothed.append(
            _python_builtins.sum(values[start:end]) / float(end - start)
        )
    return smoothed


# 开裂极限力判据：只有峰值超过全程最大滤波力的 60%、且峰值后存在超过
# 5N 的下降时，该局部峰值才算开裂极限力；都不满足时回退到全程最大滤波力。
CRACKING_PEAK_RATIO = 0.6
CRACKING_PEAK_DROP_N = 5.0


def _initial_linear_peak(filtered_series):
    """返回首个既超过全程峰值 60%、降幅又超过 5N 的局部峰值。

    按时间顺序检查所有局部峰值；没有合格峰值时回退到全程最大滤波力
    所在点，避免该字段为空。
    """
    series = _clean_history_series(filtered_series)
    if not series:
        return None

    force_values = [item[1] for item in series]
    fallback_index = 0
    for index in range(1, len(series)):
        if force_values[index] > force_values[fallback_index]:
            fallback_index = index
    max_force = force_values[fallback_index]
    if len(series) < 3 or max_force <= 0.0:
        return series[fallback_index]
    min_level = CRACKING_PEAK_RATIO * max_force
    force_span = max_force - _python_builtins.min(force_values)

    window_size = _python_builtins.max(
        3,
        _python_builtins.min(21, len(series) // 100),
    )
    if window_size % 2 == 0:
        window_size += 1
    smoothed = _moving_average(force_values, window_size)
    smooth_changes = [
        _python_builtins.abs(smoothed[index] - smoothed[index - 1])
        for index in range(1, len(smoothed))
    ]
    noise_level = _median(smooth_changes)
    rebound_threshold = _python_builtins.max(
        noise_level * 8.0,
        force_span * 0.002,
    )
    peak_gap = _python_builtins.max(
        3,
        _python_builtins.min(25, len(series) // 50),
    )

    peak_indexes = []
    for index in range(1, len(smoothed) - 1):
        if smoothed[index] <= smoothed[index - 1]:
            continue
        if smoothed[index] < smoothed[index + 1]:
            continue
        if peak_indexes and index - peak_indexes[-1] < peak_gap:
            if smoothed[index] > smoothed[peak_indexes[-1]]:
                peak_indexes[-1] = index
            continue
        peak_indexes.append(index)

    for index in peak_indexes:
        search_start = _python_builtins.max(0, index - peak_gap)
        search_end = _python_builtins.min(len(series), index + peak_gap + 1)
        peak_index = index
        for cursor in range(search_start, search_end):
            if force_values[cursor] > force_values[peak_index]:
                peak_index = cursor
        if force_values[peak_index] <= min_level:
            continue

        valley_index = peak_index
        for later_index in range(peak_index + 1, len(series)):
            if smoothed[later_index] < smoothed[valley_index]:
                valley_index = later_index
            elif (
                smoothed[later_index] - smoothed[valley_index]
                >= rebound_threshold
            ):
                break
        drop = force_values[peak_index] - force_values[valley_index]
        if drop > CRACKING_PEAK_DROP_N:
            return series[peak_index]
    return series[fallback_index]


def _first_force_threshold_point(series, threshold):
    for index, (time_value, force_value) in enumerate(series):
        if force_value < threshold:
            continue
        if index == 0:
            return time_value, force_value
        previous_time, previous_force = series[index - 1]
        if force_value == previous_force:
            return time_value, float(threshold)
        ratio = (float(threshold) - previous_force) / (
            force_value - previous_force
        )
        return (
            previous_time + ratio * (time_value - previous_time),
            float(threshold),
        )
    raise ValueError(
        '滤波后的力分量未达到 {:.6g}N，无法确定刚度拟合区间。'.format(
            threshold
        )
    )


def _force_direction(series):
    """返回主受力方向，使受力曲线按正值参与阈值和峰值计算。"""
    if not series:
        return 1.0
    _, dominant_force = _python_builtins.max(
        series,
        key=lambda item: _python_builtins.abs(item[1]),
    )
    return -1.0 if dominant_force < 0 else 1.0


def calculate_reaction_stiffness(u3_data, force_data, filtered_force_data=None,
                                 cutoff_frequency=3.0, fit_start_force=20.0,
                                 fit_end_force=140.0):
    """滤波力分量，取面板设定力值区间内的 F-U 曲线斜率。"""
    fit_start_force = float(fit_start_force)
    fit_end_force = float(fit_end_force)
    if fit_start_force < 0 or fit_end_force <= fit_start_force:
        raise ValueError('拟合起始值必须大于或等于0，拟合截至值必须大于拟合起始值。')

    u3_series = _clean_history_series(u3_data)
    force_series = _clean_history_series(force_data)
    if len(u3_series) < 2 or len(force_series) < 2:
        raise ValueError('U3/力分量历史数据点不足，至少各需要2个点。')
    time_start = _python_builtins.max(u3_series[0][0], force_series[0][0], 0.0)
    time_end = _python_builtins.min(u3_series[-1][0], force_series[-1][0])
    if time_end <= time_start:
        raise ValueError('U3 与力分量在 t=0 之后没有有效时间交集。')

    filtered_series = _clean_history_series(
        filtered_force_data if filtered_force_data is not None else force_data
    )
    filtered_series = [
        item for item in filtered_series
        if time_start <= item[0] <= time_end
    ]
    if len(filtered_series) < 2:
        raise ValueError('滤波后的力分量有效数据点不足。')

    force_direction = _force_direction(filtered_series)
    raw_filtered_min = _python_builtins.min(item[1] for item in filtered_series)
    raw_filtered_max = _python_builtins.max(item[1] for item in filtered_series)
    # 保留未翻转的原始力，供历史数据列输出，避免与 ODB 里的 RF3/CF3 不一致。
    raw_force_series = list(force_series)
    filtered_series = [
        (time_value, force_direction * force_value)
        for time_value, force_value in filtered_series
    ]

    peak_filtered_force = _python_builtins.max(
        item[1] for item in filtered_series
    )
    if peak_filtered_force < fit_end_force:
        raise ValueError(
            '滤波后的力分量峰值仅 {:.6g}N（方向系数 {:+g}，翻转前范围 '
            '{:.6g} ~ {:.6g}N），未达到拟合区间 {:.6g}~{:.6g}N。'
            '若峰值远小于预期，请检查模型中压杆与中框的接触/载荷是否生效；'
            '否则请在面板调低拟合区间。'.format(
                peak_filtered_force,
                force_direction,
                raw_filtered_min,
                raw_filtered_max,
                fit_start_force,
                fit_end_force,
            )
        )

    fit_time_start, fit_force_start = _first_force_threshold_point(
        filtered_series,
        fit_start_force,
    )
    fit_time_end, fit_force_end = _first_force_threshold_point(
        filtered_series,
        fit_end_force,
    )
    if fit_time_end <= fit_time_start:
        raise ValueError(
            '滤波后的力分量首次达到{:.6g}N不晚于首次达到{:.6g}N，'
            '无法建立拟合区间。'.format(fit_end_force, fit_start_force)
        )

    cracking_peak = _initial_linear_peak(filtered_series)
    if cracking_peak is None:
        peak_time = None
        cracking_limit_force = None
        peak_displacement = None
    else:
        peak_time, cracking_limit_force = cracking_peak
        peak_displacement = _interpolate_value(u3_series, peak_time)

    # 以滤波力的采样时间为基准，将 U3 插值到相同时间，等价于 CAE combine。
    combined_points = [
        (time_value, _interpolate_value(u3_series, time_value), filtered_force)
        for time_value, filtered_force in filtered_series
        if fit_time_start <= time_value <= fit_time_end
    ]
    for boundary_time, boundary_force in (
        (fit_time_start, fit_force_start),
        (fit_time_end, fit_force_end),
    ):
        if not _python_builtins.any(
                _python_builtins.abs(item[0] - boundary_time) <= 1.0e-12
                for item in combined_points):
            combined_points.append((
                boundary_time,
                _interpolate_value(u3_series, boundary_time),
                boundary_force,
            ))
    combined_points.sort(key=lambda item: item[0])
    slope, intercept, r_squared = _linear_regression(combined_points)

    history_data = [
        (
            time_value,
            _interpolate_value(u3_series, time_value),
            _interpolate_value(raw_force_series, time_value),
            filtered_force,
            fit_time_start <= time_value <= fit_time_end,
        )
        for time_value, filtered_force in filtered_series
    ]
    # 拟合用的是翻转后的力，乘回方向系数还原成原始符号的 dF/dU。
    signed_slope = slope * force_direction
    signed_intercept = intercept * force_direction
    return {
        'time_start': time_start,
        'time_end': time_end,
        'fit_time_start': fit_time_start,
        'fit_time_end': fit_time_end,
        'fit_start_force_n': fit_start_force,
        'fit_end_force_n': fit_end_force,
        'reaction_force_direction': force_direction,
        'fit_sample_count': len(combined_points),
        'signed_stiffness': signed_slope,
        'stiffness': _python_builtins.abs(signed_slope),
        'intercept': signed_intercept,
        'r_squared': r_squared,
        'cutoff_frequency_hz': float(cutoff_frequency),
        'cracking_limit_force_n': cracking_limit_force,
        'cracking_peak_time': peak_time,
        'cracking_peak_displacement_mm': peak_displacement,
        'precrack_slope_n_per_mm': signed_slope,
        'precrack_intercept_n': signed_intercept,
        'precrack_r_squared': r_squared,
        'history_data': history_data,
    }


def create_three_point_bending_animation(odb_object, outpath, step_name):
    animation_width = 152.9
    animation_height = 63.3
    viewport_name = 'Viewport: 1'
    if viewport_name in session.viewports:
        viewport = session.viewports[viewport_name]
    else:
        viewport = session.Viewport(
            name=viewport_name,
            origin=(0, 0),
            width=animation_width,
            height=animation_height,
        )

    viewport.makeCurrent()
    viewport.setValues(width=animation_width, height=animation_height)
    session.graphicsOptions.setValues(
        backgroundStyle=SOLID,
        backgroundColor='#FFFFFF',
    )
    viewport.setValues(displayedObject=odb_object)
    step_names = _repository_keys(odb_object.steps)
    step_index = step_names.index(step_name)
    viewport.odbDisplay.setFrame(step=step_index, frame=0)
    viewport.odbDisplay.display.setValues(plotState=(CONTOURS_ON_DEF,))
    # 固定变形缩放系数为1.0：Abaqus 默认按当前帧最大位移自动放大，
    # 导致杆件随帧忽粗忽细、上下窜动，且各 ODB 之间缩放不一致。
    # CommonOptions 的正确接口是 deformationScaling(模式) + uniformScaleFactor(倍率)。
    # 该接口在不同 Abaqus 版本上拼写有差异，失败时退回默认缩放，
    # 不能让动画整个导不出来。
    try:
        viewport.odbDisplay.commonOptions.setValues(
            deformationScaling=UNIFORM,
            uniformScaleFactor=1.0,
        )
    except Exception:
        try:
            viewport.odbDisplay.commonOptions.setValues(
                deformationScaling=UNIFORM,
            )
        except Exception:
            pass
    viewport.odbDisplay.commonOptions.setValues(
        renderStyle=FILLED,
        visibleEdges=FREE,
        translucency=OFF,
        translucencyFactor=0.0,
        colorCodeOverride=ON,
        edgeColorFillShade='Black',
    )
    viewport.viewportAnnotationOptions.setValues(
        title=OFF,
        state=OFF,
        legend=OFF,
        triad=OFF,
        annotations=OFF,
    )
    # Abaqus 2022 的动画控制器属于 Viewport，而非 Session。
    viewport.animationController.setValues(animationType=TIME_HISTORY)
    session.imageAnimationOptions.setValues(
        vpDecorations=OFF,
        vpBackground=ON,
        compass=OFF,
        timeScale=1,
        frameRate=10,
    )

    def write_animation(file_stem, camera_position):
        viewport.odbDisplay.setFrame(step=step_index, frame=0)
        viewport.view.setValues(
            cameraPosition=camera_position,
            cameraTarget=(0.0, 0.0, 0.0),
            cameraUpVector=(0.0, 0.0, 1.0),
        )
        viewport.view.setProjection(projection=PARALLEL)
        # 变形缩放已固定，但末帧位移最大，先跳到末帧 fitView，
        # 否则以 frame 0 为基准取景会让后续帧溢出画面。
        last_frame = len(odb_object.steps[step_name].frames) - 1
        if last_frame > 0:
            viewport.odbDisplay.setFrame(step=step_index, frame=last_frame)
        viewport.view.fitView()
        viewport.odbDisplay.setFrame(step=step_index, frame=0)
        animation_base = os.path.join(outpath, file_stem)
        session.writeImageAnimation(
            fileName=animation_base,
            format=AVI,
            canvasObjects=(viewport,),
        )
        animation_path = animation_base + '.avi'
        if os.path.exists(animation_path):
            return animation_path
        upper_path = animation_base + '.AVI'
        if os.path.exists(upper_path):
            return upper_path
        raise RuntimeError('Abaqus未生成AVI动画：{}'.format(animation_path))

    animation_file = write_animation(
        'three_point_bending_right',
        (1.0, 0.0, 0.0),
    )
    reverse_animation_file = write_animation(
        'three_point_bending_back',
        (-1.0, 0.0, 0.0),
    )
    frame_count = len(odb_object.steps[step_name].frames)
    return {
        'animation_file': animation_file,
        'reverse_animation_file': reverse_animation_file,
        'animation_frame_count': frame_count,
    }


def stiffness_post(odbpath, outpath, node_set_name='REF-LOADROD', step_name='',
                   cutoff_frequency=3.0, displacement_node_set_name='',
                   fit_start_force=20.0, fit_end_force=140.0,
                   checkpoint_path=''):
    """打开 ODB、定位历史区域并返回刚度结果。"""
    stiffness_odb = session.openOdb(odbpath, readOnly=True)
    try:
        selected = _select_history_outputs(
            stiffness_odb,
            step_name,
            node_set_name,
            displacement_node_set_name,
        )
        force_region = selected['force_region']
        displacement_region = selected['displacement_region']
        force_key = selected['force_key']
        u3_key = selected['u3_key']
        force_data = force_region.historyOutputs[force_key].data
        filtered_force_data = filter_reaction_force(
            force_data,
            cutoff_frequency,
        )
        calculated = calculate_reaction_stiffness(
            displacement_region.historyOutputs[u3_key].data,
            force_data,
            filtered_force_data=filtered_force_data,
            cutoff_frequency=cutoff_frequency,
            fit_start_force=fit_start_force,
            fit_end_force=fit_end_force,
        )
        summary = {
            'odb_name': os.path.basename(odbpath),
            'step_name': str(selected['step_name']),
            'history_region': selected['force_region_key'],
            'force_history_region': selected['force_region_key'],
            'displacement_history_region': selected['displacement_region_key'],
            'force_output': selected['force_output'],
            'node_set': selected['force_node_set'],
            'force_node_set': selected['force_node_set'],
            'displacement_node_set': selected['displacement_node_set'],
            'u3_range': selected['u3_range'],
            'time_start': calculated['time_start'],
            'time_end': calculated['time_end'],
            'fit_time_start': calculated['fit_time_start'],
            'fit_time_end': calculated['fit_time_end'],
            'fit_start_force_n': calculated['fit_start_force_n'],
            'fit_end_force_n': calculated['fit_end_force_n'],
            'fit_sample_count': calculated['fit_sample_count'],
            'signed_stiffness': calculated['signed_stiffness'],
            'stiffness': calculated['stiffness'],
            'intercept': calculated['intercept'],
            'r_squared': calculated['r_squared'],
            'cutoff_frequency_hz': calculated['cutoff_frequency_hz'],
            'cracking_limit_force_n': calculated['cracking_limit_force_n'],
            'cracking_peak_time': calculated['cracking_peak_time'],
            'cracking_peak_displacement_mm': calculated['cracking_peak_displacement_mm'],
            'precrack_slope_n_per_mm': calculated['precrack_slope_n_per_mm'],
            'precrack_intercept_n': calculated['precrack_intercept_n'],
            'precrack_r_squared': calculated['precrack_r_squared'],
            'animation_file': '',
            'reverse_animation_file': '',
            'animation_status': 'pending',
            'animation_error': '',
        }
        history_result = {
            'summary': summary,
            'history_data': calculated['history_data'],
        }
        if checkpoint_path:
            checkpoint_result = dict(history_result)
            checkpoint_result['success'] = True
            _write_result_json(checkpoint_path, checkpoint_result)
        try:
            animation_result = create_three_point_bending_animation(
                stiffness_odb,
                outpath,
                selected['step_name'],
            )
            summary.update(animation_result)
            summary['animation_status'] = 'success'
            summary['animation_error'] = ''
        except Exception as animation_error:
            summary['animation_file'] = ''
            summary['reverse_animation_file'] = ''
            summary['animation_status'] = 'failed'
            summary['animation_error'] = str(animation_error)
        return history_result
    finally:
        stiffness_odb.close()


def _parse_parameters(raw_parameters):
    if os.path.isfile(raw_parameters):
        with io.open(raw_parameters, 'r', encoding='utf-8-sig') as parameter_file:
            return json.load(parameter_file)
    try:
        return json.loads(raw_parameters)
    except Exception:
        params = {}
        for item in raw_parameters.strip('{}').split(', '):
            if ': ' not in item:
                continue
            key, value = item.split(': ', 1)
            params[key.strip(' \"\'')] = value.strip(' \"\'')
        return params


def _command_parameters(arguments):
    arguments = list(arguments)
    if '--' in arguments:
        arguments = arguments[arguments.index('--') + 1:]
    # Abaqus/CAE 可能在 noGUI 脚本参数前后加入 ON 等内部参数。
    # 只要命令行中存在参数 JSON，就必须优先读取它，不能按位置误判。
    for argument in arguments:
        try:
            argument_path = os.path.abspath(str(argument))
        except Exception:
            continue
        if (argument_path.lower().endswith('.json')
                and os.path.isfile(argument_path)):
            return _parse_parameters(argument_path)
    if len(arguments) == 1:
        return _parse_parameters(arguments[0])
    if len(arguments) >= 2:
        return {
            'odbpath': arguments[0],
            'outpath': arguments[1],
            'node_set': arguments[2] if len(arguments) >= 3 else 'REF-LOADROD',
            'step_name': arguments[3] if len(arguments) >= 4 else '',
            'cutoff_frequency': arguments[4] if len(arguments) >= 5 else 3.0,
            'displacement_node_set': arguments[5] if len(arguments) >= 6 else '',
            'fit_start_force': arguments[6] if len(arguments) >= 7 else 20.0,
            'fit_end_force': arguments[7] if len(arguments) >= 8 else 140.0,
        }
    raise ValueError('参数不足：需要参数JSON文件，或 odbpath outpath [node_set] [step_name]。')


def main(arguments=None):
    if arguments is None:
        arguments = sys.argv[1:]
    params = _command_parameters(arguments)
    odbpath = _abaqus_text(params.get('odbpath'))
    outpath = _abaqus_text(params.get('outpath'))
    result_path = _abaqus_text(
        params.get('result_path')
        or os.path.join(outpath, '_abaqus_post_result.json')
    )
    node_set_name = _abaqus_text(params.get('node_set') or 'REF-LOADROD')
    requested_step_name = _abaqus_text(params.get('step_name') or '')
    displacement_node_set_name = _abaqus_text(
        params.get('displacement_node_set') or ''
    )
    result = {'success': False}

    try:
        cutoff_frequency = float(params.get('cutoff_frequency', 3.0))
        if cutoff_frequency <= 0:
            raise ValueError('Butterworth截止频率必须大于0。')
        fit_start_force = float(params.get('fit_start_force', 20.0))
        fit_end_force = float(params.get('fit_end_force', 140.0))
        if fit_start_force < 0 or fit_end_force <= fit_start_force:
            raise ValueError(
                '拟合起始值必须大于或等于0，拟合截至值必须大于拟合起始值。'
            )
        if not odbpath or not outpath:
            raise ValueError('缺少 odbpath 或 outpath 参数。')
        if not os.path.exists(outpath):
            os.makedirs(outpath)
        result.update(stiffness_post(
            odbpath,
            outpath,
            node_set_name,
            requested_step_name,
            cutoff_frequency,
            displacement_node_set_name,
            fit_start_force,
            fit_end_force,
            result_path,
        ))
        result['success'] = True
    except Exception as error:
        result['success'] = False
        result['error'] = str(error)
        import traceback
        result['traceback'] = traceback.format_exc()

    if not outpath:
        raise ValueError(result.get('error', '缺少输出路径。'))
    _write_result_json(result_path, result)
    return result


if __name__ == '__main__':
    main()
