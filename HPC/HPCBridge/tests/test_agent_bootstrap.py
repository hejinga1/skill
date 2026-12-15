"""Offline tests for the HPC-only Agent bootstrap."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "agent_bootstrap_hpc.py"
SPEC = importlib.util.spec_from_file_location("agent_bootstrap_hpc", SCRIPT)
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


def test_locate_repo_requires_toolkit_and_hpcbridge(tmp_path):
    (tmp_path / "CAEToolkit").mkdir()
    (tmp_path / "CAEToolkit" / "pyproject.toml").write_text("", encoding="utf-8")
    with pytest.raises(RuntimeError, match="HPCBridge"):
        bootstrap.locate_repo(str(tmp_path), None, None, tmp_path / "work")
    (tmp_path / "HPC" / "HPCBridge").mkdir(parents=True)
    (tmp_path / "HPC" / "HPCBridge" / "pyproject.toml").write_text("", encoding="utf-8")
    assert bootstrap.locate_repo(str(tmp_path), None, None, tmp_path / "work") == tmp_path.resolve()


def test_render_hpc_config_uses_install_root_and_preserves_existing(tmp_path):
    repo = tmp_path / "repo"
    template = repo / "HPC" / "HPCBridge" / "deploy" / "ehpc" / "hpcbridge.toml.example"
    template.parent.mkdir(parents=True)
    template.write_text('[storage]\nstate_directory = "D:\\old\\state"\n', encoding="utf-8")
    install = tmp_path / "install"
    config = install / "config" / "hpcbridge.toml"
    bootstrap.render_hpc_config(repo, install, config)
    text = config.read_text(encoding="utf-8")
    assert (install / "state" / "hpcbridge").as_posix() in text
    config.write_text("keep-me", encoding="utf-8")
    bootstrap.render_hpc_config(repo, install, config)
    assert config.read_text(encoding="utf-8") == "keep-me"


def test_write_mcp_config_injects_hpcbridge_config(tmp_path):
    config = tmp_path / "mcp.json"
    bootstrap.write_mcp_config(tmp_path / "python.exe", tmp_path / "hpcbridge.toml", config)
    data = json.loads(config.read_text(encoding="utf-8"))
    server = data["mcpServers"]["cae-toolkit"]
    assert server["env"]["HPCBRIDGE_CONFIG"] == str(tmp_path / "hpcbridge.toml")
    assert server["args"] == ["-m", "cae_toolkit.mcp_server"]


def test_resolve_agent_id_prefers_explicit_then_unique_name(monkeypatch):
    monkeypatch.delenv("MULTICA_AGENT_ID", raising=False)
    monkeypatch.delenv("TEAMX_AGENT_ID", raising=False)
    monkeypatch.delenv("CAE_AGENT_ID", raising=False)
    assert bootstrap.resolve_agent_id("multica", "agent-1", None) == "agent-1"
    monkeypatch.setattr(bootstrap, "multica_json", lambda *args: [
        {"id": "a", "name": "HPC", "archived_at": None},
        {"id": "b", "name": "Other", "archived_at": None},
    ])
    assert bootstrap.resolve_agent_id("multica", None, "HPC") == "a"


def test_register_teamx_only_imports_hpcbridge_and_binds_cae_mcp(tmp_path, monkeypatch):
    calls = []
    imported = {"skill": {"id": "skill-1"}}

    def fake_json(multica, arguments):
        calls.append(arguments)
        if arguments[:2] == ["skill", "import"]:
            return imported
        if arguments[:3] == ["workspace", "mcp", "list"]:
            return [{"id": "server-1", "name": "cae-toolkit"}]
        if arguments[:3] == ["workspace", "mcp", "add"]:
            return {"id": "server-1"}
        raise AssertionError(arguments)

    monkeypatch.setattr(bootstrap, "multica_json", fake_json)
    monkeypatch.setattr(bootstrap, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""))
    skill = tmp_path / "hpcbridge.zip"
    mcp = tmp_path / "mcp.json"
    mcp.write_text(json.dumps({"mcpServers": {"cae-toolkit": {"command": "python"}}}), encoding="utf-8")
    result = bootstrap.register_teamx("multica", "agent-1", skill, mcp, tmp_path)
    assert result == {"skill_id": "skill-1", "mcp_server_id": "server-1", "agent_id": "agent-1",
                      "removed_legacy_skill": None, "removed_legacy_mcp": None}
    assert any(call[:2] == ["skill", "import"] for call in calls)
    assert not any("geom-clean" in " ".join(call) for call in calls)


def test_verify_accepts_unavailable_other_projects(tmp_path, monkeypatch):
    capabilities = json.dumps({"projects": [
        {"id": "hpcbridge", "available": True},
        {"id": "geom-clean", "available": False},
    ]})
    runtime = json.dumps({"status": "needs_registration"})
    responses = [SimpleNamespace(returncode=2, stdout=capabilities, stderr=""),
                 SimpleNamespace(returncode=0, stdout=runtime, stderr="")]
    monkeypatch.setattr(bootstrap, "run", lambda *args, **kwargs: responses.pop(0))
    result = bootstrap.verify(tmp_path / "python.exe", tmp_path / "hpcbridge.toml")
    assert result["hpcbridge_available"] is True
