"""Name-based recommendations are hints, never permission to merge components."""
from pathlib import Path

import pytest

from threebar.workflow import ThreeBar, WorkflowError


@pytest.mark.parametrize("name,is_midframe,material,keywords", [
    ("04_HSG_MET_1", True, "metal", ["HSG", "MET"]),
    ("04_MID_METAL_1", True, "metal", ["MID", "METAL"]),
    ("hsg_pla_01", True, "plastic", ["HSG", "PLA"]),
    ("mid-plastic-02", True, "plastic", ["MID", "PLASTIC"]),
    ("HsgMetal01", True, "metal", ["HSG", "METAL"]),
    ("MidPlastic01", True, "plastic", ["MID", "PLASTIC"]),
    ("HSG_MID_MET", True, "metal", ["HSG", "MID", "MET"]),
    ("BRACKET_MET", False, "metal", ["MET"]),
    ("COVER_METAL", False, "metal", ["METAL"]),
    ("BUTTON_PLA", False, "plastic", ["PLA"]),
    ("COVER_PLASTIC", False, "plastic", ["PLASTIC"]),
    ("HSG_PART", True, "unknown", ["HSG"]),
    ("MID_PART", True, "unknown", ["MID"]),
    ("Part001", False, "unknown", []),
    ("MID_MET_PLA", True, "ambiguous", ["MID", "MET", "PLA"]),
    ("HSG_METAL_PLASTIC", True, "ambiguous", ["HSG", "METAL", "PLASTIC"]),
    ("BRACKET_MET_PLA", False, "ambiguous", ["MET", "PLA"]),
])
def test_keyword_recommendation(name, is_midframe, material, keywords):
    from threebar.naming import recommend_components
    result = recommend_components([{"name": name}])
    assert result["classification"]["components"] == [{
        "name": name, "is_midframe": is_midframe, "material": material,
        "matched_keywords": keywords,
    }]
    assert result["classification"]["requires_confirmation"] is True
    assert result["mid_candidates"] == ([name] if is_midframe else [])
    assert result["metal_candidates"] == ([name] if material == "metal" else [])
    assert result["plastic_candidates"] == ([name] if material == "plastic" else [])
    assert result["other_candidates"] == ([name] if material in ("unknown", "ambiguous") else [])
    assert result["ambiguous_candidates"] == ([name] if material == "ambiguous" else [])
    assert result["mid_metal_candidates"] == ([name] if is_midframe and material == "metal" else [])
    assert result["mid_plastic_candidates"] == ([name] if is_midframe and material == "plastic" else [])


@pytest.mark.parametrize("suffix", [".step", ".hm"])
def test_inspection_recommends_without_selecting_or_merging(tmp_path, suffix):
    source = tmp_path / ("raw" + suffix)
    source.write_bytes(b"fake model")
    names = ["HSG_MET_1", "MID_PLASTIC_1", "BRACKET_MET", "MID_MET_PLA", "Part001"]
    entries = [{"name": name} for name in names]
    calls = []

    def fake(action, params):
        calls.append((action, params.copy()))
        if action == "import_step":
            assert params["merge"] is False
            Path(params["hm_path"]).write_bytes(b"unmerged HM")
        else:
            assert action == "inspect"
        # No candidate groups reported: local keyword hints must be used as fallback.
        return {"status": "ok", "components": entries}

    svc = ThreeBar(config={}, executor=fake)
    draft = svc.prepare(str(source), metal_component="HSG_MET_1", plastic_component="MID_PLASTIC_1",
                        output_dir=str(tmp_path / "out"))
    inspected = svc.inspect(draft)
    hints = inspected["inspection"]
    assert hints["components"] == entries
    assert hints["mid_metal_candidates"] == ["HSG_MET_1"]
    assert hints["mid_plastic_candidates"] == ["MID_PLASTIC_1"]
    assert hints["metal_candidates"] == ["HSG_MET_1", "BRACKET_MET"]
    assert hints["ambiguous_candidates"] == ["MID_MET_PLA"]
    assert hints["other_candidates"] == ["MID_MET_PLA", "Part001"]
    assert inspected["metal_component"] == draft["metal_component"]
    assert inspected["plastic_component"] == draft["plastic_component"]
    assert inspected["requires_confirmation"] is True
    assert len(calls) == 1
    with pytest.raises(WorkflowError, match="confirm"):
        svc.execute(inspected, confirmed=False)
    if suffix == ".step":
        assert inspected["status"] == "requires_selection"
        with pytest.raises(WorkflowError, match="confirm"):
            svc.classify_step(inspected, metal_components=hints["mid_metal_candidates"],
                              plastic_components=hints["mid_plastic_candidates"], confirmed=False)
    assert len(calls) == 1


def test_native_candidate_groups_override_local_keyword_hints(tmp_path):
    """HyperMesh-side classification (and explicit overrides) wins over name guessing."""
    source = tmp_path / "raw.hm"
    source.write_bytes(b"fake model")
    entries = [{"name": "Part001"}, {"name": "Part002"}]

    def fake(action, params):
        return {"status": "ok", "components": entries,
                "metal_candidates": ["Part002"], "plastic_candidates": [],
                "other_candidates": ["Part001"]}

    svc = ThreeBar(config={}, executor=fake)
    draft = svc.prepare(str(source), metal_component="Metal", plastic_component="Plastic",
                        output_dir=str(tmp_path / "out"))
    hints = svc.inspect(draft)["inspection"]
    assert hints["metal_candidates"] == ["Part002"]
    assert hints["plastic_candidates"] == []
    assert hints["other_candidates"] == ["Part001"]
    # Mid-frame/ambiguous groupings stay local because the driver does not report them.
    assert hints["mid_metal_candidates"] == []
    assert hints["ambiguous_candidates"] == []
