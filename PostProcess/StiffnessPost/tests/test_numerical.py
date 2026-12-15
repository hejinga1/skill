"""Compare exact extraction with legacy math without importing Abaqus or Tk."""
import ast
import builtins
import hashlib
import json
from pathlib import Path

import pytest
from stiffness_post import core, numerical

ROOT = Path(__file__).parents[1]
NATIVE = ROOT / "src/stiffness_post/native/legacy_post.py"


def legacy_math():
    text = NATIVE.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    names = json.loads((ROOT / "PROVENANCE.json").read_text(encoding="utf-8"))["numerical_functions"]
    namespace = {"_python_builtins": builtins, "CRACKING_PEAK_RATIO": 0.6, "CRACKING_PEAK_DROP_N": 5.0}
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            exec(compile(''.join(lines[node.lineno-1:node.end_lineno]), str(NATIVE), "exec"), namespace)
    return namespace


def test_original_algorithm_and_template_bytes_unchanged():
    metadata = json.loads((ROOT / "PROVENANCE.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(NATIVE.read_bytes()).hexdigest() == metadata["source_sha256"]["abaqus_post.py"]
    template = ROOT / "src/stiffness_post/reports/三杆弯模板.pptx"
    expected = next(value for name, value in metadata["source_sha256"].items() if name.endswith(".pptx"))
    assert hashlib.sha256(template.read_bytes()).hexdigest() == expected
    text = (ROOT / "src/stiffness_post/numerical.py").read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef):
            actual = hashlib.sha256(''.join(lines[node.lineno-1:node.end_lineno]).encode()).hexdigest()
            assert actual == metadata["numerical_function_sha256"][node.name]


@pytest.mark.parametrize("sign", [1, -1])
def test_numerical_outputs_equal_original(sign):
    times = [index / 10.0 for index in range(101)]
    displacement = [(time, sign * time) for time in times]
    force = [(time, sign * time * 18.0) for time in times]
    expected = legacy_math()["calculate_reaction_stiffness"](displacement, force, force)
    assert numerical.calculate_reaction_stiffness(displacement, force, force) == expected
    assert expected["stiffness"] == pytest.approx(18)


def test_fixed_units_do_not_change_abaqus_cutoff_value():
    params = core.parameters()
    result = core.normalize({"summary": {}}, params)
    assert params["cutoff_frequency_khz"] == 3
    assert result["summary"]["cutoff_frequency_hz"] == 3000
    assert result["summary"]["units"]["time"] == "ms"


@pytest.mark.parametrize("params", [{"fit_start_force_n": 140, "fit_end_force_n": 20},
    {"cutoff_frequency_khz": float("nan")}, {"new_algorithm": True}])
def test_invalid_parameters_rejected(params):
    with pytest.raises(ValueError):
        core.parameters(params)
