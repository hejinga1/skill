"""In-memory transports only. No SSH/SCP/shell/Slurm executable is started."""
import base64
import hashlib
import json
import posixpath
import re
import shlex
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from hpcbridge.api import API
from hpcbridge import drafts, policy
from hpcbridge.config import Context
from test_kernel_slurm import Remote, result


class Transport:
    def __init__(self, backend, profile):
        self.backend, self.profile, self.host = backend, profile, profile.ssh_alias
    def binding(self):
        return self.backend.binding
    def close(self):
        pass
    def run(self, command, timeout=120):
        self.backend.commands.append(command)
        if command.startswith("python3 -c "):
            words = shlex.split(command)
            assert "st_uid" in words[2] and "is_symlink" in words[2]
            content = self.backend.artifacts.get((words[3], words[4]))
            if content is None:
                return result(returncode=1)
            if words[6] == "metadata":
                return result(json.dumps({"sha256": hashlib.sha256(content).hexdigest(), "size_bytes": len(content)}))
            return result(json.dumps({"text": content.decode(), "bounded_bytes": 512000}))
        if command == "whoami":
            return result(self.backend.user)
        if command.startswith("command -v"):
            if not self.backend.environment:
                return result(returncode=1)
            if ">/dev/null" in command:
                return result()
            name = shlex.split(command)[2]
            return result("/opt/bin/" + name + "\n")
        if command.startswith("module load"):
            return result(returncode=0 if self.backend.environment else 1)
        if command.startswith(("test -f ", "test -x ")):
            return result()
        if command.startswith("env -i "):
            return result("" if self.backend.batch_environment else "MISSING:abaqus\n")
        if command.startswith("squeue"):
            identifier = re.search(r"-j ([0-9]+)", command).group(1)
            remote = next((r for r in self.backend.remotes.values() if r.receipt and r.receipt.split(';')[0] == identifier), None)
            if not remote:
                return result()
            if remote.status in {"COMPLETED", "CANCELLED", "FAILED"}:
                return result()
            if "%r|%j" in command:
                return result(f"{identifier}|{self.backend.job_owner}|{remote.status}|None|job")
            return result(f"{identifier}|{self.backend.job_owner}|{remote.status}|00:01|None")
        if command.startswith("sacct"):
            identifier = re.search(r"-j ([0-9]+)", command).group(1)
            remote = next((r for r in self.backend.remotes.values() if r.receipt and r.receipt.split(';')[0] == identifier), None)
            if not remote:
                return result()
            return result(f"{identifier}|{self.backend.job_owner}|{remote.status}|00:01|0:0")
        if command.startswith("scontrol -o show job"):
            identifier = command.split()[-1]
            return result(f"JobId={identifier} UserId={self.backend.job_owner}(1000)")
        if command.startswith("scancel"):
            identifier = command.split()[-1]
            for remote in self.backend.remotes.values():
                if remote.receipt and remote.receipt.split(';')[0] == identifier:
                    remote.status = "CANCELLED"
            return result()
        if command.startswith("printf %s ") and " | base64 -d > " in command:
            encoded, destination = command[len("printf %s "):].split(" | base64 -d > ", 1)
            path = shlex.split(destination)[0]
            self.backend.for_path(path).write(self.host, path, base64.b64decode(encoded).decode(), timeout)
            return result()
        if command.startswith("if test -e"):
            path = shlex.split(command)[3]
            return self.backend.for_path(posixpath.dirname(path)).ssh(self.host, command, timeout)
        if command.startswith("sha256sum --"):
            return self.backend.for_path(shlex.split(command)[-1]).ssh(self.host, command, timeout)
        if command.startswith("test ! -L"):
            return self.backend.for_path(shlex.split(command.splitlines()[0])[3]).ssh(self.host, command, timeout)
        if "sbatch --parsable" in command:
            path = shlex.split(command.split(" && (", 1)[0])[1]
            remote = self.backend.for_path(path)
            remote.network_mode = self.backend.network_mode
            return remote.ssh(self.host, command, timeout)
        raise AssertionError("Unexpected offline command: " + command)
    def upload(self, local, remote, timeout=3600):
        return self.backend.for_path(remote).scp(local, self.host + ":" + remote, timeout)
    def download(self, remote, local, timeout=3600):
        directory, filename = remote.rsplit("/", 1)
        Path(local).write_bytes(self.backend.artifacts[(directory, filename)])
        return result()


class Backend:
    binding = "connection-v1"
    user = "alice"
    job_owner = "alice"
    environment = True
    batch_environment = True
    network_mode = None
    def __init__(self):
        self.remotes = {}
        self.commands = []
        self.artifacts = {}
    def for_path(self, path):
        root = path.split("/.hermes-stage-")[0]
        if root not in self.remotes:
            remote = Remote()
            remote.submit_output = str(100 + len(self.remotes))
            remote.status = "RUNNING"
            self.remotes[root] = remote
        return self.remotes[root]
    def factory(self, profile):
        return Transport(self, profile)
    @property
    def submissions(self):
        return sum(remote.submissions for remote in self.remotes.values())


@pytest.fixture
def service(tmp_path, monkeypatch):
    import subprocess
    def forbidden(*args, **kwargs):
        raise AssertionError("Tests cannot start real processes or network connections")
    monkeypatch.setattr(subprocess, "run", forbidden)
    workspace = tmp_path / "workspace"; workspace.mkdir()
    config = tmp_path / "config.toml"
    config.write_text(f'''portal_url = "https://portal.example"
[storage]
state_directory = "{(tmp_path / 'state').as_posix()}"
[profiles.default]
ssh_alias = "login0"
linux_user = "alice"
workspace_root = "{workspace.as_posix()}"
remote_workshop = "/work/jobs"
''')
    backend = Backend()
    api = API(config, transport_factory=backend.factory)
    return api, backend, workspace, config


def prepare(api, **kwargs):
    checked = api.call("hpc_check_environment", {"executables": ["/opt/bin/echo"]})
    assert checked["success"], checked
    preview = api.call("hpc_prepare_job", {
        "script_text": "#!/bin/bash\n/opt/bin/echo calculation\n",
        "executables": ["/opt/bin/echo"], **kwargs})
    assert preview["success"], preview
    return preview["data"]


def submit(api, preview):
    return api.call("hpc_submit_job", {"draft_id": preview["draft_id"], "confirmation_token": preview["confirmation_token"], "confirmed": True})


def test_environment_warns_when_command_is_missing_from_batch_path(service):
    api, backend, _, _ = service
    backend.batch_environment = False
    checked = api.call("hpc_check_environment", {"executables": ["/opt/bin/abaqus"]})
    assert checked["success"] and checked["data"]["batch_path_missing"]
    assert any("batch" in warning for warning in checked["warnings"])
    preview = api.call("hpc_prepare_job", {"script_text": "#!/bin/bash\n/opt/bin/abaqus job=test interactive\n",
                                          "executables": ["/opt/bin/abaqus"]})
    assert preview["success"]
    assert any("Batch PATH" in warning for warning in preview["warnings"])


def test_bare_executable_and_unreferenced_script_are_rejected(service):
    api, backend, _, _ = service
    bare = api.call("hpc_prepare_job", {"script_text": "#!/bin/bash\nabaqus job=test interactive\n",
                                        "executables": ["abaqus"]})
    assert bare["error"]["code"] == "NEEDS_ABSOLUTE_EXECUTABLE"
    assert bare["next_action"]["type"] == "resolve_absolute_executable"
    unreferenced = api.call("hpc_prepare_job", {"script_text": "#!/bin/bash\necho no solver\n",
                                                "executables": ["/opt/bin/solver"]})
    assert unreferenced["error"]["code"] == "SCRIPT_EXECUTABLE_MISMATCH"


def test_check_environment_resolves_bare_name_to_absolute(service):
    api, _, _, _ = service
    checked = api.call("hpc_check_environment", {"executables": ["abaqus"]})
    assert checked["success"]
    assert checked["data"]["resolved_paths"] == {"abaqus": "/opt/bin/abaqus"}
    assert "/opt/bin/abaqus" in checked["data"]["executables"]
    assert "python3" in checked["data"]["requested"]


def test_managed_path_is_injected_after_sbatch_directives(service):
    api, _, _, _ = service
    preview = api.call("hpc_prepare_job", {
        "script_text": "#!/bin/bash\n#SBATCH --partition=comp\n#SBATCH --ntasks=1\nexec /opt/bin/echo run\n",
        "executables": ["/opt/bin/echo"]})
    assert preview["success"], preview
    script = preview["data"]["cases"][0]["script_text"]
    lines = script.splitlines()
    assert lines[0] == "#!/bin/bash" and lines[1].startswith("#SBATCH") and lines[2].startswith("#SBATCH")
    assert lines[3] == "# HPCBridge managed PATH (verified absolute executables)"
    assert lines[4] == 'export PATH=/opt/bin:"$PATH"'
    assert lines[5] == "exec /opt/bin/echo run"


def test_redaction_keeps_account_in_paths_but_redacts_free_text():
    profile = SimpleNamespace(linux_user="alice", ssh_alias="alice@host")
    value = {"resolved_paths": ["/home/alice/bin/x"], "script_text": "/home/alice/bin/x", "free": "/home/alice"}
    redacted = policy.redact(value, profile)
    assert redacted["resolved_paths"] == ["/home/alice/bin/x"]
    assert redacted["script_text"] == "/home/alice/bin/x"
    assert redacted["free"] == "/home/[account]"


def test_missing_identity_is_registration_reminder_without_state(tmp_path):
    api = API(tmp_path / "missing.toml")
    assert api.call("hpc_runtime_info")["status"] == "needs_registration"
    refused = api.call("hpc_upload_file", {"local_path": "any.file"})
    assert refused["next_action"]["type"] == "configure_identity"


def test_confirmation_and_token_required(service):
    api, backend, _, _ = service
    preview = prepare(api)
    refused = api.call("hpc_submit_job", {"draft_id": preview["draft_id"], "confirmation_token": preview["confirmation_token"]})
    assert refused["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert backend.submissions == 0
    accepted = submit(api, preview)
    assert accepted["status"] == "submitted" and backend.submissions == 1
    assert "alice" not in json.dumps(accepted)


def test_replay_dedupe_and_explicit_recalculation(service):
    api, backend, _, _ = service
    first = prepare(api)
    original = submit(api, first)
    assert submit(api, first)["data"]["submission_id"] == original["data"]["submission_id"]
    assert submit(api, prepare(api))["data"]["submission_id"] == original["data"]["submission_id"]
    new = submit(api, prepare(api, new_submission=True))
    assert new["data"]["submission_id"] != original["data"]["submission_id"]
    assert backend.submissions == 2


def test_lost_reply_recovers_receipt_without_originals_or_second_submit(service):
    api, backend, workspace, _ = service
    source = workspace / "input.bin"; source.write_bytes(b"calculation data")
    preview = prepare(api, input_files=[str(source)])
    backend.network_mode = "after_receipt"
    uncertain = submit(api, preview)
    assert uncertain["status"] == "unknown" and backend.submissions == 1
    source.unlink()
    recovered = api.call("hpc_resume_submission", {"submission_id": uncertain["data"]["submission_id"], "confirmed": True})
    assert recovered["status"] == "submitted" and backend.submissions == 1


def test_unknown_without_receipt_never_blindly_resubmits(service):
    api, backend, _, _ = service
    preview = prepare(api)
    backend.network_mode = "before_receipt"
    uncertain = submit(api, preview)
    resumed = api.call("hpc_resume_submission", {"submission_id": uncertain["data"]["submission_id"], "confirmed": True})
    assert resumed["status"] == "unknown" and backend.submissions == 1


def test_other_accounts_files_and_identity_arguments_are_rejected(service, tmp_path):
    api, backend, workspace, config = service
    outside = tmp_path / "foreign.inp"; outside.write_bytes(b"model")
    assert api.call("hpc_inspect_input", {"local_path": str(outside)})["error"]["code"] == "FORBIDDEN_FILE"
    key = workspace / "id_rsa"; key.write_bytes(b"not uploaded")
    assert api.call("hpc_upload_file", {"local_path": str(key)})["error"]["code"] == "SENSITIVE_FILE"
    assert api.call("hpc_prepare_job", {"linux_user": "bob"})["error"]["code"] == "INVALID_ARGUMENTS"
    foreign = API(config, context=Context("another-principal"), transport_factory=backend.factory)
    assert foreign.call("hpc_prepare_job")["error"]["code"] == "FORBIDDEN"


def test_job_query_checks_owner(service):
    api, backend, _, _ = service
    accepted = submit(api, prepare(api))
    identifier = accepted["data"]["jobs"][0]["job_id"]
    backend.job_owner = "bob"
    assert api.call("hpc_job_status", {"job_id": identifier})["error"]["code"] == "FORBIDDEN"


def test_connection_change_after_preflight_does_not_submit(service):
    api, backend, _, _ = service
    preview = prepare(api)
    backend.binding = "connection-v2"
    assert submit(api, preview)["error"]["code"] == "CONFIGURATION_CHANGED"
    assert backend.submissions == 0


def test_cancel_requires_preflight_token_and_human_confirmation(service):
    api, backend, _, _ = service
    submitted = submit(api, prepare(api))
    job_id = submitted["data"]["jobs"][0]["job_id"]
    preflight = api.call("hpc_control_job", {"job_id": job_id, "action": "cancel", "confirmed": False})
    assert preflight["success"] and preflight["data"]["requires_confirmation"], preflight
    token = preflight["data"]["confirmation_token"]
    assert token
    refused = api.call("hpc_control_job", {"job_id": job_id, "action": "cancel", "confirmed": True})
    assert refused["error"]["code"] == "CONFIRMATION_REQUIRED"
    accepted = api.call("hpc_control_job", {"job_id": job_id, "action": "cancel", "confirmed": True,
                                              "confirmation_token": token})
    assert accepted["success"] and accepted["data"]["state_after"] == "CANCELLED"
    replay = api.call("hpc_control_job", {"job_id": job_id, "action": "cancel", "confirmed": True,
                                           "confirmation_token": token})
    assert replay["error"]["code"] == "CONFIRMATION_REQUIRED"


def test_prepare_keeps_only_frozen_snapshot(service):
    api, _, _, _ = service
    preview = prepare(api)
    draft = api.config.state / "drafts" / preview["draft_id"]
    assert not list(draft.glob("job_*/packet"))
    assert list(draft.glob("job_*/snapshot"))


def test_cleanup_removes_expired_unsubmitted_draft(service):
    api, _, _, _ = service
    preview = prepare(api)
    draft = api.config.state / "drafts" / preview["draft_id"]
    metadata_path = draft / "draft.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["created_at"] = time.time() - 7200
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    stats = drafts.cleanup(api.config, api.context, older_than_seconds=3600)
    assert stats["expired_drafts_removed"] == 1
    assert not draft.exists()


def test_cleanup_removes_accepted_snapshot_but_preserves_result(service):
    api, _, _, _ = service
    preview = prepare(api)
    submitted = submit(api, preview)
    draft = api.config.state / "drafts" / preview["draft_id"]
    stats = drafts.cleanup(api.config, api.context)
    assert stats["submitted_snapshots_removed"] == 1
    assert (draft / "draft.json").is_file()
    assert not list(draft.glob("job_*"))
    result = api.call("hpc_submission_result", {"submission_id": submitted["data"]["submission_id"]})
    assert result["success"] and result["data"]["jobs"][0]["job_id"]
