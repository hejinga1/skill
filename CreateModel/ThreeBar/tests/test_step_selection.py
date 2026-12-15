"""STEP keyword hints must not constrain explicitly confirmed component roles."""
from pathlib import Path

import pytest

from threebar.workflow import ThreeBar, WorkflowError


def imported_case(tmp_path, components=None):
    source = tmp_path / "raw.step"
    source.write_bytes(b"fake STEP")
    calls = []
    entries = components if components is not None else [
        {"name": "Part001", "solids": 1, "elems": 0, "class": "other"},
        {"name": "Part002", "solids": 1, "elems": 0, "class": "other"},
        {"name": "HintOnly", "solids": 1, "elems": 0, "class": "metal"},
    ]

    def fake(action, params):
        calls.append((action, params.copy()))
        if action == "import_step":
            Path(params["hm_path"]).write_bytes(b"fake HM")
            if params["merge"]:
                return {"status": "ok", "merge_verified": "1", "metal_solid_count": "1", "plastic_solid_count": "1",
                        "metal_solid_ids": ["1"], "plastic_solid_ids": ["2"]}
            return {"status": "ok", "components": entries,
                    "metal_candidates": ["HintOnly", "MissingHint"], "plastic_candidates": [],
                    "other_candidates": ["Part001", "Part002"]}
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal", "solids": 1, "solid_ids": ["1"]},
                                                       {"name": "Plastic", "solids": 1, "solid_ids": ["2"]}]}
        raise AssertionError(action)

    svc = ThreeBar(config={}, executor=fake)
    draft = svc.prepare(str(source), metal_component="Metal", plastic_component="Plastic",
                        output_dir=str(tmp_path / "out"))
    return svc, draft, calls


def test_explicit_classification_accepts_unrecognized_components(tmp_path):
    svc, draft, calls = imported_case(tmp_path)
    inspected = svc.inspect(draft)
    assert inspected["inspection"]["other_candidates"] == ["Part001", "Part002"]
    assert len(inspected["inspection"]["components"]) == 3
    selected = svc.classify_step(inspected, metal_components=["Part001"],
                                 plastic_components=["Part002"], confirmed=True)
    assert selected["status"] == "requires_external_meshing"
    assert selected["requires_confirmation"] is True
    assert calls[1][1]["metal_components"] == ["Part001"]
    assert calls[1][1]["plastic_components"] == ["Part002"]
    assert [action for action, _ in calls] == ["import_step", "import_step", "inspect"]


def test_explicit_classification_can_override_keyword_role(tmp_path):
    svc, draft, calls = imported_case(tmp_path)
    inspected = svc.inspect(draft)
    selected = svc.classify_step(inspected, metal_components=["Part001"],
                                 plastic_components=["HintOnly"], confirmed=True)
    assert selected["status"] == "requires_external_meshing"
    assert calls[1][1]["plastic_components"] == ["HintOnly"]


def test_step_plan_cannot_execute_before_external_meshing(tmp_path):
    svc, draft, calls = imported_case(tmp_path)
    inspected = svc.inspect(draft)
    selected = svc.classify_step(inspected, metal_components=["Part001"],
                                 plastic_components=["Part002"], confirmed=True)
    result = svc.execute(selected, confirmed=True)
    assert result["status"] == "blocked"
    assert result["reason"] == "external_meshing_required"
    assert result["next_action"] == "run_external_meshing_then_reprepare"
    assert [action for action, _ in calls] == ["import_step", "import_step", "inspect"]


def test_legacy_step_ready_plan_is_still_blocked(tmp_path):
    from threebar.workflow import _token
    svc, draft, calls = imported_case(tmp_path)
    inspected = svc.inspect(draft)
    selected = svc.classify_step(inspected, metal_components=["Part001"],
                                 plastic_components=["Part002"], confirmed=True)
    selected["status"] = "ready_to_confirm"
    selected["plan_id"] = _token(selected)
    result = svc.execute(selected, confirmed=True)
    assert result["status"] == "blocked"
    assert result["reason"] == "external_meshing_required"
    assert [action for action, _ in calls] == ["import_step", "import_step", "inspect"]


@pytest.mark.parametrize("metals,plastics,confirmed", [
    (["MissingHint"], ["Part002"], True),
    (["Unknown"], ["Part002"], True),
    (["Part001"], ["Part002"], False),
    ([], ["Part002"], True),
    (["Part001"], [], True),
    (["Part001", "Part001"], ["Part002"], True),
    (["Part001"], ["Part002", "Part002"], True),
    (["Part001"], ["Part001"], True),
])
def test_invalid_selection_never_starts_merge(tmp_path, metals, plastics, confirmed):
    svc, draft, calls = imported_case(tmp_path)
    inspected = svc.inspect(draft)
    with pytest.raises(WorkflowError):
        svc.classify_step(inspected, metal_components=metals,
                          plastic_components=plastics, confirmed=confirmed)
    assert len(calls) == 1
    assert not (tmp_path / "out" / "classified.hm").exists()


@pytest.mark.parametrize("components", [
    [], [{"name": "Part001"}, {"name": "Part001"}], [{}],
    [{"name": ""}], [{"name": 123}], ["Part001"], "Part001",
])
def test_invalid_imported_component_list_is_rejected(tmp_path, components):
    svc, draft, calls = imported_case(tmp_path, components)
    with pytest.raises(WorkflowError, match="component"):
        svc.inspect(draft)
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["source", "staged", "plan", "legacy_plan"])
def test_changed_or_incomplete_inspection_never_starts_merge(tmp_path, change):
    svc, draft, calls = imported_case(tmp_path)
    inspected = svc.inspect(draft)
    if change == "source":
        Path(inspected["input_path"]).write_bytes(b"changed STEP")
    elif change == "staged":
        Path(inspected["inspection"]["hm_path"]).write_bytes(b"changed HM")
    elif change == "plan":
        inspected["inspection"]["components"].append({"name": "Invented"})
    else:
        from threebar.workflow import _token
        del inspected["inspection"]["components"]
        inspected["plan_id"] = _token(inspected)
    with pytest.raises(WorkflowError):
        svc.classify_step(inspected, metal_components=["Part001"],
                          plastic_components=["Part002"], confirmed=True)
    assert len(calls) == 1
    assert not (tmp_path / "out" / "classified.hm").exists()
