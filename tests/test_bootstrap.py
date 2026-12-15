"""Offline tests for selective CAEToolkit Agent bootstrap."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "bootstrap.py"
SPEC = importlib.util.spec_from_file_location("cae_bootstrap", SCRIPT)
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


def test_skill_project_map_covers_all_builtin_skills():
    mapping = bootstrap.build_skill_map(ROOT)
    assert mapping == {
        "cae-orchestrator": None,
        "geom-clean": "geom-clean",
        "glassmesh": "glassmesh",
        "hpcbridge": "hpcbridge",
        "hypermesh-expert": "hypermesh-expert",
        "stiffness-post": "stiffness-post",
        "tet-mesh-opt": "tet-mesh-opt",
        "threebar": "threebar-assistant",
    }


def test_select_skills_single_multi_and_full():
    assert bootstrap.select_skills(ROOT, ["geom-clean"], None) == ["geom-clean"]
    assert bootstrap.select_skills(ROOT, ["geom-clean", "threebar"], None) == ["geom-clean", "threebar"]
    assert bootstrap.select_skills(ROOT, None, "hpc") == ["hpcbridge"]
    full = bootstrap.select_skills(ROOT, None, "full")
    assert "hpcbridge" in full and "geom-clean" in full and "threebar" in full
    assert "cae-orchestrator" in full


def test_unknown_skill_is_rejected():
    with pytest.raises(RuntimeError, match="Unknown Skill"):
        bootstrap.select_skills(ROOT, ["does-not-exist"], None)


def test_build_selected_skill_targets_only_one_directory(tmp_path, monkeypatch):
    calls = []
    output = tmp_path / "out" / "geom-clean-0.1.0.zip"
    output.parent.mkdir(parents=True)
    output.write_bytes(b"zip")

    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(stdout=str(output), stderr="", returncode=0)

    monkeypatch.setattr(bootstrap, "run", fake_run)
    result = bootstrap.build_selected_skill(ROOT, tmp_path / "python.exe", "geom-clean", output.parent)
    assert result == output
    assert len(calls) == 1
    assert "geom-clean" in calls[0][-1]
    assert "threebar" not in calls[0][-1]


def test_write_mcp_config_adds_hpc_env_only_for_hpc(tmp_path):
    plain = tmp_path / "plain.json"
    bootstrap.write_mcp_config(tmp_path / "python.exe", plain)
    assert json.loads(plain.read_text(encoding="utf-8"))["mcpServers"]["cae-toolkit"]["env"] == {}
    hpc = tmp_path / "hpc.json"
    bootstrap.write_mcp_config(tmp_path / "python.exe", hpc, tmp_path / "hpcbridge.toml")
    assert json.loads(hpc.read_text(encoding="utf-8"))["mcpServers"]["cae-toolkit"]["env"]["HPCBRIDGE_CONFIG"] == str(tmp_path / "hpcbridge.toml")


def test_register_teamx_binds_only_selected_skills(tmp_path, monkeypatch):
    calls = []
    imports = {"geom-clean": {"skill": {"id": "skill-geom"}},
               "threebar": {"skill": {"id": "skill-threebar"}}}

    def fake_json(multica, arguments):
        calls.append(arguments)
        if arguments[:2] == ["skill", "import"]:
            return imports[Path(arguments[arguments.index("--file") + 1]).name.split("-0.")[0]]
        if arguments[:3] == ["workspace", "mcp", "list"]:
            return [{"id": "mcp-1", "name": "cae-toolkit"}]
        raise AssertionError(arguments)

    monkeypatch.setattr(bootstrap, "multica_json", fake_json)
    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(bootstrap, "run", fake_run)
    mcp = tmp_path / "mcp.json"
    mcp.write_text(json.dumps({"mcpServers": {"cae-toolkit": {"command": "python"}}}), encoding="utf-8")
    zips = {"geom-clean": tmp_path / "geom-clean-0.1.0.zip", "threebar": tmp_path / "threebar-0.1.0.zip"}
    result = bootstrap.register_teamx("multica", "agent-1", zips, mcp, tmp_path)
    assert result["skill_ids"] == {"geom-clean": "skill-geom", "threebar": "skill-threebar"}
    bind = next(call for call in calls if call[1:4] == ["agent", "skills", "add"])
    assert bind[bind.index("--skill-ids") + 1] == "skill-geom,skill-threebar"
    assert not any("hpcbridge" in " ".join(call) for call in calls)


def test_verify_ignores_unselected_unavailable_projects(tmp_path, monkeypatch):
    payload = json.dumps({"projects": [
        {"id": "geom-clean", "available": True},
        {"id": "hpcbridge", "available": False},
    ]})
    monkeypatch.setattr(bootstrap, "run", lambda *args, **kwargs: SimpleNamespace(returncode=2, stdout=payload, stderr=""))
    projects = {"geom-clean": {"id": "geom-clean", "package": "geom-clean", "cli": "geom-clean"}}
    registry = {"geom-clean": {"package": "geom-clean", "command": "geom-clean"}}
    result = bootstrap.verify(tmp_path / "python.exe", ["geom-clean"], projects, registry)
    assert result["projects"]["geom-clean"]["available"] is True
