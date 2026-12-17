"""Fixed N/mm/ms convention around the unchanged numerical algorithm."""
import math
from . import numerical
from .native.diagnostics import require_odb_validation

UNITS = {"force": "N", "length": "mm", "time": "ms", "frequency": "kHz", "stiffness": "N/mm"}
DEFAULTS = {"node_set": "REF-LOADROD", "displacement_node_set": "", "step_name": "",
            "cutoff_frequency_khz": 3.0, "fit_start_force_n": 20.0, "fit_end_force_n": 140.0}


def parameters(value=None):
    value = {} if value is None else value
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError("Unknown/non-object stiffness parameters")
    result = {**DEFAULTS, **value}
    for key in ("node_set", "displacement_node_set", "step_name"):
        if not isinstance(result[key], str) or any(c in result[key] for c in "\r\n\x00"):
            raise ValueError("Set/step names must be single-line strings")
    for key in ("cutoff_frequency_khz", "fit_start_force_n", "fit_end_force_n"):
        number = result[key]
        if type(number) not in (int, float) or not math.isfinite(number):
            raise ValueError("Numerical parameters must be finite numbers")
    if result["cutoff_frequency_khz"] <= 0 or result["fit_start_force_n"] < 0 or result["fit_end_force_n"] <= result["fit_start_force_n"]:
        raise ValueError("Invalid cutoff frequency or force fit interval")
    if not result["node_set"]:
        raise ValueError("Force node set is required")
    return result


def normalize(result, params):
    summary = result["summary"]
    summary["units"] = dict(UNITS)
    summary["cutoff_frequency_khz"] = params["cutoff_frequency_khz"]
    # The unchanged Abaqus operator receives 3.0 per ms (3 kHz), not 3000.
    summary["cutoff_frequency_hz"] = params["cutoff_frequency_khz"] * 1000
    summary["peak_method"] = "original_local_peak_60pct_drop5N_else_global_maximum"
    summary["cracking_physically_verified"] = False
    return result
