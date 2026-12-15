"""Exact numerical function extraction; the Abaqus Butterworth operator remains native."""
import builtins as _python_builtins

CRACKING_PEAK_RATIO = 0.6
CRACKING_PEAK_DROP_N = 5.0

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


