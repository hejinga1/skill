"""Output hygiene: native temporaries stay in diagnostics, not the deliverable directory."""
from pathlib import Path
import sys

import pytest

from threebar.runtime import NativeRunner, RuntimeError3Bar, cleanup_diagnostics


def test_native_runner_routes_temporaries_to_diagnostics(tmp_path, monkeypatch):
    template = tmp_path / "explicit.tpl"
    template.write_text("fake template", encoding="utf-8")
    captured = {}

    class FakeProcess:
        returncode = 0

        def __init__(self, argv, **kwargs):
            captured.update(kwargs["env"])
            Path(captured["BATCH_OUTPUT"]).write_text("status=ok\ncomponent_count=0\n", encoding="utf-8")

        def communicate(self, timeout):
            return b"", None

    monkeypatch.setattr("threebar.runtime.subprocess.Popen", FakeProcess)
    cfg = {"hmbatch_path": sys.executable, "simlab_path": sys.executable,
           "template_path": str(template), "diagnostics_dir": str(tmp_path / "diagnostics")}
    NativeRunner(cfg)("inspect", {"hm_path": "sample.hm"})
    root = Path(captured["BATCH_LOG"]).parent
    assert Path(captured["NEWTETMESH_TASK_DIR"]) == root / "newtetmesh"
    assert Path(captured["THREEBAR_INP_EXPORT_DIR"]) == root / "inp-export"


def test_newtetmesh_task_dir_honors_runtime_override(tmp_path, monkeypatch):
    tkinter = pytest.importorskip("tkinter")
    source = Path(__file__).parents[1] / "src/threebar/assets/3Bar/mesh/NewTetmesh.tcl"
    text = source.read_text(encoding="utf-8")
    block = text[text.index("proc ::NewTetmesh::TaskBaseDir"):text.index("proc ::NewTetmesh::RevealTaskDir")]
    interpreter = tkinter.Tcl()
    interpreter.eval("namespace eval ::NewTetmesh {}")
    interpreter.eval(block)
    interpreter.eval('proc hm_info {args} {return "D:/models/source.hm"}')
    task_root = tmp_path / "native-temp"
    monkeypatch.setenv("NEWTETMESH_TASK_DIR", str(task_root))
    task_dir = Path(interpreter.eval("::NewTetmesh::CreateTaskDir NewTetmesh"))
    assert task_dir.parent == task_root
    assert task_dir.is_dir()


def test_inp_export_dir_honors_runtime_override(tmp_path, monkeypatch):
    tkinter = pytest.importorskip("tkinter")
    source = Path(__file__).parents[1] / "src/threebar/assets/3Bar/3bar.tcl"
    text = source.read_text(encoding="utf-8")
    start = text.index("proc ::ThreeRodBend::ExportAutomaticCases")
    end = text.index("proc ::ThreeRodBend::MakeAbaqusJobName", start)
    interpreter = tkinter.Tcl()
    interpreter.eval("namespace eval ::ThreeRodBend {}")
    interpreter.eval(text[start:end])
    template = tmp_path / "explicit.tpl"
    template.write_text("fake template", encoding="utf-8")
    model = tmp_path / "source.hm"
    model.write_bytes(b"model")
    interpreter.eval("set ::ThreeRodBend::hypermeshpath {" + template.as_posix() + "}")
    interpreter.eval("set ::ThreeRodBend::LoadList {}")
    interpreter.eval("set ::model {" + model.as_posix() + "}")
    interpreter.eval("proc hm_answernext {args} {}")
    interpreter.eval("proc hm_info {args} {return $::model}")
    interpreter.eval("proc *writefile {args} {}")
    interpreter.eval("proc *setoption {args} {}")
    interpreter.eval("proc *clearmarkall {args} {}")
    export_dir = tmp_path / "inp-export"
    monkeypatch.setenv("THREEBAR_INP_EXPORT_DIR", str(export_dir))
    interpreter.eval("::ThreeRodBend::ExportAutomaticCases 10 1e-5")
    assert export_dir.is_dir()
    assert not (tmp_path / "3bar").exists()


def _cleanup_config(tmp_path):
    template = tmp_path / "explicit.tpl"
    template.write_text("fake template", encoding="utf-8")
    return {"hmbatch_path": sys.executable, "simlab_path": sys.executable,
            "template_path": str(template), "diagnostics_dir": str(tmp_path / "diagnostics")}


def test_cleanup_diagnostics_removes_only_owned_task_dirs(tmp_path):
    cfg = _cleanup_config(tmp_path)
    base = tmp_path / "diagnostics"
    owned = [base / "threebar_inspect_1", base / "threebar_build_case_2"]
    for path in owned:
        path.mkdir(parents=True)
        (path / "native.log").write_text("log", encoding="utf-8")
    unrelated = base / "other_task"
    unrelated.mkdir()
    removed = cleanup_diagnostics(cfg, [str(path) for path in owned])
    assert set(removed) == {str(path) for path in owned}
    assert all(not path.exists() for path in owned)
    assert unrelated.is_dir()


def test_cleanup_diagnostics_rejects_unowned_path(tmp_path):
    cfg = _cleanup_config(tmp_path)
    unowned = tmp_path / "threebar_not_owned"
    unowned.mkdir()
    with pytest.raises(RuntimeError3Bar, match="unowned"):
        cleanup_diagnostics(cfg, [str(unowned)])
    assert unowned.is_dir()
