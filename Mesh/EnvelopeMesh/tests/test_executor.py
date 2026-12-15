from unittest.mock import patch

import pytest

from envelopemesh.config import Config, ConfigurationError
from envelopemesh.executor import BUNDLED_CORE, Executor, NativeError
from envelopemesh.util import tcl_literal


def test_bundled_core_has_mesh_phases_but_no_gui():
    text = BUNDLED_CORE.read_text(encoding="utf-8")
    for name in ("CalcMeshSizes", "MakeBlockMesh", "GenCompEnvelopeHex"):
        assert f"proc ::Envelope::{name}" in text
    assert "tk_getSaveFile" not in text
    assert "proc CreateUserPanel" not in text


def test_missing_hypermesh_never_launches(tmp_path):
    with patch("envelopemesh.executor.subprocess.Popen") as spawn:
        with pytest.raises(ConfigurationError):
            Config.load(tmp_path).preflight(str(tmp_path / "missing.exe"))
    spawn.assert_not_called()


def test_native_resource_copy_tampering_rejected(tmp_path):
    resources = tmp_path / "resources"
    resources.mkdir()
    (resources / "driver.tcl").write_text("tampered")
    with patch("envelopemesh.executor.subprocess.Popen") as spawn:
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
    monkeypatch.setenv("ENVELOPEMESH_HYPERMESH_PATH", str(tmp_path / "environment.exe"))
    loaded = Config.load(tmp_path)
    assert loaded.hypermesh_path == str(tmp_path / "environment.exe")
    assert loaded.runtime_directory == str(tmp_path / "data")