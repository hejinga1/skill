"""Guarded 3Bar API adapter tests."""
from pathlib import Path
import pytest

from threebar.api import prepare_case, inspect_case, execute_case
from threebar.workflow import WorkflowError


def test_api_can_prepare_without_configured_runtime(tmp_path):
    source = tmp_path / "model.hm"
    source.write_bytes(b"demo")
    plan = prepare_case(str(source), "Metal", "Plastic", str(tmp_path / "out"))
    assert plan["status"] == "requires_inspection"
    assert not (tmp_path / "out").exists()


def test_api_execution_requires_confirmation_before_runtime(tmp_path):
    source = tmp_path / "model.hm"
    source.write_bytes(b"demo")
    plan = prepare_case(str(source), "Metal", "Plastic", str(tmp_path / "out"))
    with pytest.raises(WorkflowError, match="confirm"):
        execute_case(plan, confirmed=False)
