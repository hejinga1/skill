import json
import os
import subprocess
import sys
from pathlib import Path


def invoke(*args):
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).parents[1] / "src")
    return subprocess.run([sys.executable, "-m", "screwmesh.cli", *args],
                          env=environment, capture_output=True, text=True, timeout=20)


def test_cli_plan_emits_json_without_writing(tmp_path):
    model = tmp_path / "screw.hm"
    model.write_bytes(b"sample")
    result = invoke("plan", "--input", str(model), "--screws", "SCREW_A,SCREW_B",
                    "--structures", "PLATE", "--output", str(tmp_path / "out.hm"))
    assert result.returncode == 0, result.stderr
    plan = json.loads(result.stdout)["plan"]
    assert plan["screw_component_names"] == ["SCREW_A", "SCREW_B"]
    assert plan["structure_component_names"] == ["PLATE"]
    assert not (tmp_path / "out.hm").exists()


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