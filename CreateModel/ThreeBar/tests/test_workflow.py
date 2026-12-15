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
            stem = Path(params["copy_path"]).stem
            files = [d / f"{stem}_FRONT_8mm.inp", d / f"{stem}_BACK_8mm.inp"]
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
    assert Path(result["hm_path"]).name == "source_3bar.hm"
    assert {Path(p).name for p in result["inp_files"]} == {"source_FRONT_8mm.inp", "source_BACK_8mm.inp"}
    assert {p.name for p in (tmp_path / "output").iterdir()} == {
        "source_3bar.hm", "source_FRONT_8mm.inp", "source_BACK_8mm.inp"}
    assert model.read_bytes() == b"nonproduction dummy"
    assert (tmp_path / "output").is_dir()


def test_prepare_defaults_output_to_source_sidecar(tmp_path):
    model = make_model(tmp_path)
    svc = ThreeBar(config=config(tmp_path))
    draft = svc.prepare(str(model), metal_component="Metal", plastic_component="Plastic")
    assert Path(draft["output_dir"]) == tmp_path / "source_3bar"
    assert not (tmp_path / "source_3bar").exists()


def test_exported_inps_are_moved_next_to_hm_with_short_names(tmp_path):
    model = make_model(tmp_path)
    def fake(action, params):
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal"}, {"name": "Plastic"}]}
        if action == "build_case":
            hm = Path(params["hm_path"]).with_name(Path(params["hm_path"]).stem + "_3bar.hm")
            hm.write_bytes(b"built model")
            return {"status": "ok", "copy_path": str(hm), "check_passed": "1",
                    "check_details": [f"{key}=OK" for key in ("mesh", "material", "connect", "rod", "load", "output", "template")]}
        if action == "export_inp":
            hm = Path(params["copy_path"])
            nested = tmp_path / "diagnostics" / "inp-export"
            nested.mkdir(parents=True)
            from test_inp_validation import deck
            files = []
            for direction in ("FRONT", "BACK"):
                path = nested / f"{hm.stem}_{direction}_8mm.inp"
                path.write_text(deck(direction), encoding="utf-8")
                files.append(str(path))
            return {"status": "ok", "inp_files": files}
        raise AssertionError(action)
    svc = ThreeBar(config=config(tmp_path), executor=fake)
    result = svc.execute(svc.inspect(svc.prepare(str(model), metal_component="Metal",
                                                  plastic_component="Plastic")), confirmed=True)
    assert result["status"] == "passed"
    target = tmp_path / "source_3bar"
    assert {Path(p).parent for p in result["inp_files"]} == {target}
    assert {Path(p).name for p in result["inp_files"]} == {"source_FRONT_8mm.inp", "source_BACK_8mm.inp"}
    assert {p.name for p in target.iterdir()} == {
        "source_3bar.hm", "source_FRONT_8mm.inp", "source_BACK_8mm.inp"}
    assert not (target / "3bar").exists()


def test_invalid_inps_are_not_published_to_output(tmp_path):
    model = make_model(tmp_path)
    output = tmp_path / "output"
    diagnostics = tmp_path / "diagnostics" / "inp-export"
    def fake(action, params):
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal"}, {"name": "Plastic"}]}
        if action == "build_case":
            hm = Path(params["hm_path"]).with_name(Path(params["hm_path"]).stem + "_3bar.hm")
            hm.write_bytes(b"built model")
            return {"status": "ok", "copy_path": str(hm), "check_passed": "1",
                    "check_details": [f"{key}=OK" for key in ("mesh", "material", "connect", "rod", "load", "output", "template")]}
        if action == "export_inp":
            diagnostics.mkdir(parents=True)
            files = []
            for direction in ("FRONT", "BACK"):
                path = diagnostics / f"source_3bar_{direction}_8mm.inp"
                path.write_text("invalid deck", encoding="utf-8")
                files.append(str(path))
            return {"status": "ok", "inp_files": files}
        raise AssertionError(action)
    svc = ThreeBar(config=config(tmp_path), executor=fake)
    plan = svc.prepare(str(model), metal_component="Metal", plastic_component="Plastic", output_dir=str(output))
    result = svc.execute(svc.inspect(plan), confirmed=True)
    assert result["status"] == "failed"
    assert not list(output.glob("*.inp"))
    assert len(list(diagnostics.glob("*.inp"))) == 2


def test_staged_hm_mode_keeps_only_first_step_hm_and_final_inps(tmp_path):
    output = tmp_path / "out"
    output.mkdir()
    source = output / "model-01.hm"
    source.write_bytes(b"first step HM")
    (output / "model-01_FRONT_8mm.inp").write_text("stale front")
    (output / "model-01_BACK_8mm.inp").write_text("stale back")
    cfg = config(tmp_path)
    cfg["diagnostics_dir"] = str(tmp_path / "diagnostics")
    work_dirs = []

    def fake(action, params):
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal"}, {"name": "Plastic"}]}
        if action == "build_case":
            work_dirs.append(Path(params["hm_path"]).parent)
            hm = Path(params["hm_path"]).with_name(Path(params["hm_path"]).stem + "_3bar.hm")
            hm.write_bytes(b"temporary built HM")
            return {"status": "ok", "copy_path": str(hm), "check_passed": "1",
                    "check_details": [f"{key}=OK" for key in ("mesh", "material", "connect", "rod", "load", "output", "template")]}
        if action == "export_inp":
            from test_inp_validation import deck
            export_dir = Path(params["copy_path"]).parent / "inp-export"
            export_dir.mkdir()
            files = []
            for direction in ("FRONT", "BACK"):
                path = export_dir / f"input_3bar_{direction}_8mm.inp"
                path.write_text(deck(direction), encoding="utf-8")
                files.append(str(path))
            return {"status": "ok", "inp_files": files}
        raise AssertionError(action)

    svc = ThreeBar(config=cfg, executor=fake)
    plan = svc.prepare(str(source), metal_component="Metal", plastic_component="Plastic", staged_hm=True)
    assert Path(plan["output_dir"]) == output
    result = svc.execute(svc.inspect(plan), confirmed=True)
    assert result["status"] == "passed"
    assert Path(result["hm_path"]) == source
    assert result["staged_hm"] is True
    assert result["built_hm_retained"] is False
    assert source.read_bytes() == b"first step HM"
    assert {path.name for path in output.iterdir()} == {
        "model-01.hm", "model-01_FRONT_8mm.inp", "model-01_BACK_8mm.inp"}
    assert all(Path(path).read_text(encoding="utf-8") not in {"stale front", "stale back"} for path in result["inp_files"])
    assert work_dirs and all(not path.exists() for path in work_dirs)


def test_staged_hm_mode_rejects_step_and_non_short_names(tmp_path):
    step = tmp_path / "model.stp"
    step.write_bytes(b"STEP")
    hm = tmp_path / "model.hm"
    hm.write_bytes(b"HM")
    svc = ThreeBar(config=config(tmp_path))
    with pytest.raises(WorkflowError, match="first-step HM"):
        svc.prepare(str(step), metal_component="Metal", plastic_component="Plastic", staged_hm=True)
    with pytest.raises(WorkflowError, match="short"):
        svc.prepare(str(hm), metal_component="Metal", plastic_component="Plastic", staged_hm=True)
    dedicated = tmp_path / "dedicated"
    dedicated.mkdir()
    staged = dedicated / "model-01.hm"
    staged.write_bytes(b"HM")
    (dedicated / "notes.txt").write_text("user data")
    with pytest.raises(WorkflowError, match="unrelated"):
        svc.prepare(str(staged), metal_component="Metal", plastic_component="Plastic", staged_hm=True)


def test_staged_hm_mode_rejects_diagnostics_inside_output(tmp_path):
    output = tmp_path / "out"
    output.mkdir()
    source = output / "model-01.hm"
    source.write_bytes(b"HM")
    cfg = config(tmp_path)
    cfg["diagnostics_dir"] = str(output / "diagnostics")
    svc = ThreeBar(config=cfg)
    with pytest.raises(WorkflowError, match="diagnostics_dir"):
        svc.prepare(str(source), metal_component="Metal", plastic_component="Plastic", staged_hm=True)


def test_failed_staged_rerun_moves_old_inps_to_recovery(tmp_path):
    output = tmp_path / "out"
    output.mkdir()
    source = output / "model-01.hm"
    source.write_bytes(b"HM")
    old_front = output / "model-01_FRONT_8mm.inp"
    old_back = output / "model-01_BACK_8mm.inp"
    old_front.write_text("old front")
    old_back.write_text("old back")
    cfg = config(tmp_path)
    cfg["diagnostics_dir"] = str(tmp_path / "diagnostics")

    def fake(action, params):
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal"}, {"name": "Plastic"}]}
        if action == "build_case":
            hm = Path(params["hm_path"]).with_name(Path(params["hm_path"]).stem + "_3bar.hm")
            hm.write_bytes(b"partial")
            return {"status": "ok", "copy_path": str(hm), "check_passed": "0", "check_details": ["mesh=FAIL"]}
        raise AssertionError(action)

    svc = ThreeBar(config=cfg, executor=fake)
    plan = svc.prepare(str(source), metal_component="Metal", plastic_component="Plastic", staged_hm=True)
    result = svc.execute(svc.inspect(plan), confirmed=True)
    assert result["status"] == "failed"
    assert {path.name for path in output.iterdir()} == {"model-01.hm"}
    recovery = Path(result["recovery_dir"])
    assert {path.name for path in (recovery / "previous-inps").iterdir()} == {old_front.name, old_back.name}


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


@pytest.mark.parametrize("relative", ["notes.txt", "source_notes.hm", "3bar/user.txt"])
def test_existing_output_with_unrelated_files_is_not_overwritten(tmp_path, relative):
    model = make_model(tmp_path)
    output = tmp_path / "output"
    unrelated = output / relative
    unrelated.parent.mkdir(parents=True)
    unrelated.write_text("user data")
    svc = ThreeBar(config=config(tmp_path))
    with pytest.raises(WorkflowError, match="unrelated"):
        svc.prepare(str(model), metal_component="Metal", plastic_component="Plastic", output_dir=str(output))
    assert unrelated.read_text() == "user data"


def test_success_removes_all_task_diagnostics(tmp_path):
    model = make_model(tmp_path)
    cfg = config(tmp_path)
    diagnostics = tmp_path / "diagnostics"
    cfg["diagnostics_dir"] = str(diagnostics)
    task_dirs = [diagnostics / "threebar_inspect_1", diagnostics / "threebar_build_case_2",
                 diagnostics / "threebar_export_inp_3"]
    for path in task_dirs:
        path.mkdir(parents=True)
        (path / "native.log").write_text("temporary", encoding="utf-8")

    def fake(action, params):
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal"}, {"name": "Plastic"}],
                    "diagnostics_dir": str(task_dirs[0])}
        if action == "build_case":
            hm = Path(params["hm_path"]).with_name(Path(params["hm_path"]).stem + "_3bar.hm")
            hm.write_bytes(b"built model")
            return {"status": "ok", "copy_path": str(hm), "check_passed": "1",
                    "check_details": [f"{key}=OK" for key in ("mesh", "material", "connect", "rod", "load", "output", "template")],
                    "diagnostics_dir": str(task_dirs[1])}
        if action == "export_inp":
            from test_inp_validation import deck
            files = []
            for direction in ("FRONT", "BACK"):
                path = Path(params["copy_path"]).parent / f"source_3bar_{direction}_8mm.inp"
                path.write_text(deck(direction), encoding="utf-8")
                files.append(str(path))
            return {"status": "ok", "inp_files": files, "diagnostics_dir": str(task_dirs[2])}
        raise AssertionError(action)

    svc = ThreeBar(config=cfg, executor=fake)
    plan = svc.prepare(str(model), metal_component="Metal", plastic_component="Plastic",
                       output_dir=str(tmp_path / "output"))
    result = svc.execute(svc.inspect(plan), confirmed=True)
    assert result["status"] == "passed"
    assert set(result["diagnostics_cleaned"]) == {str(path) for path in task_dirs}
    assert all(not path.exists() for path in task_dirs)
    assert {path.name for path in (tmp_path / "output").iterdir()} == {
        "source_3bar.hm", "source_FRONT_8mm.inp", "source_BACK_8mm.inp"}


def test_same_task_rerun_replaces_previous_sidecar_output(tmp_path):
    model = make_model(tmp_path)
    sidecar = tmp_path / "source_3bar"
    sidecar.mkdir()
    (sidecar / "source_3bar.hm").write_bytes(b"stale model")
    (sidecar / "source_FRONT_8mm.inp").write_text("stale inp")
    def fake(action, params):
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal"}, {"name": "Plastic"}]}
        if action == "build_case":
            hm = Path(params["hm_path"]).with_name(Path(params["hm_path"]).stem + "_3bar.hm")
            hm.write_bytes(b"fresh model")
            return {"status": "ok", "copy_path": str(hm), "check_passed": "1",
                    "check_details": [f"{key}=OK" for key in ("mesh", "material", "connect", "rod", "load", "output", "template")]}
        if action == "export_inp":
            hm = Path(params["copy_path"])
            from test_inp_validation import deck
            files = []
            for direction in ("FRONT", "BACK"):
                path = hm.parent / f"{hm.stem}_{direction}_8mm.inp"
                path.write_text(deck(direction), encoding="utf-8")
                files.append(str(path))
            return {"status": "ok", "inp_files": files}
        raise AssertionError(action)
    svc = ThreeBar(config=config(tmp_path), executor=fake)
    result = svc.execute(svc.inspect(svc.prepare(str(model), metal_component="Metal",
                                                  plastic_component="Plastic")), confirmed=True)
    assert result["status"] == "passed"
    assert Path(result["hm_path"]).read_bytes() == b"fresh model"
    assert {p.name for p in sidecar.iterdir()} == {
        "source_3bar.hm", "source_FRONT_8mm.inp", "source_BACK_8mm.inp"}
    assert sidecar.is_dir()
