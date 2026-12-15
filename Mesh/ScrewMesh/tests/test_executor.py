from pathlib import Path
from unittest.mock import patch

import pytest

from screwmesh.config import Config, ConfigurationError
from screwmesh.executor import BUNDLED_CORE, Executor, NativeError
from screwmesh.util import tcl_literal


class FakeProcess:
    def __init__(self, pid):
        self.pid = pid
        self.returncode = 0

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.returncode = -9


def test_structure_tet_meshopt_uses_upstream_argument_contract(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"offline placeholder")
    output = tmp_path / "out.hm"
    config = Config(str(tmp_path), str(tmp_path / "config.toml"), str(tmp_path / "runtime"),
                    str(tmp_path / "outputs"), hypermesh_path=str(tmp_path / "hmbatch.exe"),
                    simlab_path=str(tmp_path / "SimLab.exe"), meshopt_script=str(tmp_path / "meshopt.py"),
                    inpclean_script=str(tmp_path / "inpclean.py"))
    commands = []

    def spawn(command, **kwargs):
        commands.append(command)
        if "-tcl" in command:
            script = command[-1]
            if script.endswith("export.tcl"):
                (tmp_path / "job" / "mesh" / "exchange" / "temp.inp").write_bytes(b"inp")
            elif script.endswith("import.tcl"):
                output.write_bytes(b"optimized model")
        elif "-auto" in command:
            Path(command[4]).write_bytes(b"optimized inp")
        return FakeProcess(1000 + len(commands))

    values = {"component_names": ["PLATE"], "output_path": str(output),
              "baseline_path": str(tmp_path / "job" / "mesh" / "exchange" / "structure-baseline.tcldict"),
              "parameters": {"mesh_size": 0.5, "mesh_min_size": 0.05, "jacobian": 0.7,
                             "collapse": 0.2, "holnum": 13}}
    with patch("screwmesh.executor.subprocess.Popen", side_effect=spawn), \
         patch("screwmesh.executor.process_identity", return_value="identity"), \
         patch("screwmesh.executor.recover_native"):
        result = Executor(config, tmp_path / "job").execute("structure_tet", source, values, tmp_path / "job" / "mesh")
    meshopt = next(command for command in commands if "-auto" in command and "meshopt" in command[2].lower())
    assert meshopt[-3:] == ["0.2", "0.05", "-nographics"]
    assert "13" not in meshopt
    assert result["success"] and output.read_bytes() == b"optimized model"


def test_bundled_core_has_mesh_phases_but_no_gui():
    text = BUNDLED_CORE.read_text(encoding="utf-8")
    for name in ("extractBolts", "hexBolt", "GenScrewHex", "GenScrewAndHole"):
        assert f"proc ::Screwmesh::{name}" in text
    assert "tk_getSaveFile" not in text
    assert "proc CreateUserPanel" not in text
    assert "proc ::Screwmesh::ScrewMesh" not in text
    validation = (BUNDLED_CORE.parent / "validation.tcl").read_text(encoding="utf-8")
    assert "proc ::ScrewBridge::exportStructureTet" in validation
    assert "proc ::ScrewBridge::importStructureTet" in validation
    assert "proc ::ScrewBridge::validateStructureTet" in validation


def test_simlab_configuration_and_preflight(tmp_path, monkeypatch):
    config = tmp_path / "config.toml"
    launcher = tmp_path / "SimLab.exe"
    meshopt = tmp_path / "meshopt.py"
    clean = tmp_path / "clean.py"
    for path in (launcher, meshopt, clean):
        path.write_text("offline placeholder")
    config.write_text('[software]\nsimlab_path="SimLab.exe"\nmeshopt_script="meshopt.py"\ninpclean_script="clean.py"\n')
    loaded = Config.load(tmp_path)
    assert loaded.simlab_path == str(launcher)
    assert loaded.meshopt_script == str(meshopt)
    assert loaded.inpclean_script == str(clean)
    monkeypatch.setenv("SCREWMESH_MESHOPT_SCRIPT", str(tmp_path / "override.py"))
    assert Config.load(tmp_path).meshopt_script == str(tmp_path / "override.py")


def test_missing_simlab_configuration_is_rejected(tmp_path):
    with pytest.raises(ConfigurationError, match="structure_tet requires"):
        Config.load(tmp_path).simlab_preflight()


def test_missing_hypermesh_never_launches(tmp_path):
    with patch("screwmesh.executor.subprocess.Popen") as spawn:
        with pytest.raises(ConfigurationError):
            Config.load(tmp_path).preflight(str(tmp_path / "missing.exe"))
    spawn.assert_not_called()


def test_native_resource_copy_tampering_rejected(tmp_path):
    resources = tmp_path / "resources"
    resources.mkdir()
    (resources / "driver.tcl").write_text("tampered")
    with patch("screwmesh.executor.subprocess.Popen") as spawn:
        with pytest.raises(NativeError, match="assets"):
            Executor(Config.load(tmp_path), tmp_path).execute("inspect", tmp_path / "input.hm", {}, tmp_path / "inspect")
    spawn.assert_not_called()


def test_tcl_literal_cannot_execute_substitutions():
    tkinter = pytest.importorskip("tkinter")
    value = 'name; [error injected] $variable \\ 中文'
    assert tkinter.Tcl().eval("set value " + tcl_literal(value)) == value


def test_config_priority_and_relative_storage(tmp_path, monkeypatch):
    config = tmp_path / "config.toml"
    config.write_text('[software]\nhypermesh_path="configured.exe"\n[storage]\nruntime_directory="data"\n')
    monkeypatch.setenv("SCREWMESH_HYPERMESH_PATH", str(tmp_path / "environment.exe"))
    loaded = Config.load(tmp_path)
    assert loaded.hypermesh_path == str(tmp_path / "environment.exe")
    assert loaded.runtime_directory == str(tmp_path / "data")