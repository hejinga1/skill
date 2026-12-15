"""RED integration boundary: the archived Tcl must remain untouched, while private
batch execution removes duplicate wizard initialization and uses local settings."""
from pathlib import Path
import json
import pytest

from threebar.runtime import NativeRunner, RuntimeError3Bar


def test_staged_batch_is_patched_only_in_private_copy(tmp_path, monkeypatch):
    """A fake hmbatch can inspect staged Tcl and emit a protocol response."""
    source = Path(__file__).resolve().parents[1] / "src/threebar/assets/3Bar/3bar_batch.tcl"
    before = source.read_bytes()
    exe = tmp_path / "fake-hmbatch.py"
    exe.write_text("import os,pathlib,sys\n"
                   "scripts=pathlib.Path(os.environ['BATCH_SCRIPT_DIR'])\n"
                   "text=(scripts/'3bar_batch.tcl').read_text(encoding='utf-8')\n"
                   "assert text.count('::Batch::LoadWizard') == 2\n"
                   "assert (scripts/'hypermesh.ini').is_file()\n"
                   "assert pathlib.Path(os.environ['NEWTETMESH_SIMLAB_PATH']).is_file()\n"
                   "pathlib.Path(os.environ['BATCH_OUTPUT']).write_text('status=ok\\ncomponent_count=1\\ncomp.0.name=Metal\\ncomp.0.solids=1\\ncomp.0.solid_ids=11\\n',encoding='utf-8')\n", encoding="utf-8")
    import sys
    cfg = {"hmbatch_path": sys.executable, "simlab_path": sys.executable,
           "template_path": str(exe), "diagnostics_dir": str(tmp_path / "diagnostics")}
    # The real runner always invokes hmbatch -tcl driver; patch Popen to make
    # the fake see equivalent env without changing real native launch behavior.
    import threebar.runtime as rt
    original = rt.subprocess.Popen
    def spawn(argv, **kwargs):
        return original([sys.executable, str(exe)], **kwargs)
    monkeypatch.setattr(rt.subprocess, "Popen", spawn)
    result = NativeRunner(cfg)("inspect", {"hm_path": "sample.hm"})
    assert result["status"] == "ok"
    assert result["components"] == [{"name": "Metal", "has_mesh": False, "solids": 1, "solid_ids": ["11"]}]
    assert source.read_bytes() == before


def test_native_step_import_decodes_complete_component_inventory(tmp_path, monkeypatch):
    import sys

    class FakeProcess:
        returncode = 0

        def __init__(self, argv, **kwargs):
            Path(kwargs["env"]["BATCH_OUTPUT"]).write_text(
                "status=ok\ncomponent_count=2\n"
                "comp.0.name=Part001\ncomp.0.solids=2\ncomp.0.elems=0\ncomp.0.class=other\n"
                "comp.1.name=HintMetal\ncomp.1.solids=1\ncomp.1.elems=3\ncomp.1.class=metal\n"
                "metal_candidates=HintMetal\nplastic_candidates=\nother_candidates=Part001\n",
                encoding="utf-8")

        def communicate(self, timeout):
            return b"", None

    monkeypatch.setattr("threebar.runtime.subprocess.Popen", FakeProcess)
    cfg = {"hmbatch_path": sys.executable, "simlab_path": sys.executable,
           "template_path": sys.executable, "diagnostics_dir": str(tmp_path / "diagnostics")}
    result = NativeRunner(cfg)("import_step", {"step_path": "mock.step", "merge": False})
    assert result["components"] == [
        {"name": "Part001", "solids": 2, "elems": 0, "class": "other"},
        {"name": "HintMetal", "solids": 1, "elems": 3, "class": "metal"},
    ]
    assert result["other_candidates"] == ["Part001"]
