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


def test_hermes_plugin_schema_supports_staged_hm_without_required_output_dir():
    import importlib.util
    path = ROOT / "integrations" / "hermes-plugin" / "__init__.py"
    spec = importlib.util.spec_from_file_location("threebar_hermes_plugin", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    registered = {}

    class Context:
        def register_tool(self, **kwargs):
            registered[kwargs["name"]] = kwargs

    module.register(Context())
    schema = registered["threebar_prepare_case"]["schema"]["parameters"]
    assert schema["properties"]["staged_hm"]["type"] == "boolean"
    assert "output_dir" not in schema["required"]
