from pathlib import Path
import pytest
from threebar.workflow import ThreeBar, WorkflowError


def config(tmp_path):
    return {"hmbatch_path": str(tmp_path / "hmbatch.exe"), "simlab_path": str(tmp_path / "simlab.bat"),
            "template_path": str(tmp_path / "explicit")}


def test_step_import_does_not_merge_before_selection(tmp_path):
    source = tmp_path / "raw.stp"
    source.write_bytes(b"STEP fake")
    calls = []
    def fake(action, params):
        calls.append(action)
        assert action == "import_step"
        assert params["merge"] is False
        candidate = Path(params["hm_path"])
        candidate.write_bytes(b"unmerged HM")
        return {"status": "ok", "hm_path": str(candidate), "metal_candidates": ["metal_candidate"],
                "plastic_candidates": ["plastic_candidate"],
                "other_candidates": ["Part001"],
                "components": [{"name": "metal_candidate"}, {"name": "plastic_candidate"}, {"name": "Part001"}]}
    svc = ThreeBar(config=config(tmp_path), executor=fake)
    draft = svc.prepare(str(source), metal_component="Metal", plastic_component="Plastic", output_dir=str(tmp_path / "output"))
    result = svc.inspect(draft)
    assert result["status"] == "requires_selection"
    assert result["inspection"]["other_candidates"] == ["Part001"]
    assert [row["name"] for row in result["inspection"]["components"]] == ["metal_candidate", "plastic_candidate", "Part001"]
    assert calls == ["import_step"]
    assert source.read_bytes() == b"STEP fake"


def test_step_requires_explicit_confirmed_classification_for_merge(tmp_path):
    source = tmp_path / "raw.step"
    source.write_bytes(b"STEP fake")
    actions = []
    def fake(action, params):
        actions.append((action, params.copy()))
        if action == "import_step":
            target = Path(params["hm_path"])
            target.write_bytes(b"HM")
            if params["merge"]:
                return {"status": "ok", "merge_verified": "1", "metal_solid_count": "1", "plastic_solid_count": "1",
                        "metal_solid_ids": ["1"], "plastic_solid_ids": ["2"]}
            return {"status": "ok", "hm_path": str(target), "metal_candidates": ["cand_m"],
                    "plastic_candidates": ["cand_p"], "components": [{"name": "cand_m", "solids": 1}, {"name": "cand_p", "solids": 1}]}
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal", "solids": 1, "solid_ids": ["1"]},
                                                       {"name": "Plastic", "solids": 1, "solid_ids": ["2"]}]}
        raise AssertionError(action)
    svc = ThreeBar(config=config(tmp_path), executor=fake)
    draft = svc.prepare(str(source), metal_component="Metal", plastic_component="Plastic", output_dir=str(tmp_path / "output"))
    inspected = svc.inspect(draft)
    with pytest.raises(WorkflowError, match="confirm"):
        svc.classify_step(inspected, metal_components=["cand_m"], plastic_components=["cand_p"], confirmed=False)
    assert len(actions) == 1
    selected = svc.classify_step(inspected, metal_components=["cand_m"], plastic_components=["cand_p"], confirmed=True)
    assert selected["status"] == "requires_external_meshing"
    assert actions[1][0] == "import_step" and actions[1][1]["merge"] is True
    assert actions[2][0] == "inspect"
