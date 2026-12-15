"""Safety contract for the standalone 3Bar project (tests written before implementation)."""
from pathlib import Path
import json

import pytest

from threebar.catalog import describe, check_bundle, plan, bundle_path


ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "src" / "threebar" / "assets" / "3Bar"


def test_describe_is_explicitly_nonexecuting():
    data = describe()
    assert data["execution_enabled"] is False
    assert data["runtime_actions"] == []
    assert data["pipeline"] == ["component_review", "external_mesh_validation", "rod_creation", "rod_meshing", "materials", "connections", "case", "checks", "export"]
    assert "build_case" in data["blocked_actions"]
    assert "import_step" in data["blocked_actions"]
    assert "export_inp" in data["blocked_actions"]
    assert data["model_processing_status"] == "not_run"


def test_bundle_has_required_scripts_and_pins_hashes():
    installed_bundle = bundle_path().resolve()
    assert installed_bundle.is_dir()
    result = check_bundle(installed_bundle)
    assert result["ok"] is True
    assert result["script_count"] >= 9
    assert "3bar_batch.tcl" in result["files"]
    assert "mat_pro.tcl" in result["files"]
    assert "Mat/MaterialMapping.csv" in result["files"]
    assert "mesh/NewTetmesh.tcl" in result["files"]
    assert all(row["sha256"] and row["status"] == "present" for row in result["files"].values())
    assert result["requires_local_configuration"] is True
    assert check_bundle(BUNDLE)["files"] == result["files"]


def test_missing_dependency_is_reported_without_executing(tmp_path):
    response = check_bundle(tmp_path)
    assert response["ok"] is False
    assert response["files"]["3bar.tcl"]["status"] == "missing"
    assert response["model_processing_status"] == "not_run"


def test_plan_never_opens_or_changes_model(tmp_path):
    model = tmp_path / "source.hm"
    model.write_bytes(b"placeholder")
    before = model.read_bytes()
    result = plan(str(model), "Metal", "Plastic")
    assert result["execution_enabled"] is False
    assert result["model_processing_status"] == "not_run"
    assert result["input_path"] == str(model)
    assert result["components_are_verified"] is False
    assert model.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["source.hm"]


def test_plan_rejects_ambiguous_components(tmp_path):
    model = tmp_path / "source.hm"
    model.write_bytes(b"placeholder")
    with pytest.raises(ValueError, match="distinct"):
        plan(str(model), "same", "same")


def test_plan_rejects_attempt_to_run_batch(tmp_path):
    model = tmp_path / "source.hm"
    model.write_bytes(b"placeholder")
    with pytest.raises(TypeError):
        plan(str(model), "Metal", "Plastic", action="build_case")
