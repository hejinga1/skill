"""RED tests for an independent, gated full 3Bar workflow."""
from pathlib import Path
import json

import pytest

from threebar.workflow import ThreeBar, WorkflowError


def make_model(tmp_path):
    p = tmp_path / "source.hm"
    p.write_bytes(b"nonproduction dummy")
    return p


def config(tmp_path):
    for name in ("hmbatch.exe", "simlab.bat", "abaqus.tpl"):
        (tmp_path / name).write_bytes(b"demo")
    return {"hmbatch_path": str(tmp_path / "hmbatch.exe"), "simlab_path": str(tmp_path / "simlab.bat"),
            "template_path": str(tmp_path / "abaqus.tpl")}


def test_prepare_does_not_write_and_has_explicit_confirmation(tmp_path):
    source = make_model(tmp_path)
    svc = ThreeBar(config=config(tmp_path))
    draft = svc.prepare(str(source), metal_component="MID-METAL-TM-AL6013", plastic_component="MID-PLASTIC-TM-PBT40GCOH", output_dir=str(tmp_path / "output"))
    assert draft["source_sha256"]
    assert draft["requires_confirmation"] is True
    assert draft["source_components_verified"] is False
    assert draft["status"] == "requires_inspection"
    assert sorted(x.name for x in tmp_path.iterdir()) == ["abaqus.tpl", "hmbatch.exe", "simlab.bat", "source.hm"]


def test_execute_refuses_uninspected_and_unconfirmed(tmp_path):
    model = make_model(tmp_path)
    svc = ThreeBar(config=config(tmp_path), executor=lambda *a, **k: pytest.fail("native executor was reached"))
    draft = svc.prepare(str(model), metal_component="Metal", plastic_component="Plastic", output_dir=str(tmp_path / "output"))
    with pytest.raises(WorkflowError, match="confirm"):
        svc.execute(draft, confirmed=False)
    with pytest.raises(WorkflowError, match="inspect"):
        svc.execute(draft, confirmed=True)
    assert not (tmp_path / "output").exists()


def test_execute_requires_exact_inspected_component_selection(tmp_path):
    model = make_model(tmp_path)
    def fake(action, params):
        assert action == "inspect"
        return {"status": "ok", "components": [{"name": "Metal", "has_mesh": True}, {"name": "Plastic", "has_mesh": True}]}
    svc = ThreeBar(config=config(tmp_path), executor=fake)
    draft = svc.prepare(str(model), metal_component="Metal", plastic_component="Wrong", output_dir=str(tmp_path / "output"))
    inspected = svc.inspect(draft)
    assert inspected["status"] == "requires_selection"
    with pytest.raises(WorkflowError, match="component"):
        svc.execute(inspected, confirmed=True)


def test_full_run_stages_copy_and_checks_both_inps(tmp_path):
    model = make_model(tmp_path)
    actions = []
    def fake(action, params):
        actions.append(action)
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal", "has_mesh": False}, {"name": "Plastic", "has_mesh": False}]}
        if action == "build_case":
            assert Path(params["hm_path"]).read_bytes() == model.read_bytes()
            output = Path(params["hm_path"]).with_name(Path(params["hm_path"]).stem + "_3bar.hm")
            output.write_bytes(b"built model")
            return {"status": "ok", "copy_path": str(output), "check_passed": "1", "check_details": ["mesh=OK", "material=OK", "connect=OK", "rod=OK", "load=OK", "output=OK", "template=OK"], "final_components": ["Metal", "Plastic"]}
        if action == "export_inp":
            d = Path(params["copy_path"]).parent
            files = [d / "case_FRONT_3bar.inp", d / "case_BACK_3bar.inp"]
            from test_inp_validation import deck
            for p, direction in zip(files,('FRONT','BACK')):
                p.write_text(deck(direction),encoding='utf-8')
            return {"status": "ok", "inp_files": [str(p) for p in files]}
        raise AssertionError(action)
    svc = ThreeBar(config=config(tmp_path), executor=fake)
    draft = svc.prepare(str(model), metal_component="Metal", plastic_component="Plastic", output_dir=str(tmp_path / "output"))
    inspected = svc.inspect(draft)
    result = svc.execute(inspected, confirmed=True)
    assert actions == ["inspect", "build_case", "export_inp"]
    assert result["status"] == "passed"
    assert result["check_passed"] is True
    assert len(result["inp_files"]) == 2
    assert model.read_bytes() == b"nonproduction dummy"
    assert (tmp_path / "output").is_dir()


def test_changed_source_blocks_execution(tmp_path):
    model = make_model(tmp_path)
    def fake(action, params):
        return {"status": "ok", "components": [{"name": "Metal"}, {"name": "Plastic"}]}
    svc = ThreeBar(config=config(tmp_path), executor=fake)
    draft = svc.prepare(str(model), metal_component="Metal", plastic_component="Plastic", output_dir=str(tmp_path / "output"))
    inspected = svc.inspect(draft)
    model.write_bytes(b"changed")
    with pytest.raises(WorkflowError, match="changed"):
        svc.execute(inspected, confirmed=True)
    assert not (tmp_path / "output").exists()


def test_failed_checks_never_claim_success(tmp_path):
    model = make_model(tmp_path)
    def fake(action, params):
        if action == "inspect": return {"status": "ok", "components": [{"name": "Metal"}, {"name": "Plastic"}]}
        if action == "build_case":
            dest = Path(params["hm_path"]).with_name(Path(params["hm_path"]).stem + "_3bar.hm")
            dest.write_bytes(b"partial")
            return {"status": "ok", "copy_path": str(dest), "check_passed": "0", "check_details": ["mesh=FAIL"]}
        raise AssertionError("export must not run")
    svc = ThreeBar(config=config(tmp_path), executor=fake)
    draft = svc.prepare(str(model), metal_component="Metal", plastic_component="Plastic", output_dir=str(tmp_path / "output"))
    result = svc.execute(svc.inspect(draft), confirmed=True)
    assert result["status"] == "failed"
    assert result["check_passed"] is False
    assert result["inp_files"] == []


def test_existing_output_is_not_overwritten(tmp_path):
    model = make_model(tmp_path)
    output = tmp_path / "output"
    output.mkdir()
    svc = ThreeBar(config=config(tmp_path))
    with pytest.raises(WorkflowError, match="exists"):
        svc.prepare(str(model), metal_component="Metal", plastic_component="Plastic", output_dir=str(output))
