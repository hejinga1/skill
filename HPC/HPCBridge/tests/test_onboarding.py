"""Guided onboarding is tested with in-memory transports; no SSH/SCP is started."""
from types import SimpleNamespace

import pytest

from hpcbridge import onboarding
from hpcbridge.api import API
from hpcbridge.config import Context, normalize_path


def result(stdout="", returncode=0, stderr=""):
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


class Transport:
    def __init__(self, profile):
        self.profile = profile
        self.host = profile.ssh_alias
        self.commands = []

    def binding(self):
        return "onboarding-connection-v1"

    def close(self):
        pass

    def identity_files(self):
        return [{"path": r"C:\Users\alice\.ssh\id_ed25519", "exists": True}]

    def run(self, command, timeout=120):
        self.commands.append(command)
        if command == "whoami":
            return result("alice\n")
        if command == 'printf %s "$HOME"':
            return result("/home/alice")
        if command.startswith("command -v sbatch"):
            return result("ok\n")
        if command.startswith("p="):
            return result("absent\n")
        if command.startswith("sinfo --version"):
            return result("slurm 23.02.7\n")
        if command.startswith("sinfo -h"):
            return result("debug*|up|1:00:00|2\ncompute|up|2:00:00|16\n")
        if command.startswith("bash -lc"):
            return result("gcc/12.2\npython/3.11.6\n")
        if command.startswith("env -i "):
            return result("ok\n")
        if command.startswith("command -v "):
            return result("ok\n")
        raise AssertionError("Unexpected offline onboarding command: " + command)


def make_api(tmp_path, *, factory=None):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    config = tmp_path / "config.toml"
    config.write_text(f'[storage]\nstate_directory = "{(tmp_path / "state").as_posix()}"\n', encoding="utf-8")
    return API(config, transport_factory=factory or (lambda profile: Transport(profile))), workspace, config


def configure(api, workspace, **extra):
    return api.call("hpc_configure_profile", {"login_host": "hpc.example.edu.cn", "account": "alice",
                                              "workspace_root": str(workspace), **extra})


def test_status_needs_only_address_and_account(tmp_path):
    api, _, _ = make_api(tmp_path)
    status = api.call("hpc_onboarding_status")
    assert status["success"] and status["operation"] == "hpc_onboarding_status"
    assert status["status"] == "needs_registration"
    fields = [value["name"] for value in status["next_action"]["fields"]]
    assert fields == ["login_host", "account", "workspace_root"]
    assert "password" in status["next_action"]["secret_policy"]


def test_configure_then_verify_without_touching_secrets(tmp_path):
    api, workspace, _ = make_api(tmp_path)
    configured = configure(api, workspace)
    assert configured["success"] and configured["status"] == "configured"
    assert configured["data"]["stored_by"] == "local-database"

    status = api.call("hpc_onboarding_status")
    assert status["status"] == "configured"

    verified = api.call("hpc_verify_connection")
    assert verified["success"] and verified["status"] == "verified"
    assert verified["data"]["checks"]["identity"]["account"] == "alice"
    assert verified["data"]["checks"]["remote_workshop"]["status"] == "absent"
    credentials = verified["data"]["checks"]["credentials"]
    assert credentials["identity_files"][0]["path"] == r"C:\Users\alice\.ssh\id_ed25519"
    assert credentials["existing"] == [r"C:\Users\alice\.ssh\id_ed25519"]
    assert verified["data"]["workspace"]["local_posix"].endswith("/workspace")

    ready = api.call("hpc_onboarding_status")
    assert ready["status"] == "verified"
    assert ready["data"]["profiles"][0]["ready"] is True
    assert ready["next_action"]["type"] == "prepare_job"


def test_escaped_windows_paths_are_repaired_and_echoed_absolutely(tmp_path):
    text, repaired = normalize_path("D:\test\test_HPCbridge")
    assert text == r"D:\test\test_HPCbridge" and repaired is True
    assert normalize_path('"D:/test/test_HPCbridge"') == ("D:/test/test_HPCbridge", False)

    target = tmp_path / "test" / "test_HPCbridge"
    target.mkdir(parents=True)
    mangled = str(tmp_path) + "\t" + "est" + "\t" + "est_HPCbridge"
    assert "\t" in mangled
    api, _, _ = make_api(tmp_path)
    configured = api.call("hpc_configure_profile", {"login_host": "hpc.example.edu.cn", "account": "alice",
                                                    "workspace_root": mangled})
    assert configured["success"], configured
    assert configured["data"]["workspace"] == str(target.resolve())
    assert configured["data"]["workspace_posix"] == target.resolve().as_posix()
    assert configured["warnings"]


def test_login_address_is_not_an_ssh_alias(tmp_path):
    api, workspace, config = make_api(tmp_path)
    assert configure(api, workspace, port=2222)["success"]
    profile = api.config.profile("default", api.context)
    assert profile.ssh_alias == "alice@hpc.example.edu.cn"
    assert profile.login_host == "hpc.example.edu.cn" and profile.port == 2222


def test_discovery_is_best_effort_and_empty_is_allowed(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    (ssh_dir / "config").write_text("Host cluster\n  HostName hpc.example.edu.cn\n", encoding="utf-8")
    monkeypatch.setattr(onboarding, "_ssh_g", lambda alias: {"alias": alias, "resolved": True,
        "host": "hpc.example.edu.cn", "account": "alice", "port": 22})
    api, workspace, _ = make_api(tmp_path)
    local = api.call("hpc_discover_environment")
    assert local["success"] and local["status"] == "partial"
    assert local["data"]["discovery"]["ssh_aliases"][0]["alias"] == "cluster"

    assert configure(api, workspace)["success"]
    remote = api.call("hpc_discover_environment", {"executables": ["solver"]})
    assert remote["success"] and remote["status"] == "discovered"
    discovery = remote["data"]["discovery"]
    assert discovery["partitions"][0]["partition"] == "debug"
    assert "gcc/12.2" in discovery["modules"]
    assert discovery["executables"][0]["available"] is True


def test_empty_discovery_does_not_fail_onboarding(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(onboarding, "_ssh_g", lambda alias: {"alias": alias, "resolved": False})
    api, _, _ = make_api(tmp_path)
    local = api.call("hpc_discover_environment")
    assert local["success"] and local["data"]["discovery"]["available"] is False
    assert local["data"]["discovery"]["reason"]


def test_secrets_and_shell_values_are_rejected(tmp_path):
    api, workspace, _ = make_api(tmp_path)
    assert api.call("hpc_configure_profile", {"account": "alice", "workspace_root": str(workspace),
        "login_host": "-----BEGIN OPENSSH PRIVATE KEY-----"})["error"]["code"] == "SENSITIVE_CONTENT"
    assert api.call("hpc_configure_profile", {"account": "alice", "workspace_root": str(workspace),
        "password": "hunter2", "login_host": "hpc.example.edu.cn"})["error"]["code"] == "INVALID_ARGUMENTS"
    assert api.call("hpc_configure_profile", {"account": "alice", "workspace_root": str(workspace),
        "login_host": "hpc.example; rm -rf /"})["error"]["code"] == "INVALID_CONFIGURATION"


def test_state_directory_env_override_for_read_only_home(tmp_path, monkeypatch):
    state = tmp_path / "custom-state"
    monkeypatch.setenv("HPCBRIDGE_STATE", str(state))
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")
    api = API(config)
    assert api.config.state == state.resolve()


def test_shared_mode_requires_host_adapters(tmp_path):
    api, workspace, _ = make_api(tmp_path)
    api.config.mode = "shared"
    api.context = Context("principal-1", "session-1", "trusted-channel")
    refused = configure(api, workspace)
    assert refused["error"]["code"] == "IDENTITY_PROVIDER_REQUIRED"
    api.config.mode = "shared"
    api.context = Context.local()
    status = api.call("hpc_onboarding_status")
    assert status["status"] == "identity_provider_required"
