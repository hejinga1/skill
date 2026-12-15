"""Offline regression checks for the five review findings; no CAE launches."""
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from threebar.workflow import ThreeBar, WorkflowError, _token
from threebar.runtime import NativeRunner, RuntimeError3Bar, ensure_runtime


def prepared(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"model")
    calls = []
    def fake(action, params):
        calls.append((action, params))
        if action == "inspect":
            return {"status": "ok", "components": [{"name": "Metal"}, {"name": "Plastic"}]}
        return {"status": "error"}
    service = ThreeBar(config={}, executor=fake)
    plan = service.inspect(service.prepare(str(source), metal_component="Metal",
        plastic_component="Plastic", output_dir=str(tmp_path / "out")))
    return service, plan, calls


@pytest.mark.parametrize("key,value", [("hm_path", "original.hm"), ("update_only", True),
    ("action", "export_inp"), ("copy_path", "foreign.hm")])
def test_rehashed_unknown_parameters_never_reach_native(tmp_path, key, value):
    service, plan, calls = prepared(tmp_path)
    plan["parameters"][key] = value
    plan["plan_id"] = _token(plan)
    with pytest.raises(WorkflowError, match="parameter"):
        service.execute(plan, confirmed=True)
    assert len(calls) == 1
    assert not (tmp_path / "out").exists()


def test_rehashed_invalid_selection_rejected(tmp_path):
    service, plan, calls = prepared(tmp_path)
    plan["exclude"] = "Plastic"
    plan["plan_id"] = _token(plan)
    with pytest.raises(WorkflowError):
        service.execute(plan, confirmed=True)
    assert len(calls) == 1


def runtime_config(tmp_path):
    template = tmp_path / "explicit.tpl"
    template.write_text("fake export template")
    return {"hmbatch_path": sys.executable, "simlab_path": sys.executable,
            "template_path": str(template), "diagnostics_dir": str(tmp_path / "diagnostics")}


@pytest.mark.parametrize("template", ["", None, "   "])
def test_empty_template_rejected_before_process(tmp_path, template):
    config = runtime_config(tmp_path)
    config["template_path"] = template
    with patch("threebar.runtime.subprocess.Popen") as spawn:
        with pytest.raises(RuntimeError3Bar, match="template"):
            NativeRunner(config)("inspect", {"hm_path": "model.hm"})
    spawn.assert_not_called()


@pytest.mark.parametrize("duration", [0, -1, True, "bad", 1.5])
def test_invalid_timeout_rejected_before_process(tmp_path, duration):
    config = runtime_config(tmp_path)
    config["timeouts"] = {"inspect": duration}
    with patch("threebar.runtime.subprocess.Popen") as spawn:
        with pytest.raises(RuntimeError3Bar, match="timeout"):
            NativeRunner(config)("inspect", {"hm_path": "model.hm"})
    spawn.assert_not_called()


@pytest.mark.parametrize("failure", [KeyboardInterrupt(), OSError("pipe error"),
    subprocess.TimeoutExpired("fake", 1)])
def test_all_communication_failures_cleanup_and_retain_logs(tmp_path, failure):
    config = runtime_config(tmp_path)
    captured = {}
    class Process:
        returncode = None
        def __init__(self, argv, **kwargs):
            captured["log"] = Path(kwargs["env"]["BATCH_LOG"])
            captured["log"].write_text("native diagnostic")
        def communicate(self, timeout):
            raise failure
    with patch("threebar.runtime.subprocess.Popen", Process), patch("threebar.runtime._kill") as kill:
        with pytest.raises(BaseException):
            NativeRunner(config)("inspect", {"hm_path": "model.hm"})
    kill.assert_called_once()
    assert captured["log"].read_text() == "native diagnostic"


def step_case(tmp_path, collision=False, merge_ok=True, reloaded_ids=None):
    source = tmp_path / "source.step"
    source.write_bytes(b"STEP")
    calls = []
    inventory = [{"name": "PartM", "solids": 1}, {"name": "PartP", "solids": 2}]
    if collision:
        inventory.append({"name": "Metal", "solids": 9})
    def fake(action, params):
        calls.append(action)
        if action == "import_step":
            Path(params["hm_path"]).write_bytes(b"HM")
            if not params["merge"]:
                return {"status": "ok", "components": inventory}
            return {"status": "ok", "merge_verified": "1" if merge_ok else "0",
                "metal_solid_count": "1", "plastic_solid_count": "2",
                "metal_solid_ids": ["101"], "plastic_solid_ids": ["102", "103"]}
        return {"status": "ok", "components": [
            {"name": "Metal", "solids": 1, "solid_ids": reloaded_ids or ["101"]},
            {"name": "Plastic", "solids": 2, "solid_ids": ["102", "103"]}]}
    service = ThreeBar(config={}, executor=fake)
    plan = service.inspect(service.prepare(str(source), metal_component="Metal",
        plastic_component="Plastic", output_dir=str(tmp_path / "out")))
    return service, plan, calls


def test_step_target_collision_rejected_before_merge(tmp_path):
    service, plan, calls = step_case(tmp_path, collision=True)
    with pytest.raises(WorkflowError, match="target"):
        service.classify_step(plan, metal_components=["PartM"], plastic_components=["PartP"], confirmed=True)
    assert calls == ["import_step"]


def test_step_merge_receipt_and_reload_ids_must_match(tmp_path):
    service, plan, calls = step_case(tmp_path, reloaded_ids=["999"])
    with pytest.raises(WorkflowError, match="merge|solid"):
        service.classify_step(plan, metal_components=["PartM"], plastic_components=["PartP"], confirmed=True)


def test_step_failed_verification_never_inspects_or_confirms(tmp_path):
    service, plan, calls = step_case(tmp_path, merge_ok=False)
    with pytest.raises(WorkflowError, match="merge"):
        service.classify_step(plan, metal_components=["PartM"], plastic_components=["PartP"], confirmed=True)
    assert calls == ["import_step", "import_step"]


def test_step_complete_verified_merge_passes(tmp_path):
    service, plan, calls = step_case(tmp_path)
    result = service.classify_step(plan, metal_components=["PartM"], plastic_components=["PartP"], confirmed=True)
    assert result["status"] == "requires_external_meshing"
    assert calls == ["import_step", "import_step", "inspect"]


def test_native_movemark_failure_is_not_swallowed():
    tkinter = pytest.importorskip("tkinter")
    text = (Path(__file__).parents[1] / "src/threebar/assets/3Bar/3bar_batch.tcl").read_text(encoding="utf-8")
    interpreter = tkinter.Tcl()
    interpreter.eval(text[text.index("namespace eval ::Batch {"):].rsplit("\n::Batch::Main", 1)[0])
    interpreter.eval('''
        proc ::Batch::Log {args} {}
        proc ::Batch::ComponentExists {name} {return 1}
        proc ::*clearmark {args} {}
        proc ::*createmark {args} {}
        proc ::hm_marklength {args} {return 1}
        proc ::*movemark {args} {error "simulated move failure"}
    ''')
    assert interpreter.eval('catch {::Batch::MergeStepComps Metal {PartM}} message') == "1"
    assert "failure" in interpreter.eval("set message")


def test_external_mesh_validation_requires_non_rod_meshes():
    tkinter = pytest.importorskip("tkinter")
    text = (Path(__file__).parents[1] / "src/threebar/assets/3Bar/3bar_batch.tcl").read_text(encoding="utf-8")
    interpreter = tkinter.Tcl()
    interpreter.eval(text[text.index("namespace eval ::Batch {"):].rsplit("\n::Batch::Main", 1)[0])
    interpreter.eval('''
        namespace eval ::ThreeRodBendStep1 {}
        proc ::Batch::Log {args} {}
        proc ::ThreeRodBendStep1::IsBuiltInRodComponent {name} {
            return [expr {$name in {LoadRod SupportRod Support1 Support2 tempRod}}]
        }
        set ::meshState [dict create Metal 1 Plastic 0]
        proc ::ThreeRodBendStep1::GetMeshElementTypes {name} {
            if {[dict get $::meshState $name]} {return [list 1 present]}
            return [list 0 missing]
        }
    ''')
    assert interpreter.eval('catch {::Batch::ValidateExternalMeshes {Metal Plastic LoadRod SupportRod}} message') == "1"
    assert "Plastic" in interpreter.eval("set message")
    interpreter.eval('dict set ::meshState Plastic 1')
    assert interpreter.eval('::Batch::ValidateExternalMeshes {Metal Plastic LoadRod SupportRod}') == "1"


def test_build_case_does_not_call_external_meshing():
    text = (Path(__file__).parents[1] / "src/threebar/assets/3Bar/3bar_batch.tcl").read_text(encoding="utf-8")
    start = text.index("proc ::Batch::ActionBuildCase")
    end = text.index("proc ::Batch::ActionExportInp", start)
    action = text[start:end]
    assert "RunMeshDivision" not in action
    assert "ValidateExternalMeshes" in action


def test_failed_process_cleanup_preserves_resources_and_marks_receipt(tmp_path):
    config = runtime_config(tmp_path)
    captured = {}
    class Process:
        returncode = None
        def __init__(self, argv, **kwargs):
            captured["root"] = Path(kwargs["env"]["BATCH_LOG"]).parent
        def communicate(self, timeout):
            raise KeyboardInterrupt()
    with patch("threebar.runtime.subprocess.Popen", Process), patch("threebar.runtime._kill", side_effect=RuntimeError3Bar("cannot clean tree")):
        with pytest.raises(RuntimeError3Bar) as failed:
            NativeRunner(config)("inspect", {"hm_path": "model.hm"})
    assert failed.value.cleanup_required is True
    assert (captured["root"] / "scripts/3bar_batch.tcl").is_file()
    import json
    assert json.loads((captured["root"] / "outcome.json").read_text())["cleanup_required"]


def test_native_error_retains_request_response_stdout_and_log(tmp_path):
    config = runtime_config(tmp_path)
    class Process:
        returncode = 1
        def __init__(self, argv, **kwargs):
            Path(kwargs["env"]["BATCH_LOG"]).write_text("native detail")
            Path(kwargs["env"]["BATCH_OUTPUT"]).write_text("status=error\nerror=simulated error\n")
        def communicate(self, timeout):
            return b"stdout detail", None
    with patch("threebar.runtime.subprocess.Popen", Process):
        result = NativeRunner(config)("inspect", {"hm_path": "model.hm"})
    directory = Path(result["diagnostics_dir"])
    assert (directory / "request.txt").is_file()
    assert (directory / "response.txt").is_file()
    assert (directory / "native.log").read_text() == "native detail"
    assert (directory / "stdout.log").read_bytes() == b"stdout detail"
    assert not (directory / "scripts").exists()


def step_interpreter():
    tkinter = pytest.importorskip("tkinter")
    text = (Path(__file__).parents[1] / "src/threebar/assets/3Bar/3bar_batch.tcl").read_text(encoding="utf-8")
    interpreter = tkinter.Tcl()
    interpreter.eval(text[text.index("namespace eval ::Batch {"):].rsplit("\n::Batch::Main", 1)[0])
    interpreter.eval('''
        set ::solids {PartM {1} PartP {2 3}}
        set ::failMove 0
        proc ::Batch::Log {args} {}
        proc ::hm_entityinfo {operation type name args} {return [dict exists $::solids $name]}
        proc ::*clearmark {args} {}
        proc ::*createmark {type mark args} {set ::marked [dict get $::solids [lindex $args end]]}
        proc ::hm_getmark {args} {return $::marked}
        proc ::hm_marklength {args} {return [llength $::marked]}
        proc ::*createentity {type args} {dict set ::solids [string range [lindex $args end] 5 end] {}}
        proc ::*movemark {type mark target} {
            if {$::failMove} {error "simulated move failure"}
            set moving $::marked
            dict for {name members} $::solids {
                set keep {}; foreach id $members {if {$id ni $moving} {lappend keep $id}}
                dict set ::solids $name $keep
            }
            dict set ::solids $target [concat [dict get $::solids $target] $moving]
        }
    ''')
    return interpreter


def test_native_step_selection_and_verified_membership():
    interpreter = step_interpreter()
    assert interpreter.eval('::Batch::ValidateStepSelection Metal {PartM} Plastic {PartP} {PartM PartP}') == '1 {2 3}'
    assert interpreter.eval('::Batch::MergeStepComps Metal {PartM}') == '1'
    assert interpreter.eval('::Batch::MergeStepComps Plastic {PartP}') == '2'
    assert interpreter.eval('::Batch::VerifyStepMerge Metal {1}') == '1'
    assert interpreter.eval('::Batch::VerifyStepMerge Plastic {2 3}') == '2'
    assert interpreter.eval('catch {::Batch::VerifyStepMerge Plastic {2}}') == '1'


def test_native_step_unselected_target_rejected_before_moves():
    interpreter = step_interpreter()
    interpreter.eval('dict set ::solids Metal {99}')
    assert interpreter.eval('catch {::Batch::ValidateStepSelection Metal {PartM} Plastic {PartP} {Metal PartM PartP}} message') == '1'
    assert 'target' in interpreter.eval('set message')
    assert interpreter.eval('dict get $::solids Metal') == '99'


def test_kill_waits_for_owned_process_exit_on_windows():
    import os
    if os.name != "nt":
        pytest.skip("Windows taskkill contract")
    from threebar.runtime import _kill
    class Process:
        pid = 123456
        returncode = None
        def poll(self):
            return self.returncode
        def wait(self, timeout):
            assert timeout == 20
            self.returncode = -9
    process = Process()
    with patch("threebar.runtime.subprocess.run") as terminate:
        terminate.return_value.returncode = 0
        _kill(process)
    assert process.poll() == -9
    assert terminate.call_args.args[0] == ["taskkill", "/PID", "123456", "/T", "/F"]


def test_kill_failure_is_not_reported_as_success_on_windows():
    import os
    if os.name != "nt":
        pytest.skip("Windows taskkill contract")
    from threebar.runtime import _kill
    class Process:
        pid = 123456
        def poll(self):
            return None
    with patch("threebar.runtime.subprocess.run") as terminate:
        terminate.return_value.returncode = 1
        with pytest.raises(RuntimeError3Bar, match="termination failed"):
            _kill(Process())
