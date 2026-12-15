import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_cli_summary_returns_machine_readable_disabled_contract():
    done = subprocess.run([sys.executable, "-m", "threebar.cli", "describe"], capture_output=True, text=True, timeout=15)
    assert done.returncode == 0, done.stderr
    data = json.loads(done.stdout)
    assert data["execution_enabled"] is False
    assert data["runtime_actions"] == []


def test_cli_rejects_legacy_write_actions():
    done = subprocess.run([sys.executable, "-m", "threebar.cli", "build_case"], capture_output=True, text=True, timeout=15)
    assert done.returncode != 0
    assert "build_case" in done.stderr


def test_mcp_exposes_only_nonexecuting_capabilities():
    from threebar.mcp_server import describe_flow, check_dependencies, plan_handoff
    assert describe_flow()["model_processing_status"] == "not_run"
    assert check_dependencies()["model_processing_status"] == "not_run"
    assert callable(plan_handoff)
