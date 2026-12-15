from pathlib import Path
import shutil
import subprocess
import pytest

from glassmesh.executor import DRIVER, BUNDLED_CORE


def test_driver_loads_and_exposes_contract_without_hypermesh(tmp_path):
    tcl = shutil.which("tclsh")
    if tcl is None:
        pytest.skip("tclsh not installed")
    code = tmp_path / "parse.tcl"
    code.write_text('source -encoding utf-8 [lindex $argv 0]\nputs [llength [info commands ::GlassMeshBridge::run]]\n', encoding="utf-8")
    # Loading driver should only define procedures; never execute a mesh operation.
    done = subprocess.run([tcl, str(code), str(DRIVER)], capture_output=True, timeout=20)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert done.stdout.strip() == b"1"


def test_bundled_core_parses_without_gui(tmp_path):
    tcl = shutil.which("tclsh")
    if tcl is None:
        pytest.skip("tclsh not installed")
    code = tmp_path / "parse.tcl"
    code.write_text('source -encoding utf-8 [lindex $argv 0]\nputs [llength [info commands ::Glassmesh::finishGlassMesh]]\n', encoding="utf-8")
    done = subprocess.run([tcl, str(code), str(BUNDLED_CORE)], capture_output=True, timeout=20)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert done.stdout.strip() == b"1"


def test_driver_resolves_installed_template_without_external_ini(tmp_path):
    tkinter = pytest.importorskip("tkinter")
    tcl = tkinter.Tcl()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    resources = tmp_path / "resources"
    resources.mkdir()
    tcl.setvar("::GlassMeshBridge::scriptDir", str(resources))
    template = tmp_path / "templates" / "feoutput" / "abaqus" / "explicit"
    template.mkdir(parents=True)
    tcl.eval("proc ::hm_info {args} {return $::template_root}")
    tcl.setvar("::template_root", str(tmp_path / "templates"))
    tcl.call("::GlassMeshBridge::ensureSetTemplate")
    assert (tmp_path / "hypermesh.ini").read_text(encoding="utf-8").strip() == template.as_posix()


def test_core_accepts_template_directory(tmp_path):
    tkinter = pytest.importorskip("tkinter")
    tcl = tkinter.Tcl()
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    resources = tmp_path / "resources"
    resources.mkdir()
    template = tmp_path / "templates" / "feoutput" / "abaqus" / "explicit"
    template.mkdir(parents=True)
    (tmp_path / "hypermesh.ini").write_text(str(template), encoding="utf-8")
    tcl.setvar("::Glassmesh::scriptDir", str(resources))
    tcl.eval("proc ::*templatefileset {path} {set ::selected_template $path}")
    tcl.call("::Glassmesh::prepareSetTemplate")
    assert tcl.eval("set ::selected_template") == str(template)
