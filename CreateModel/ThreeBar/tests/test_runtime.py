"""Tests of isolated native command boundaries; no HyperMesh required."""
from pathlib import Path
import pytest

from threebar.runtime import NativeRunner, RuntimeError3Bar, ensure_runtime


def test_preflight_reports_missing_template_without_native_execution(tmp_path):
    bundle = tmp_path / "scripts"
    bundle.mkdir()
    cfg = {"hmbatch_path": str(tmp_path / "hmbatch.exe"), "simlab_path": str(tmp_path / "simlab.bat"),
           "template_path": str(tmp_path / "missing.tpl"), "scripts_dir": str(bundle)}
    with pytest.raises(RuntimeError3Bar, match="template"):
        ensure_runtime(cfg)
    assert not list(bundle.iterdir())


def test_inspect_rejects_legacy_batch_when_local_template_not_set(tmp_path):
    cfg = {"hmbatch_path": str(tmp_path / "missing.exe"), "template_path": str(tmp_path / "missing.tpl")}
    runner = NativeRunner(cfg)
    with pytest.raises(RuntimeError3Bar, match="hmbatch"):
        runner("inspect", {"hm_path": str(tmp_path / "source.hm")})


def test_runner_does_not_accept_unknown_action(tmp_path):
    runner = NativeRunner({})
    with pytest.raises(RuntimeError3Bar, match="action"):
        runner("arbitrary_shell", {"cmd": "danger"})


def test_runtime_does_not_require_simlab_for_rod_only_workflow(tmp_path):
    hmbatch = tmp_path / "hmbatch.exe"
    hmbatch.write_bytes(b"demo")
    template = tmp_path / "abaqus.tpl"
    template.write_bytes(b"demo")
    cfg = {"hmbatch_path": str(hmbatch), "template_path": str(template),
           "diagnostics_dir": str(tmp_path / "diagnostics")}
    runtime = ensure_runtime(cfg)
    assert runtime["hmbatch_path"] == str(hmbatch)
    assert "simlab_path" not in runtime
