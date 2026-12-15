import json
import os
import subprocess
import sys
from pathlib import Path


def invoke(*args):
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).parents[1] / "src")
    return subprocess.run([sys.executable, "-m", "envelopemesh.cli", *args],
                          env=environment, capture_output=True, text=True, timeout=20)


def test_cli_plan_emits_json_without_writing(tmp_path):
    model = tmp_path / "env.hm"
    model.write_bytes(b"sample")
    result = invoke("plan", "--input", str(model), "--components", "ENV_A,ENV_B", "--output", str(tmp_path / "out.hm"))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["plan"]["component_names"] == ["ENV_A", "ENV_B"]
    assert not (tmp_path / "out.hm").exists()


def test_cli_solids_plan(tmp_path):
    model = tmp_path / "env.hm"
    model.write_bytes(b"sample")
    result = invoke("plan", "--input", str(model), "--mode", "solids", "--solids", "10,11", "--output", str(tmp_path / "out.hm"))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["plan"]["solid_ids"] == [10, 11]


def test_cli_run_requires_confirmation(tmp_path):
    plan = tmp_path / "plan.json"
    plan.write_text("{}")
    result = invoke("run", "--plan", str(plan))
    assert result.returncode != 0
    assert "confirmation" in json.loads(result.stdout)["error"]


def test_cli_tools_and_invalid_args_return_json():
    result = invoke("tools")
    assert len(json.loads(result.stdout)["tools"]) == 10
    invalid = invoke("plan")
    assert invalid.returncode == 2
    assert json.loads(invalid.stdout)["error_code"] == "CLI_ARGUMENTS"