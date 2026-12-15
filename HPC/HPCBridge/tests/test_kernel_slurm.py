"""Offline Slurm plan/submission tests; every remote API is replaced by a fake.

These tests never start SSH, SCP, a shell, sbatch, or a real cluster operation.
The fake stores uploaded bytes and models receipts/markers, including response
loss. Command assertions review the critical flock/publication/receipt ordering.
"""
from __future__ import annotations

import copy
import hashlib
import json
import posixpath
import re
import shlex
from pathlib import Path
from types import SimpleNamespace

import pytest

from hpcbridge.kernel import executor, slurm


def result(stdout="", returncode=0, stderr=""):
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Remote:
    """In-memory protocol model, NOT a shell or a local sbatch emulator."""

    def __init__(self):
        self.commands = []
        self.writes = []
        self.uploads = []
        self.bytes = {}
        self.directories = {"/", "/work", "/work/jobs", "/home/alice"}
        self.created_directories = set()
        self.symlinks = set()
        self.published = []
        self.environment = {
            "SBATCH_CHDIR": "/unapproved", "SBATCH_OUTPUT": "/unapproved/out",
            "SBATCH_ERROR": "/unapproved/err", "SBATCH_ARRAY_INX": "1-2",
            "SBATCH_CLUSTERS": "other", "SBATCH_PARTITION": "wrong",
            "SBATCH_EXPORT": "NONE", "SBATCH_ARBITRARY_FUTURE_OPTION": "$(bad)",
            "KEEP_ME": "literal",
        }
        self.expected_prefix = executor.clean_sbatch_prefix()
        self.effective_environment = None
        self.receipt = None
        self.marker = False
        self.race_receipt = None
        self.submit_output = "123;current_cluster"
        self.submissions = 0
        self.write_error = False
        self.upload_error = False
        self.sha_error = False
        self.sha_mismatch = False
        self.mkdir_error = False
        self.submit_error = False
        self.network_mode = None
        self.after_upload = None
        self.before_lock = None
        self.home_error = False
        self.probe_error = False

    def probe(self):
        if self.probe_error:
            raise OSError("offline receipt network failure")
        if self.receipt is not None:
            matched = re.fullmatch(r"([0-9]+)(?:;[^\s]+)?\n?", self.receipt)
            if matched and any(c != "0" for c in matched.group(1)):
                return result(self.receipt)
            return result(returncode=44, stderr="提交回执损坏，未覆盖远端输入")
        if self.marker:
            return result(returncode=42, stderr="提交结果待确认，无有效回执，未覆盖远端输入")
        return result()

    def mkdir(self, path):
        assert path.startswith("/")
        path = posixpath.normpath(path)
        self.created_directories.add(path)
        while path not in self.directories:
            self.directories.add(path)
            path = posixpath.dirname(path)

    def directory_effects(self, command, packet=None):
        """Interpret ONLY our transport's mkdir/test/publication protocol lines."""
        for line in command.splitlines():
            words = shlex.split(line.strip())
            if not words:
                continue
            absolute = lambda value: posixpath.normpath(value if value.startswith("/") else posixpath.join(packet, value))
            if words[:3] == ["test", "!", "-L"]:
                if absolute(words[3]) in self.symlinks:
                    return result(returncode=46, stderr="远端目录不能是 symlink")
            elif words[:2] == ["test", "-d"]:
                if absolute(words[2]) not in self.directories:
                    return result(returncode=46, stderr="SBATCH chdir/日志父目录不存在，未创建外部目录")
            elif words[:3] == ["mkdir", "-p", "--"]:
                if self.mkdir_error:
                    return result(returncode=1, stderr="mkdir failed")
                for value in words[3:]:
                    if value == "||":
                        break
                    self.mkdir(absolute(value))
            elif words[:3] == ["mv", "-T", "--"] and "/.hermes-stage-" in words[3]:
                source, target = absolute(words[3]), absolute(words[4])
                assert source in self.bytes, "publication cannot invent unuploaded files"
                assert posixpath.dirname(target) in self.directories
                self.bytes[target] = self.bytes[source]
                self.published.append(target)
        return result()

    def require_script_directories(self, command, packet):
        """Independently check the script's effective chdir/output/error parents."""
        invocation = next(line for line in command.splitlines() if "sbatch --parsable" in line)
        script_argument = shlex.split(invocation.split(" -- ", 1)[1].split(" > ", 1)[0])[0]
        script_path = posixpath.normpath(posixpath.join(packet, script_argument))
        assert script_path in self.bytes
        options = {}
        for line in self.bytes[script_path].decode("utf-8").splitlines():
            line = line.lstrip()
            if not line or line.startswith("#"):
                if not re.match(r"^#SBATCH(?:\s|$)", line):
                    continue
            else:
                break
            words = shlex.split(line[len("#SBATCH"):], comments=True)
            index = 0
            while index < len(words):
                token = words[index]
                key, separator, value = token.partition("=")
                if key in {"--chdir", "--output", "--error", "--input"}:
                    if not separator:
                        index += 1
                        value = words[index]
                    options[key[2:]] = value
                elif token[:2] in {"-D", "-o", "-e", "-i"}:
                    value = token[2:]
                    if not value:
                        index += 1
                        value = words[index]
                    options[{"-D": "chdir", "-o": "output", "-e": "error", "-i": "input"}[token[:2]]] = value
                index += 1
        work = options.get("chdir", ".")
        work = posixpath.normpath(work if work.startswith("/") else posixpath.join(packet, work))
        assert work in self.directories, "job chdir must exist before sbatch"
        output = options.get("output", "slurm-%j.out")
        for filename in (output, options.get("error", output)):
            parent = posixpath.dirname(filename) or "."
            assert "%" not in parent, "unknown jobID directory cannot have been prepared"
            parent = posixpath.normpath(parent if parent.startswith("/") else posixpath.join(work, parent))
            assert parent in self.directories, "effective log parent must exist before sbatch"

    def ssh(self, host, command, timeout=120):
        self.commands.append(command)
        assert host == "login0"
        if command == 'printf %s "$HOME"':
            if self.home_error:
                return result(returncode=1, stderr="no home")
            return result("/home/alice")
        if command.startswith("if test -e"):
            return self.probe()
        if command.startswith("test ! -L") or command.startswith("mkdir -p --"):
            return self.directory_effects(command)
        if command.startswith("sha256sum --"):
            path = shlex.split(command)[-1]
            assert path in self.bytes, "cannot hash a file which was never uploaded"
            if self.sha_error:
                return result(returncode=1, stderr="sha256sum failed")
            checksum = "0" * 64 if self.sha_mismatch else digest(self.bytes[path])
            return result(f"{checksum}  {path}\n")
        if "sbatch --parsable" in command:
            assert command.startswith("cd ")
            assert "flock -n 9" in command
            packet = shlex.split(command.split(" && (", 1)[0])[1]
            if self.race_receipt is not None:
                self.receipt = self.race_receipt
            existing = self.probe()
            if existing.returncode or existing.stdout:
                return existing
            if self.before_lock:
                self.before_lock(self)
            # The lock's preflight runs before marker/publication. Never return
            # an ID merely because the transport string contains sbatch.
            validation = self.directory_effects("\n".join(
                line for line in command.splitlines() if line.strip().startswith("test -d ")), packet)
            if validation.returncode:
                return validation
            self.marker = True
            published = self.directory_effects("\n".join(
                line for line in command.splitlines()
                if line.strip().startswith(("test ! -L ", "mkdir -p -- ", "mv -T -- "))), packet)
            if published.returncode:
                return published
            self.require_script_directories(command, packet)
            assert self.expected_prefix.rstrip() + " sbatch" in command
            self.effective_environment = {key: value for key, value in self.environment.items() if not key.startswith("SBATCH_")}
            self.submissions += 1
            if self.network_mode == "before_receipt":
                raise OSError("SSH response lost before receipt")
            if self.submit_error:
                return result(returncode=1, stderr="sbatch denied")
            matched = re.fullmatch(r"([0-9]+)(?:;[^\s]+)?\n?", self.submit_output)
            if not matched or not any(c != "0" for c in matched.group(1)):
                return result(returncode=44, stderr="sbatch 未返回有效作业号")
            self.receipt = self.submit_output
            self.marker = False
            if self.network_mode == "after_receipt":
                raise OSError("SSH response lost after atomic receipt")
            return result(self.receipt)
        raise AssertionError(f"Unexpected remote command: {command}")

    def write(self, host, remote_path, content, timeout=60):
        assert host == "login0"
        assert posixpath.dirname(remote_path) in self.directories
        self.writes.append((remote_path, content, timeout))
        if self.write_error:
            raise executor.HpcExecutionError("script upload failed")
        self.bytes[remote_path] = content.encode("utf-8")

    def scp(self, local, remote, timeout=3600):
        assert remote.startswith("login0:/")
        assert posixpath.dirname(remote.split(":", 1)[1]) in self.directories
        self.uploads.append((Path(local), remote, timeout))
        if self.upload_error:
            return result(returncode=1, stderr="dependency upload failed")
        self.bytes[remote.split(":", 1)[1]] = Path(local).read_bytes()
        if self.after_upload:
            self.after_upload(Path(local))
        return result()


def mock_symlinks(monkeypatch, links):
    """Mock logical->entity links without creating platform symlinks."""
    mapping = {Path(logical).absolute(): Path(entity).absolute() for logical, entity in links.items()}
    original_resolve, original_read, original_link, original_open = Path.resolve, Path.read_bytes, Path.is_symlink, Path.open

    def mapped(path):
        logical = Path(path).absolute()
        for alias in sorted(mapping, key=lambda item: len(item.parts), reverse=True):
            try:
                relative = logical.relative_to(alias)
            except ValueError:
                continue
            return mapping[alias] / relative
        return logical

    def resolve(path, strict=False):
        return original_resolve(mapped(path), strict=strict)

    monkeypatch.setattr(Path, "resolve", resolve)
    monkeypatch.setattr(Path, "read_bytes", lambda path: original_read(mapped(path)))
    monkeypatch.setattr(Path, "open", lambda path, *a, **k: original_open(mapped(path), *a, **k))
    monkeypatch.setattr(Path, "is_symlink", lambda path: Path(path).absolute() in mapping or original_link(path))
    return mapping


@pytest.fixture(autouse=True)
def remote(monkeypatch):
    fake = Remote()

    def no_process(*args, **kwargs):
        raise AssertionError("offline tests must never execute a local process/SSH/SCP/sbatch")

    monkeypatch.setattr(executor.subprocess, "run", no_process)
    # Both adapter namespaces are fakes; narrower tests deliberately unpatch one.
    for module in (executor, slurm):
        monkeypatch.setattr(module, "run_ssh", fake.ssh)
        monkeypatch.setattr(module, "run_scp", fake.scp)
        monkeypatch.setattr(module, "write_remote_file", fake.write)
    monkeypatch.setattr(slurm.uuid, "uuid4", lambda: SimpleNamespace(hex="offline_stage"))
    return fake


@pytest.fixture
def cfg():
    return SimpleNamespace(timeout=lambda key, default: {"ssh": 17, "scp": 23}[key])


@pytest.fixture
def script(tmp_path):
    path = tmp_path / "run.sbatch"
    path.write_bytes(b"#!/bin/bash\n#SBATCH --ntasks=2\necho ordinary-job\n")
    return path


def submit(script, cfg, *, plan=None, callback=None, root="/work/jobs", name="ordinary",
           recover_only=False, io=None):
    return slurm.submit_script("login0", plan if plan is not None else slurm.prepare_script(script),
                               cfg, root, name, on_submitted=callback,
                               recover_only=recover_only, io=io)


@pytest.mark.parametrize("extension", [".sh", ".sbatch", ".custom", ""])
def test_prepare_single_script_without_implicit_inputs(tmp_path, extension):
    path = tmp_path / ("job" + extension)
    original = b"\xef\xbb\xbf#!/bin/bash\r\n#SBATCH --ntasks=3\r\necho ok\r"
    path.write_bytes(original)
    (tmp_path / "not-explicitly-selected.dat").write_bytes(b"do not upload me")
    plan = slurm.prepare_script(path)
    assert plan["script_path"] == str(path.resolve())
    assert plan["input_root"] == str(tmp_path.resolve())
    assert plan["script_relative"] == path.name
    assert plan["script_text"] == "#!/bin/bash\n#SBATCH --ntasks=3\necho ok\n"
    assert plan["script_sha256"] == digest(plan["script_text"].encode("utf-8"))
    assert plan["directives"] == ["#SBATCH --ntasks=3"]
    assert plan["files"] == []
    assert json.loads(json.dumps(plan)) == plan
    assert path.read_bytes() == original


def test_prepare_explicit_binary_dependency_tree(tmp_path):
    directory = tmp_path / "scripts"
    directory.mkdir()
    path = directory / "run.custom"
    path.write_bytes(b"#!/bin/sh\necho ok\n")
    dependency = tmp_path / "data" / "deep" / "model.any"
    dependency.parent.mkdir(parents=True)
    dependency.write_bytes(b"\x00\xff\r\n")
    plan = slurm.prepare_script(path, [dependency], tmp_path)
    assert plan["script_relative"] == "scripts/run.custom"
    assert plan["files"] == [{"local_path": str(dependency.absolute()),
                               "resolved_path": str(dependency.resolve()),
                               "relative_path": "data/deep/model.any",
                               "sha256": digest(b"\x00\xff\r\n"), "size_bytes": 4}]


@pytest.mark.parametrize("data", [b"", b"echo hi\n", b" #!/bin/sh\n", b"\n#!/bin/sh\n",
                                  b"#!/bin/sh\n\x00"])
def test_reject_bad_shebang_or_null(tmp_path, data):
    path = tmp_path / "job.sh"
    path.write_bytes(data)
    with pytest.raises(executor.HpcExecutionError, match="shebang"):
        slurm.prepare_script(path)


def test_reject_non_utf8_script(tmp_path):
    path = tmp_path / "job.sh"
    path.write_bytes(b"#!/bin/sh\n\xff\xfe")
    with pytest.raises(executor.HpcExecutionError, match="UTF-8"):
        slurm.prepare_script(path)


@pytest.mark.parametrize("directive", [
    "--array=1-3", "--array 1,2", "-a 1-3", "-a1-3", "-va1-3", "-Qa1-3",
    "--arr=1-3", "--exclusive -a1", "--reboot -a1", "--nice -a1",
    "--clusters=other", "--clusters other", "-M other", "-Mother", "-vMother",
    "--clust=other", "hetjob", "packjob", "--hetjob", "--packjob", "--wrap=echo hidden",
    "--nodes=1 --array=1", "-N1 -a2", "--output=result.out --clusters=other",
])
def test_reject_actual_unsupported_directives(script, directive):
    script.write_text(f"#!/bin/bash\n#SBATCH {directive}\necho ok\n", encoding="utf-8")
    with pytest.raises(executor.HpcExecutionError, match="array|clusters|hetjob|wrap"):
        slurm.prepare_script(script)


@pytest.mark.parametrize("directive", [
    "--ntasks=3 --partition=small --mem=1G", "--chdir='/scratch/one two'",
    "--output='logs/--array=1.out' --error=errors.txt", "-oa1.out", "-o -a1",
    "--output -a1", "--comment='--clusters other'", "-Ja-normal-job",
])
def test_accept_resources_paths_and_option_like_argument_data(script, directive):
    text = f"#!/bin/bash\n#SBATCH {directive}\necho ok\n"
    script.write_text(text, encoding="utf-8")
    plan = slurm.prepare_script(script)
    assert plan["script_text"] == text
    assert plan["directives"] == [f"#SBATCH {directive}"]


def test_header_only_directives_and_comment_mentions(script):
    text = "#!/bin/sh\n# --array=1-3 is just a comment\n\n#SBATCH --ntasks=1\necho hi\n#SBATCH --array=1-3\n"
    script.write_text(text, encoding="utf-8")
    assert slurm.prepare_script(script)["directives"] == ["#SBATCH --ntasks=1"]


def test_bad_directive_quoting(script):
    script.write_text("#!/bin/sh\n#SBATCH --output='unterminated\n", encoding="utf-8")
    with pytest.raises(executor.HpcExecutionError, match="引号"):
        slurm.prepare_script(script)


@pytest.mark.parametrize("which", ["script", "dependency"])
def test_root_containment(tmp_path, which):
    root = tmp_path / "root"
    root.mkdir()
    inside = root / "inside.sh"
    inside.write_text("#!/bin/sh\n", encoding="utf-8")
    outside = tmp_path / "outside.sh"
    outside.write_text("#!/bin/sh\n", encoding="utf-8")
    with pytest.raises(executor.HpcExecutionError, match="input_root"):
        slurm.prepare_script(outside if which == "script" else inside,
                             [outside] if which == "dependency" else [], root)


@pytest.mark.parametrize("kind", ["missing-script", "directory-script", "missing-input", "directory-input", "file-root"])
def test_only_existing_regular_files(script, tmp_path, kind):
    with pytest.raises(executor.HpcExecutionError, match="普通文件|input_root"):
        if kind == "missing-script":
            slurm.prepare_script(tmp_path / "missing.sh")
        elif kind == "directory-script":
            slurm.prepare_script(tmp_path)
        elif kind == "missing-input":
            slurm.prepare_script(script, [tmp_path / "missing.data"])
        elif kind == "directory-input":
            slurm.prepare_script(script, [tmp_path])
        else:
            slurm.prepare_script(script, input_root=script)


@pytest.mark.parametrize("self_dependency", [False, True])
def test_duplicate_dependency_and_script_dependency(script, tmp_path, self_dependency):
    dependency = tmp_path / "input.dat"
    dependency.write_bytes(b"data")
    with pytest.raises(executor.HpcExecutionError, match="重复"):
        slurm.prepare_script(script, [script] if self_dependency else [dependency, dependency])


@pytest.mark.parametrize("reserved", [".hermes-job-id", ".Hermes-submitting", ".hermes-private/data", "nested/.hermes-id"])
def test_reserved_target_components(script, tmp_path, reserved):
    dependency = tmp_path / reserved
    dependency.parent.mkdir(parents=True, exist_ok=True)
    dependency.write_bytes(b"reserved")
    with pytest.raises(executor.HpcExecutionError, match="保留"):
        slurm.prepare_script(script, [dependency])


def test_reserved_script_name(tmp_path):
    script = tmp_path / ".hermes-job-id"
    script.write_bytes(b"#!/bin/sh\n")
    with pytest.raises(executor.HpcExecutionError, match="保留"):
        slurm.prepare_script(script)


@pytest.mark.parametrize("component_collision", [False, True])
def test_casefold_target_conflicts(script, tmp_path, component_collision):
    one = tmp_path / ("Data/a.dat" if component_collision else "Data.dat")
    two = tmp_path / ("data/b.dat" if component_collision else "data.dat")
    one.parent.mkdir(parents=True, exist_ok=True)
    two.parent.mkdir(parents=True, exist_ok=True)
    one.write_bytes(b"one")
    two.write_bytes(b"two")
    if component_collision and one.parent.resolve() == two.parent.resolve():
        pytest.skip("resolved directory casing is identical on this filesystem")
    with pytest.raises(executor.HpcExecutionError, match="重复|大小写"):
        slurm.prepare_script(script, [one, two])


def test_resolved_symlink_must_stay_within_root(script, tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    path = root / "run.sh"
    path.write_bytes(b"#!/bin/sh\n")
    link = root / "outside-link"
    mock_symlinks(monkeypatch, {link: script})
    with pytest.raises(executor.HpcExecutionError, match="input_root"):
        slurm.prepare_script(path, [link])


def test_submit_single_script_preserves_user_directives(script, cfg, remote):
    text = "#!/bin/bash\n#SBATCH --chdir='/scratch/one two'\n#SBATCH --ntasks=3\n#SBATCH --output=logs/result.out\necho ok\n"
    script.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))
    remote.directories.update({"/scratch/one two", "/scratch/one two/logs"})
    ledger = []
    job = submit(script, cfg, callback=ledger.append, name="9; bad job")
    assert job == {"job_name": "J_9__bad_job", "job_id": "123", "remote_path": "/work/jobs/J_9__bad_job"}
    assert ledger == [job]
    assert remote.uploads == []
    assert remote.writes[0][1] == text
    assert remote.writes[0][2] == 17
    assert remote.submissions == 1
    command = remote.commands[-1]
    assert "--job-name='J_9__bad_job'" in command
    assert "-- './run.sbatch'" in command
    assert slurm.clean_sbatch_prefix().rstrip() + " sbatch --parsable" in command
    assert "env -u SBATCH_ARRAY_INX -u SBATCH_CLUSTERS" not in command
    assert remote.effective_environment == {"KEEP_ME": "literal"}
    assert not any(path.startswith("/scratch") for path in remote.created_directories)
    assert "--ignore-pbs" in command
    assert "--chdir" not in command
    assert "--ntasks" not in command
    assert "--output" not in command
    assert all("chmod" not in c for c in remote.commands)
    assert all("bash " not in c and "sh ./" not in c for c in remote.commands)


def test_dependency_tree_remote_quotes_and_normalization(tmp_path, cfg, remote):
    directory = tmp_path / "scripts with space"
    directory.mkdir()
    script = directory / "run's.job"
    original = b"\xef\xbb\xbf#!/bin/sh\r\necho ok\r"
    script.write_bytes(original)
    dep = tmp_path / "data's directory" / "deep" / "value's binary.dat"
    dep.parent.mkdir(parents=True)
    dep.write_bytes(b"\x00\xff\r\n")
    plan = slurm.prepare_script(script, [dep], tmp_path)
    job = submit(script, cfg, plan=plan, root="~/work's area")
    assert job["remote_path"] == "/home/alice/work's area/ordinary"
    assert remote.commands[0] == 'printf %s "$HOME"'
    stage = job["remote_path"] + "/.hermes-stage-offline_stage"
    assert remote.writes == [(stage + "/scripts with space/run's.job", "#!/bin/sh\necho ok\n", 17)]
    assert remote.uploads == [(dep.resolve(), "login0:" + stage + "/data's directory/deep/value's binary.dat", 23)]
    assert script.read_bytes() == original
    command = remote.commands[-1]
    assert f"cd {executor._quote(job['remote_path'])}" in command
    assert executor._quote("./scripts with space/run's.job") in command
    assert executor._quote("data's directory/deep") in command
    assert executor._quote(stage + "/data's directory/deep/value's binary.dat") in command
    hashes = [c for c in remote.commands if c.startswith("sha256sum --")]
    assert len(hashes) == 2
    assert hashes[0] == "sha256sum -- " + executor._quote(stage + "/scripts with space/run's.job")


@pytest.mark.parametrize("receipt", ["123", "123;current_cluster", "000123", "123\n"])
def test_existing_receipt_recovers_callback_without_upload(script, cfg, remote, receipt):
    remote.receipt = receipt
    remote.marker = True  # Receipt wins even if marker cleanup was interrupted.
    plan = slurm.prepare_script(script)
    script.unlink()  # Recovery does not depend on local files still existing.
    ledger = []
    job = submit(script, cfg, plan=plan, callback=ledger.append)
    assert job["job_id"] == receipt.strip().split(";", 1)[0].lstrip("0")
    assert ledger == [job]
    assert remote.writes == remote.uploads == []
    assert len(remote.commands) == 1
    assert remote.submissions == 0


@pytest.mark.parametrize("receipt", [None, "", "broken", "0", "000", "123;", "123;two clusters", "-1", "123\n456"])
def test_ambiguous_marker_or_corrupt_receipt_blocks_every_upload(script, cfg, remote, receipt):
    remote.marker = True
    remote.receipt = receipt
    with pytest.raises(executor.SubmissionUncertain, match="回执|待确认") as failed:
        submit(script, cfg)
    assert failed.value.submission_state == "unknown"
    assert remote.writes == remote.uploads == []
    assert remote.submissions == 0
    assert len(remote.commands) == 1
    assert "test -e" in remote.commands[0] and "test -L" in remote.commands[0]


def test_empty_receipt_without_marker_still_blocks(script, cfg, remote):
    remote.receipt = ""
    with pytest.raises(executor.HpcExecutionError, match="损坏"):
        submit(script, cfg)
    assert not remote.writes and not remote.uploads


@pytest.mark.parametrize("change", ["script", "dependency", "script_text", "script_sha256", "dependency_sha256",
                                    "dependency_size", "traversal", "absolute", "reserved", "dependency_target"])
def test_local_changes_and_tampered_plans_prevent_upload(script, tmp_path, cfg, remote, change):
    dep = tmp_path / "data.dat"
    dep.write_bytes(b"original")
    plan = copy.deepcopy(slurm.prepare_script(script, [dep]))
    if change == "script":
        script.write_bytes(b"#!/bin/sh\necho changed\n")
    elif change == "dependency":
        dep.write_bytes(b"changed")
    elif change == "script_text":
        plan["script_text"] = "#!/bin/sh\necho tampered\n"
    elif change == "script_sha256":
        plan["script_sha256"] = "0" * 64
    elif change == "dependency_sha256":
        plan["files"][0]["sha256"] = "0" * 64
    elif change == "dependency_size":
        plan["files"][0]["size_bytes"] += 1
    elif change == "dependency_target":
        plan["files"][0]["relative_path"] = "../escape"
    else:
        plan["script_relative"] = {"traversal": "../escape.sh", "absolute": "/escape.sh",
                                    "reserved": ".hermes-job-id"}[change]
    with pytest.raises(executor.HpcExecutionError, match="变化|计划"):
        submit(script, cfg, plan=plan)
    assert not remote.writes and not remote.uploads
    assert remote.submissions == 0


@pytest.mark.parametrize("failure", ["write_error", "upload_error", "sha_error", "sha_mismatch", "mkdir_error"])
def test_upload_and_verification_failures_never_sbatch(script, tmp_path, cfg, remote, failure):
    dep = tmp_path / "data.dat"
    dep.write_bytes(b"data")
    setattr(remote, failure, True)
    with pytest.raises(executor.SubmissionNotStarted) as failed:
        submit(script, cfg, plan=slurm.prepare_script(script, [dep]))
    assert failed.value.submission_state == "not_submitted"
    assert remote.submissions == 0
    assert not any("sbatch --parsable" in c for c in remote.commands)


def test_local_dependency_changed_during_transfer_never_sbatch(script, tmp_path, cfg, remote):
    dep = tmp_path / "data.dat"
    dep.write_bytes(b"old")
    remote.after_upload = lambda path: path.write_bytes(b"new")
    with pytest.raises(executor.HpcExecutionError, match="变化"):
        submit(script, cfg, plan=slurm.prepare_script(script, [dep]))
    assert remote.submissions == 0
    assert not any("sbatch --parsable" in c for c in remote.commands)


@pytest.mark.parametrize("failure", ["submit_error", "before_receipt", "empty-output", "zero-output", "multiline-output"])
def test_failed_or_ambiguous_submit_leaves_marker_and_retry_blocks(script, cfg, remote, failure):
    if failure == "submit_error":
        remote.submit_error = True
    elif failure == "before_receipt":
        remote.network_mode = "before_receipt"
    else:
        remote.submit_output = {"empty-output": "", "zero-output": "0",
                                "multiline-output": "123\nbroken"}[failure]
    with pytest.raises(executor.HpcExecutionError, match="提交失败"):
        submit(script, cfg)
    assert remote.marker
    assert remote.submissions == 1
    uploads_before = (len(remote.writes), len(remote.uploads))
    with pytest.raises(executor.HpcExecutionError, match="待确认"):
        submit(script, cfg)
    assert (len(remote.writes), len(remote.uploads)) == uploads_before
    assert remote.submissions == 1
    command = next(c for c in remote.commands if "sbatch --parsable" in c)
    failed_branch = command.rsplit("  else\n", 1)[1]
    assert "rm -f" not in failed_branch


def test_lost_response_after_atomic_receipt_retry_returns_same_job(script, cfg, remote):
    remote.network_mode = "after_receipt"
    with pytest.raises(executor.HpcExecutionError, match="SSH/网络错误"):
        submit(script, cfg)
    writes_before = len(remote.writes)
    ledger = []
    job = submit(script, cfg, callback=ledger.append)
    assert job["job_id"] == "123"
    assert ledger == [job]
    assert remote.submissions == 1
    assert len(remote.writes) == writes_before


def test_callback_error_retry_recovers_ledger_without_new_submit(script, cfg, remote):
    def fail_callback(job):
        raise RuntimeError("ledger unavailable")
    with pytest.raises(RuntimeError, match="ledger unavailable"):
        submit(script, cfg, callback=fail_callback)
    ledger = []
    job = submit(script, cfg, callback=ledger.append)
    assert ledger == [job]
    assert remote.submissions == 1
    assert len(remote.writes) == 1


def test_racing_receipt_checked_under_lock_before_publishing_staging(script, cfg, remote):
    remote.race_receipt = "789;current_cluster"
    ledger = []
    job = submit(script, cfg, callback=ledger.append)
    assert job["job_id"] == "789"
    assert ledger == [job]
    assert remote.submissions == 0
    # Uploads only touch a unique reserved staging directory, never active input.
    assert all("/.hermes-stage-" in path for path, _, _ in remote.writes)
    command = remote.commands[-1]
    lock = command.index("flock -n 9")
    probe = command.index("if test -e '.hermes-job-id'")
    marker = command.index("touch .hermes-submitting")
    publication = command.index("  mv -T --")
    sbatch = command.index("sbatch --parsable")
    atomic_receipt = command.index("mv -T -- .hermes-job-id.tmp .hermes-job-id")
    clear_marker = command.index("rm -f -- .hermes-submitting")
    assert lock < probe < marker < publication < sbatch < atomic_receipt < clear_marker
    assert "9>.hermes-submit.lock" in command
    assert "LC_ALL=C awk" in command
    assert "NR != 1" in command
    assert "receipt=${receipt%.}" in command
    assert "printf '%s\\n' \"$receipt\"" not in command


def test_dependency_sha_mismatch_after_script_sha_passes(script, tmp_path, cfg, remote, monkeypatch):
    dep = tmp_path / "data.dat"
    dep.write_bytes(b"original")
    original_ssh = remote.ssh

    def ssh(host, command, timeout=120):
        if command.startswith("sha256sum --") and command.endswith("/data.dat'"):
            remote.sha_mismatch = True
        return original_ssh(host, command, timeout)

    monkeypatch.setattr(slurm, "run_ssh", ssh)
    with pytest.raises(executor.HpcExecutionError, match="SHA256 不符 data.dat"):
        submit(script, cfg, plan=slurm.prepare_script(script, [dep]))
    assert len([c for c in remote.commands if c.startswith("sha256sum --")]) == 2
    assert remote.submissions == 0


def test_upload_network_exception_never_sbatch(script, tmp_path, cfg, remote, monkeypatch):
    dep = tmp_path / "data.dat"
    dep.write_bytes(b"data")

    def scp(*args, **kwargs):
        raise OSError("offline simulated transfer loss")

    monkeypatch.setattr(slurm, "run_scp", scp)
    with pytest.raises(executor.HpcExecutionError, match="上传失败"):
        submit(script, cfg, plan=slurm.prepare_script(script, [dep]))
    assert remote.submissions == 0


def test_script_changed_during_write_never_sbatch(script, cfg, remote, monkeypatch):
    original_write = remote.write

    def write(host, remote_path, content, timeout=60):
        original_write(host, remote_path, content, timeout)
        script.write_bytes(b"#!/bin/sh\necho changed-after-plan\n")

    monkeypatch.setattr(slurm, "write_remote_file", write)
    with pytest.raises(executor.HpcExecutionError, match="变化"):
        submit(script, cfg)
    assert remote.submissions == 0


def test_marker_appearing_at_final_lock_blocks_submission(script, cfg, remote, monkeypatch):
    original_ssh = remote.ssh

    def ssh(host, command, timeout=120):
        if "sbatch --parsable" in command:
            remote.marker = True
        return original_ssh(host, command, timeout)

    monkeypatch.setattr(slurm, "run_ssh", ssh)
    with pytest.raises(executor.HpcExecutionError, match="待确认"):
        submit(script, cfg)
    assert remote.submissions == 0
    assert all("/.hermes-stage-" in path for path, _, _ in remote.writes)


@pytest.mark.parametrize("root", ["relative/path", "~other/path", "/work\nmalicious", "/work\\path", ""])
def test_bad_remote_root_rejected_without_remote_access(script, cfg, remote, root):
    with pytest.raises(executor.HpcExecutionError, match="remote_root"):
        submit(script, cfg, root=root)
    assert remote.commands == []


def test_tilde_resolution_failure_uses_mock_executor_ssh(script, cfg, remote):
    remote.home_error = True
    with pytest.raises(executor.HpcExecutionError, match="解析远端"):
        submit(script, cfg, root="~/jobs")
    assert remote.commands == ['printf %s "$HOME"']
    assert not remote.writes and not remote.uploads


@pytest.mark.parametrize("directive", [
    "--chdir work/deep --output logs/%j.out --error errors/%j.err --input model.dat",
    "--chdir=work/deep --output=logs/%j.out --error=errors/%j.err --input=model.dat",
    "-D work/deep -o logs/%j.out -e errors/%j.err -i model.dat",
    "-Dwork/deep -ologs/%j.out -eerrors/%j.err -imodel.dat",
])
def test_long_and_short_header_path_plan(script, cfg, remote, directive):
    text = f"#!/bin/sh\n#SBATCH {directive}\necho not-executed\n"
    script.write_text(text, encoding="utf-8")
    plan = slurm.prepare_script(script)
    assert plan["log_plan"] == {
        "working_directory": {"kind": "relative", "path": "work/deep"},
        "output": "logs/%j.out", "error": "errors/%j.err", "input": "model.dat",
        "explicit": ["chdir", "error", "input", "output"],
        "create_directories": ["work/deep", "work/deep/errors", "work/deep/logs"],
        "validate_directories": [],
    }
    submit(script, cfg, plan=plan)
    assert remote.writes[0][1] == text
    assert {"/work/jobs/ordinary/work", "/work/jobs/ordinary/work/deep",
            "/work/jobs/ordinary/work/deep/logs", "/work/jobs/ordinary/work/deep/errors"} <= remote.directories
    assert "/work/jobs/ordinary/logs" not in remote.created_directories
    assert all("%" not in path for path in remote.created_directories)
    assert remote.submissions == 1


def test_logs_percent_filename_is_safe_and_uses_job_not_script_directory(tmp_path, cfg, remote):
    script = tmp_path / "scripts" / "run.sh"
    script.parent.mkdir()
    script.write_bytes(b"#!/bin/sh\n#SBATCH --output=logs/%j.out\n")
    plan = slurm.prepare_script(script, input_root=tmp_path)
    assert plan["log_plan"]["create_directories"] == [".", "logs"]
    submit(script, cfg, plan=plan)
    assert "/work/jobs/ordinary/logs" in remote.directories
    assert "/work/jobs/ordinary/scripts/logs" not in remote.directories
    assert "test -d '/work/jobs/ordinary/logs'" in remote.commands[-1]
    assert remote.submissions == 1


def test_only_exact_header_directives_affect_resources_and_logs(script):
    text = ("#!/bin/sh\n# Output example: #SBATCH --output=logs/%j/out\n"
            "#SBATCH-not-a-directive --array=1 --output=bad/%j/file\n"
            "#SBATCH --output=logs/%j.out\n"
            "echo ignored\n#SBATCH --chdir=/outside\n#SBATCH --array=1\n")
    script.write_text(text, encoding="utf-8")
    plan = slurm.prepare_script(script)
    assert plan["directives"] == ["#SBATCH --output=logs/%j.out"]
    assert plan["log_plan"]["create_directories"] == [".", "logs"]
    assert plan["log_plan"]["working_directory"] == {"kind": "relative", "path": "."}


@pytest.mark.parametrize("directive", [
    "--output=logs/%j/file.out", "--error=errors/%N/file.err",
    "-ologs/%x/file", "-eerrors/%j/file", "--output=/outside/%j/file",
])
def test_percent_parent_is_rejected_in_preflight(script, remote, directive):
    script.write_text(f"#!/bin/sh\n#SBATCH {directive}\n", encoding="utf-8")
    with pytest.raises(executor.HpcExecutionError, match="父目录.*%.*不支持"):
        slurm.prepare_script(script)
    assert remote.commands == remote.writes == remote.uploads == []


@pytest.mark.parametrize("directive", [
    "--chdir=../outside", "-Dwork/../../outside", "--output=../outside/file",
    "--chdir=work --error=../../outside/file", "--input=../outside/file",
    "--chdir=work/%j", "--output=.hermes-job-id/file",
])
def test_unapproved_relative_path_escape_is_rejected(script, directive):
    script.write_text(f"#!/bin/sh\n#SBATCH {directive}\n", encoding="utf-8")
    with pytest.raises(executor.HpcExecutionError, match="escape|保留|不支持"):
        slurm.prepare_script(script)


@pytest.mark.parametrize("existing", [False, True])
def test_absolute_log_parents_are_read_only(script, cfg, remote, existing):
    script.write_bytes(b"#!/bin/sh\n#SBATCH --output=/outside/logs/%j.out --error=/other/errors/job.err\n")
    if existing:
        remote.directories.update({"/outside/logs", "/other/errors"})
        assert submit(script, cfg)["job_id"] == "123"
    else:
        with pytest.raises(executor.SubmissionNotStarted, match="日志父目录不存在") as failed:
            submit(script, cfg)
        assert failed.value.submission_state == "not_submitted"
        assert remote.submissions == 0
        assert remote.writes == []
    assert all(path.startswith("/work/jobs/ordinary") for path in remote.created_directories)
    assert "/outside/logs" not in remote.created_directories
    assert "/other/errors" not in remote.created_directories


@pytest.mark.parametrize("missing", ["chdir", "relative-log-parent", None])
def test_absolute_chdir_does_not_authorize_external_mkdir(script, cfg, remote, missing):
    script.write_bytes(b"#!/bin/sh\n#SBATCH -D '/external/working dir' -o logs/%j.out\n")
    if missing != "chdir":
        remote.directories.add("/external/working dir")
    if missing is None:
        remote.directories.add("/external/working dir/logs")
        submit(script, cfg)
    else:
        with pytest.raises(executor.SubmissionNotStarted, match="chdir|日志父目录"):
            submit(script, cfg)
        assert remote.submissions == 0
    assert all(not path.startswith("/external") for path in remote.created_directories)


def test_relative_chdir_and_default_output_create_approved_workdir(script, cfg, remote):
    script.write_bytes(b"#!/bin/sh\n#SBATCH --chdir=work/nested\n")
    plan = slurm.prepare_script(script)
    assert plan["log_plan"]["create_directories"] == ["work/nested"]
    submit(script, cfg, plan=plan)
    assert "/work/jobs/ordinary/work/nested" in remote.directories
    assert "--chdir" not in remote.commands[-1]


def test_log_directory_file_collision_is_rejected(script, tmp_path):
    script.write_bytes(b"#!/bin/sh\n#SBATCH --output=logs/%j.out\n")
    dependency = tmp_path / "logs"
    dependency.write_bytes(b"ordinary file, not a directory")
    with pytest.raises(executor.HpcExecutionError, match="文件/目录冲突"):
        slurm.prepare_script(script, [dependency])


def test_log_metadata_is_bound_and_cannot_be_removed_after_approval(script, cfg, remote):
    script.write_bytes(b"#!/bin/sh\n#SBATCH --output=logs/%j.out\n")
    plan = slurm.prepare_script(script)
    plan["log_plan"]["create_directories"] = ["."]
    with pytest.raises(executor.SubmissionNotStarted, match="计划.*变化"):
        submit(script, cfg, plan=plan)
    assert len(remote.commands) == 1
    assert remote.writes == remote.uploads == []


def test_existing_remote_log_symlink_is_not_followed(script, cfg, remote):
    script.write_bytes(b"#!/bin/sh\n#SBATCH --output=logs/deep/%j.out\n")
    remote.symlinks.add("/work/jobs/ordinary/logs")
    with pytest.raises(executor.SubmissionNotStarted, match="symlink"):
        submit(script, cfg)
    assert remote.created_directories == set()
    assert remote.submissions == 0


def test_lock_rechecks_directories_before_marker_or_submission(script, cfg, remote):
    script.write_bytes(b"#!/bin/sh\n#SBATCH --output=logs/%j.out\n")
    remote.before_lock = lambda fake: fake.directories.remove("/work/jobs/ordinary/logs")
    with pytest.raises(executor.SubmissionUncertain, match="日志父目录不存在"):
        submit(script, cfg)
    assert remote.submissions == 0
    assert not remote.marker
    assert remote.published == []


def test_all_sbatch_environment_is_cleaned_without_overriding_export(script, cfg, remote):
    script.write_bytes(b"#!/bin/sh\n#SBATCH --export=NONE --ntasks=7 --output=logs/%j.out\n")
    submit(script, cfg)
    command = remote.commands[-1]
    assert executor.clean_sbatch_prefix().rstrip() + " sbatch" in command
    assert "SBATCH_" in command
    assert "eval" not in command
    assert "$(bad)" not in command
    assert "--export=" not in command
    assert "--ntasks=" not in command
    assert remote.effective_environment == {"KEEP_ME": "literal"}
    assert "/unapproved" not in remote.directories


def test_executor_io_adapter_uses_no_slurm_transport_or_root_api(script, tmp_path, cfg, remote, monkeypatch):
    dependency = tmp_path / "dependency.dat"
    dependency.write_bytes(b"adapter-content")
    plan = slurm.prepare_script(script, [dependency])

    def forbidden(*args, **kwargs):
        raise AssertionError("io=executor must not call slurm's default adapter")

    for api in ("run_ssh", "run_scp", "write_remote_file", "_resolve_remote_root", "read_submission_receipt", "clean_sbatch_prefix"):
        monkeypatch.setattr(slurm, api, forbidden)
    calls = []
    original = executor.read_submission_receipt

    def receipt(host, path, timeout=120, runner=None):
        calls.append((host, path, timeout, runner))
        return original(host, path, timeout=timeout, runner=runner)

    monkeypatch.setattr(executor, "read_submission_receipt", receipt)
    original_ssh = remote.ssh
    monkeypatch.setattr(executor, "run_ssh", original_ssh)
    job = submit(script, cfg, plan=plan, root="~/adapter", io=executor)
    assert job["remote_path"] == "/home/alice/adapter/ordinary"
    assert calls == [("login0", job["remote_path"], 17, original_ssh)]
    assert remote.commands[0] == 'printf %s "$HOME"'
    assert len(remote.uploads) == 1
    assert remote.writes[0][1] == plan["script_text"]


def test_default_adapter_only_needs_slurm_transport_mocks(script, cfg, remote, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("default adapter must not use executor remote APIs")

    for api in ("run_ssh", "run_scp", "write_remote_file", "_resolve_remote_root"):
        monkeypatch.setattr(executor, api, forbidden)
    assert submit(script, cfg, root="~/default-adapter")["job_id"] == "123"
    assert remote.commands[0] == 'printf %s "$HOME"'


@pytest.mark.parametrize("recover_only", [False, True])
def test_receipt_recovery_precedes_all_local_plan_reads(cfg, remote, monkeypatch, recover_only):
    remote.receipt = "123\n"

    def forbidden(*args, **kwargs):
        raise AssertionError("recovery must not read/validate any local plan")

    monkeypatch.setattr(slurm, "_checked_plan", forbidden)
    job = slurm.submit_script("login0", {}, cfg, "/work/jobs", "ordinary", None, recover_only)
    assert job["job_id"] == "123"
    assert len(remote.commands) == 1
    assert remote.writes == remote.uploads == []


def test_recover_only_without_receipt_remains_unknown_and_never_uploads(cfg, remote, monkeypatch):
    monkeypatch.setattr(slurm, "_checked_plan", lambda *args: pytest.fail("must not consult local plan"))
    with pytest.raises(executor.SubmissionUncertain, match="recover_only") as failed:
        slurm.submit_script("login0", {}, cfg, "/work/jobs", "ordinary", None, True)
    assert failed.value.submission_state == "unknown"
    assert remote.writes == remote.uploads == []
    assert remote.submissions == 0
    assert len(remote.commands) == 1


def test_receipt_network_failure_is_typed_unknown(script, cfg, remote):
    remote.probe_error = True
    with pytest.raises(executor.SubmissionUncertain, match="SSH/网络或读取错误") as failed:
        submit(script, cfg)
    assert failed.value.submission_state == "unknown"
    assert remote.writes == remote.uploads == []


@pytest.mark.parametrize("stdout", ["123", "123\n", "123;cluster\n", "000123\n"])
def test_successful_sbatch_receipt_preserves_only_original_optional_lf(script, cfg, remote, stdout):
    remote.submit_output = stdout
    assert submit(script, cfg)["job_id"] == "123"
    assert remote.receipt == stdout  # Fake does NOT normalize broken shell output.
    command = remote.commands[-1]
    assert "receipt=$(cat -- .hermes-job-id.tmp && printf '.')" in command
    assert "printf '%s\\n' \"$receipt\"" not in command
    assert "printf '%s' \"$receipt\"" in command
    assert not remote.marker


@pytest.mark.parametrize("stdout", ["123\n\n", "123\n\n\n", "123 \n", " 123\n", "123\n456\n"])
@pytest.mark.parametrize("phase", ["probe", "locked-probe", "sbatch"])
def test_corrupt_receipt_extra_lines_never_become_valid(script, cfg, remote, stdout, phase):
    if phase == "probe":
        remote.receipt = stdout
    elif phase == "locked-probe":
        remote.race_receipt = stdout
    else:
        remote.submit_output = stdout
    with pytest.raises(executor.SubmissionUncertain):
        submit(script, cfg)
    assert remote.submissions == (1 if phase == "sbatch" else 0)
    if phase == "probe":
        assert remote.writes == remote.uploads == []
    if phase == "locked-probe":
        assert remote.published == []
    if phase == "sbatch":
        assert remote.marker


def test_in_root_alias_preserves_upload_name_and_script_reference(script, tmp_path, cfg, remote, monkeypatch):
    script.write_bytes(b"#!/bin/sh\npython alias.py\n")
    real = tmp_path / "real.py"
    real.write_bytes(b"print('not executed locally')\n")
    alias = tmp_path / "alias.py"
    mock_symlinks(monkeypatch, {alias: real})
    plan = slurm.prepare_script(script, [alias])
    assert plan["files"][0]["local_path"] == str(alias.absolute())
    assert plan["files"][0]["resolved_path"] == str(real.resolve())
    assert plan["files"][0]["relative_path"] == "alias.py"
    submit(script, cfg, plan=plan)
    assert remote.uploads[0][0] == alias.absolute()
    assert remote.uploads[0][1].endswith("/alias.py")
    assert remote.bytes["/work/jobs/ordinary/alias.py"] == real.read_bytes()
    assert "/work/jobs/ordinary/real.py" not in remote.bytes
    assert remote.writes[0][1] == "#!/bin/sh\npython alias.py\n"


def test_script_alias_and_root_symlink_keep_logical_mapping(tmp_path, cfg, remote, monkeypatch):
    entity_root = tmp_path / "physical"
    entity_root.mkdir()
    real_script = entity_root / "real.sbatch"
    real_script.write_bytes(b"#!/bin/sh\n")
    dependency = entity_root / "data.dat"
    dependency.write_bytes(b"content")
    logical_root = tmp_path / "logical-root"
    logical_script = logical_root / "alias.sbatch"
    mock_symlinks(monkeypatch, {logical_root: entity_root, logical_script: real_script})
    plan = slurm.prepare_script(logical_script, [logical_root / "data.dat"], logical_root)
    assert plan["input_root"] == str(logical_root.absolute())
    assert plan["resolved_input_root"] == str(entity_root.resolve())
    assert plan["script_path"] == str(logical_script.absolute())
    assert plan["script_resolved_path"] == str(real_script.resolve())
    assert plan["script_relative"] == "alias.sbatch"
    assert plan["files"][0]["relative_path"] == "data.dat"
    submit(logical_script, cfg, plan=plan)
    assert remote.writes[0][0].endswith("/alias.sbatch")
    assert remote.uploads[0][0] == logical_root / "data.dat"


def test_alias_retarget_to_same_hash_entity_is_still_plan_change(script, tmp_path, cfg, remote, monkeypatch):
    first, second = tmp_path / "first.py", tmp_path / "second.py"
    first.write_bytes(b"identical")
    second.write_bytes(b"identical")
    alias = tmp_path / "alias.py"
    links = mock_symlinks(monkeypatch, {alias: first})
    plan = slurm.prepare_script(script, [alias])
    links[alias.absolute()] = second.absolute()
    with pytest.raises(executor.SubmissionNotStarted, match="计划已变化"):
        submit(script, cfg, plan=plan)
    assert remote.writes == remote.uploads == []


def test_distinct_aliases_of_same_entity_keep_both_selected_names(script, tmp_path, monkeypatch):
    real = tmp_path / "real.dat"
    real.write_bytes(b"same entity")
    first, second = tmp_path / "alias-one.dat", tmp_path / "alias-two.dat"
    mock_symlinks(monkeypatch, {first: real, second: real})
    plan = slurm.prepare_script(script, [first, second])
    assert [item["relative_path"] for item in plan["files"]] == ["alias-one.dat", "alias-two.dat"]
    assert plan["files"][0]["resolved_path"] == plan["files"][1]["resolved_path"]


def test_freeze_preserves_original_manifest_and_relative_packet(tmp_path, cfg, remote):
    script = tmp_path / "source" / "scripts" / "run.sbatch"
    script.parent.mkdir(parents=True)
    original = b"\xef\xbb\xbf#!/bin/sh\r\n#SBATCH --chdir=work --output=logs/%j.out\r\npython alias.py\r\n"
    script.write_bytes(original)
    dependency = tmp_path / "source" / "data" / "model.bin"
    dependency.parent.mkdir()
    dependency.write_bytes(b"\x00\xff\r\n")
    plan = slurm.prepare_script(script, [dependency], tmp_path / "source")
    approved = copy.deepcopy(plan)
    folder = tmp_path / "jobdb" / "sid" / "packet"
    frozen = slurm.freeze_plan(plan, folder)
    assert {key: value for key, value in frozen.items() if key != "snapshot"} == approved
    assert plan == approved
    assert json.loads(json.dumps(frozen)) == frozen
    assert frozen["snapshot"]["manifest_sha256"] == digest(slurm._json_bytes(approved))
    assert (folder / "scripts" / "run.sbatch").read_bytes() == plan["script_text"].encode("utf-8")
    assert (folder / "data" / "model.bin").read_bytes() == b"\x00\xff\r\n"
    assert script.read_bytes() == original
    assert dependency.read_bytes() == b"\x00\xff\r\n"
    script.unlink()
    dependency.unlink()
    # Persistence omits script_text; local validation reconstructs it solely
    # from frozen bytes while approval remains the original SHA-bound manifest.
    persisted = copy.deepcopy(frozen)
    persisted.pop("script_text")
    job = submit(script, cfg, plan=persisted)
    assert job["job_id"] == "123"
    assert remote.uploads[0][0] == folder / "data" / "model.bin"
    assert remote.writes[0][1] == approved["script_text"]
    assert slurm.freeze_plan(persisted, folder) == frozen
    assert slurm.freeze_plan(approved, folder) == frozen


@pytest.mark.parametrize("tamper", ["script", "dependency", "record", "manifest-sha", "manifest-layout", "log-plan"])
def test_snapshot_tamper_is_rejected_without_original_reads(script, tmp_path, cfg, remote, tamper):
    dependency = tmp_path / "data.dat"
    dependency.write_bytes(b"original")
    folder = tmp_path / "packet"
    frozen = slurm.freeze_plan(slurm.prepare_script(script, [dependency]), folder)
    script.unlink()
    dependency.unlink()
    frozen.pop("script_text")
    if tamper == "script":
        (folder / "run.sbatch").write_bytes(b"#!/bin/sh\necho changed\n")
    elif tamper == "dependency":
        (folder / "data.dat").write_bytes(b"changed")
    elif tamper == "record":
        (folder / ".hermes-snapshot.json").write_bytes(b"corrupt")
    elif tamper == "manifest-sha":
        frozen["snapshot"]["manifest_sha256"] = "0" * 64
    elif tamper == "manifest-layout":
        frozen["files"][0]["relative_path"] = "../outside"
    else:
        frozen["log_plan"]["create_directories"] = ["unapproved"]
    with pytest.raises(executor.SubmissionNotStarted, match="snapshot|计划"):
        submit(script, cfg, plan=frozen)
    assert len(remote.commands) == 1
    assert remote.writes == remote.uploads == []
    assert remote.submissions == 0


def test_receipt_recovery_ignores_missing_or_tampered_snapshot(script, tmp_path, cfg, remote, monkeypatch):
    frozen = slurm.freeze_plan(slurm.prepare_script(script), tmp_path / "packet")
    script.unlink()
    (tmp_path / "packet" / "run.sbatch").write_bytes(b"tampered snapshot")
    remote.receipt = "456\n"
    monkeypatch.setattr(slurm, "_checked_plan", lambda *args: pytest.fail("receipt must precede snapshot reads"))
    assert submit(script, cfg, plan=frozen, recover_only=True)["job_id"] == "456"
    assert remote.writes == remote.uploads == []


def test_freeze_never_overwrites_wrong_existing_bytes(script, tmp_path):
    plan = slurm.prepare_script(script)
    folder = tmp_path / "packet"
    folder.mkdir()
    target = folder / "run.sbatch"
    target.write_bytes(b"unapproved existing data")
    with pytest.raises(executor.HpcExecutionError, match="expected.*拒绝覆盖"):
        slurm.freeze_plan(plan, folder)
    assert target.read_bytes() == b"unapproved existing data"
    assert not (folder / ".hermes-snapshot.json").exists()


def test_first_freeze_requires_sources_but_never_modifies_them(script, tmp_path):
    plan = slurm.prepare_script(script)
    script.unlink()
    with pytest.raises(executor.HpcExecutionError, match="普通文件"):
        slurm.freeze_plan(plan, tmp_path / "packet")
    assert not (tmp_path / "packet" / "run.sbatch").exists()


def test_freeze_atomic_create_race_does_not_overwrite(script, tmp_path, monkeypatch):
    plan = slurm.prepare_script(script)
    folder = tmp_path / "packet"

    def competing_install(temporary, target):
        assert temporary.read_bytes() == plan["script_text"].encode("utf-8")
        target.write_bytes(b"racer-owned bytes")
        raise FileExistsError("offline simulated atomic-install race")

    monkeypatch.setattr(slurm.os, "link", competing_install)
    with pytest.raises(executor.HpcExecutionError, match="expected.*拒绝覆盖"):
        slurm.freeze_plan(plan, folder)
    assert (folder / "run.sbatch").read_bytes() == b"racer-owned bytes"
    assert not (folder / ".hermes-snapshot.json").exists()


def test_snapshot_symlink_replacement_is_rejected_even_if_hash_matches(script, tmp_path, cfg, remote, monkeypatch):
    folder = tmp_path / "packet"
    frozen = slurm.freeze_plan(slurm.prepare_script(script), folder)
    alias = folder / "run.sbatch"
    entity = folder / "identical.sbatch"
    entity.write_bytes(alias.read_bytes())
    mock_symlinks(monkeypatch, {alias: entity})
    with pytest.raises(executor.SubmissionNotStarted, match="snapshot.*symlink"):
        submit(script, cfg, plan=frozen)
    assert remote.writes == []


def test_prepare_freeze_submit_never_scan_user_directories(script, tmp_path, cfg, remote, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("explicit packet files only; never scan user directories")

    monkeypatch.setattr(Path, "glob", forbidden)
    monkeypatch.setattr(Path, "rglob", forbidden)
    monkeypatch.setattr(Path, "iterdir", forbidden)
    plan = slurm.freeze_plan(slurm.prepare_script(script), tmp_path / "packet")
    assert submit(script, cfg, plan=plan)["job_id"] == "123"


def test_freeze_in_root_alias_materializes_logical_name(script, tmp_path, cfg, remote, monkeypatch):
    script.write_bytes(b"#!/bin/sh\npython alias.py\n")
    entity = tmp_path / "real.py"
    entity.write_bytes(b"print('approved alias bytes')\n")
    alias = tmp_path / "alias.py"
    mock_symlinks(monkeypatch, {alias: entity})
    original = slurm.prepare_script(script, [alias])
    folder = tmp_path / "packet"
    frozen = slurm.freeze_plan(original, folder)
    assert (folder / "alias.py").read_bytes() == entity.read_bytes()
    assert not (folder / "real.py").exists()
    script.unlink()
    entity.unlink()
    job = submit(script, cfg, plan=frozen)
    assert job["job_id"] == "123"
    assert remote.uploads[0][0] == folder / "alias.py"
    assert remote.bytes["/work/jobs/ordinary/alias.py"] == b"print('approved alias bytes')\n"


def test_frozen_dependency_change_during_upload_never_sbatch(script, tmp_path, cfg, remote):
    dependency = tmp_path / "data.dat"
    dependency.write_bytes(b"approved")
    frozen = slurm.freeze_plan(slurm.prepare_script(script, [dependency]), tmp_path / "packet")
    script.unlink()
    dependency.unlink()
    remote.after_upload = lambda path: path.write_bytes(b"changed frozen bytes")
    with pytest.raises(executor.SubmissionNotStarted, match="snapshot.*篡改"):
        submit(script, cfg, plan=frozen)
    assert remote.submissions == 0
    assert not remote.marker
    assert not any("sbatch --parsable" in command for command in remote.commands)


def test_freeze_location_does_not_rewrite_original_manifest_or_binding(script, tmp_path):
    original = slurm.prepare_script(script)
    one = slurm.freeze_plan(original, tmp_path / "one" / "packet")
    script.unlink()
    two = slurm.freeze_plan(one, tmp_path / "two" / "packet")
    assert one["snapshot"]["root"] != two["snapshot"]["root"]
    assert one["snapshot"]["manifest_sha256"] == two["snapshot"]["manifest_sha256"]
    assert {key: value for key, value in one.items() if key != "snapshot"} == original
    assert {key: value for key, value in two.items() if key != "snapshot"} == original


def cache_only_guard(monkeypatch, folder):
    """Reject original-source I/O and any write during public cache recovery."""
    cache_root = folder.absolute()
    for method in ("resolve", "read_bytes", "open", "stat", "is_file", "is_dir", "is_symlink", "exists"):
        original = getattr(Path, method)

        def read_cache_only(path, *args, _original=original, **kwargs):
            try:
                Path(path).absolute().relative_to(cache_root)
            except ValueError:
                pytest.fail(f"completed-packet recovery consulted an original/outside path: {path}")
            return _original(path, *args, **kwargs)

        monkeypatch.setattr(Path, method, read_cache_only)

    def forbidden(*args, **kwargs):
        pytest.fail("recover_frozen_plan must never prepare/refreeze/reapprove/write a packet")

    for method in ("write_bytes", "write_text", "mkdir", "unlink", "rename", "replace"):
        monkeypatch.setattr(Path, method, forbidden)
    monkeypatch.setattr(slurm, "prepare_script", forbidden)
    monkeypatch.setattr(slurm, "freeze_plan", forbidden)
    monkeypatch.setattr(slurm, "_atomic_frozen_file", forbidden)
    monkeypatch.setattr(slurm.os, "link", forbidden)
    monkeypatch.setattr(slurm.os, "replace", forbidden)


def test_recover_completed_packet_without_descriptor_or_original_sources(script, tmp_path, cfg, remote, monkeypatch):
    dependency = tmp_path / "data" / "input.bin"
    dependency.parent.mkdir()
    dependency.write_bytes(b"\x00\xff approved bytes")
    plan = slurm.prepare_script(script, [dependency])
    folder = tmp_path / "jobdb" / "sid" / "packet"
    frozen = slurm.freeze_plan(plan, folder)
    original_manifest = {key: value for key, value in plan.items() if key != "script_text"}
    approved = copy.deepcopy(original_manifest)
    proof_before = (folder / ".hermes-snapshot.json").read_bytes()
    script.unlink()
    dependency.unlink()
    with monkeypatch.context() as guard:
        cache_only_guard(guard, folder)
        recovered = slurm.recover_frozen_plan(original_manifest, folder)
    assert recovered == frozen
    assert original_manifest == approved
    assert (folder / ".hermes-snapshot.json").read_bytes() == proof_before
    persisted = {key: value for key, value in recovered.items() if key != "script_text"}
    assert submit(script, cfg, plan=persisted)["job_id"] == "123"
    assert remote.uploads[0][0] == folder / "data" / "input.bin"


@pytest.mark.parametrize("explicit_version", [False, True])
def test_recover_v1_packet_adds_only_unsigned_fields_without_source_io(script, tmp_path, monkeypatch, explicit_version):
    script.write_bytes(b"#!/bin/sh\n#SBATCH --chdir=work --output=logs/%j.out\n")
    dependency = tmp_path / "input.bin"
    dependency.write_bytes(b"approved dependency")
    # Legacy prepare_script had already resolved every selected source/root.
    plan = slurm.prepare_script(script.resolve(), [dependency.resolve()], tmp_path.resolve())
    folder = tmp_path / "packet"
    frozen = slurm.freeze_plan(plan, folder)
    added_keys = {"plan_version", "script_resolved_path", "resolved_input_root", "log_plan", "script_text"}
    legacy = {key: copy.deepcopy(value) for key, value in plan.items() if key not in added_keys}
    for item in legacy["files"]:
        item.pop("resolved_path")
    if explicit_version:
        legacy["plan_version"] = 1
    approved = copy.deepcopy(legacy)
    script.unlink()
    dependency.unlink()
    with monkeypatch.context() as guard:
        cache_only_guard(guard, folder)
        recovered = slurm.recover_frozen_plan(legacy, folder)
    assert recovered == frozen
    assert legacy == approved
    assert recovered["plan_version"] == 2
    assert recovered["script_resolved_path"] == legacy["script_path"]
    assert recovered["resolved_input_root"] == legacy["input_root"]
    assert recovered["log_plan"]["create_directories"] == ["work", "work/logs"]
    for key, value in legacy.items():
        if key == "plan_version":
            continue
        if key == "files":
            assert [{name: data for name, data in item.items() if name != "resolved_path"}
                    for item in recovered["files"]] == value
        else:
            assert recovered[key] == value


@pytest.mark.parametrize("tamper", ["script", "bom", "crlf", "dependency", "sidecar-sha", "sidecar-json", "sidecar-version"])
def test_recover_completed_packet_rejects_sidecar_and_cache_tamper(script, tmp_path, monkeypatch, tamper):
    dependency = tmp_path / "input.bin"
    dependency.write_bytes(b"approved")
    plan = slurm.prepare_script(script, [dependency])
    folder = tmp_path / "packet"
    slurm.freeze_plan(plan, folder)
    approved = {key: value for key, value in plan.items() if key != "script_text"}
    cached_script = folder / "run.sbatch"
    proof = folder / ".hermes-snapshot.json"
    if tamper == "script":
        cached_script.write_bytes(b"#!/bin/sh\necho unapproved\n")
    elif tamper == "bom":
        cached_script.write_bytes(b"\xef\xbb\xbf" + cached_script.read_bytes())
    elif tamper == "crlf":
        cached_script.write_bytes(cached_script.read_bytes().replace(b"\n", b"\r\n"))
    elif tamper == "dependency":
        (folder / "input.bin").write_bytes(b"changed")
    elif tamper == "sidecar-sha":
        proof.write_bytes(slurm._json_bytes({"version": 1, "manifest_sha256": "0" * 64}))
    elif tamper == "sidecar-json":
        proof.write_bytes(b"unparseable")
    else:
        record = json.loads(proof.read_bytes())
        record["version"] = 2
        proof.write_bytes(slurm._json_bytes(record))
    proof_before = proof.read_bytes()
    script.unlink()
    dependency.unlink()
    with monkeypatch.context() as guard:
        cache_only_guard(guard, folder)
        with pytest.raises(executor.HpcExecutionError):
            slurm.recover_frozen_plan(approved, folder)
    assert proof.read_bytes() == proof_before  # No "repair" or fresh authorization.


@pytest.mark.parametrize("tamper", ["relative-script", "relative-dependency", "dependency-sha", "size", "directives", "root", "entity"])
def test_recover_v1_does_not_relax_any_old_signed_field(script, tmp_path, tamper):
    dependency = tmp_path / "input.bin"
    dependency.write_bytes(b"approved")
    plan = slurm.prepare_script(script.resolve(), [dependency.resolve()], tmp_path.resolve())
    folder = tmp_path / "packet"
    slurm.freeze_plan(plan, folder)
    legacy = {key: copy.deepcopy(value) for key, value in plan.items()
              if key not in {"plan_version", "script_text", "script_resolved_path", "resolved_input_root", "log_plan"}}
    for item in legacy["files"]:
        item.pop("resolved_path")
    if tamper == "relative-script":
        legacy["script_relative"] = "different.sbatch"
    elif tamper == "relative-dependency":
        legacy["files"][0]["relative_path"] = "different.bin"
    elif tamper == "dependency-sha":
        legacy["files"][0]["sha256"] = "0" * 64
    elif tamper == "size":
        legacy["files"][0]["size_bytes"] += 1
    elif tamper == "directives":
        legacy["directives"] = ["#SBATCH --ntasks=999"]
    elif tamper == "root":
        legacy["input_root"] = str(tmp_path / "different-root")
    else:
        legacy["script_resolved_path"] = str(tmp_path / "different.sbatch")
    script.unlink()
    dependency.unlink()
    with pytest.raises(executor.HpcExecutionError):
        slurm.recover_frozen_plan(legacy, folder)


@pytest.mark.parametrize("folder_exists", [False, True])
def test_recover_requires_complete_sidecar_never_trusts_unproved_cache(script, tmp_path, monkeypatch, folder_exists):
    plan = slurm.prepare_script(script)
    approved = {key: value for key, value in plan.items() if key != "script_text"}
    folder = tmp_path / "packet"
    if folder_exists:
        folder.mkdir()
        (folder / "run.sbatch").write_bytes(plan["script_text"].encode("utf-8"))
    script.unlink()
    monkeypatch.setattr(Path, "read_bytes", lambda *args: pytest.fail("absent sidecar must fail before any cached/source read"))
    with pytest.raises(executor.HpcExecutionError, match="不完整"):
        slurm.recover_frozen_plan(approved, folder)
    assert not (folder / ".hermes-snapshot.json").exists()


def test_recover_completed_packet_sidecar_symlink_is_rejected(script, tmp_path, monkeypatch):
    plan = slurm.prepare_script(script)
    folder = tmp_path / "packet"
    slurm.freeze_plan(plan, folder)
    approved = {key: value for key, value in plan.items() if key != "script_text"}
    proof = folder / ".hermes-snapshot.json"
    duplicate = folder / "duplicate.json"
    duplicate.write_bytes(proof.read_bytes())
    mock_symlinks(monkeypatch, {proof: duplicate})
    with pytest.raises(executor.HpcExecutionError, match="sidecar.*变化"):
        slurm.recover_frozen_plan(approved, folder)


def test_initial_home_error_is_probe_without_submission_evidence(script, cfg, remote):
    remote.home_error = True
    with pytest.raises(executor.SubmissionUncertain) as failed:
        submit(script, cfg, root="~/jobs")
    assert failed.value.phase == "probe"
    assert failed.value.receipt_evidence is False
    assert remote.writes == remote.uploads == []


@pytest.mark.parametrize("evidence", [False, True])
def test_read_only_receipt_failure_preserves_helper_evidence(script, cfg, remote, monkeypatch, evidence):
    expected = executor.SubmissionUncertain("read-only receipt evidence", phase="probe", receipt_evidence=evidence)

    def receipt(*args, **kwargs):
        assert kwargs["runner"] == remote.ssh
        raise expected

    monkeypatch.setattr(slurm, "read_submission_receipt", receipt)
    with pytest.raises(executor.SubmissionUncertain) as failed:
        submit(script, cfg)
    assert failed.value is expected
    assert failed.value.phase == "probe"
    assert failed.value.receipt_evidence is evidence
    assert remote.writes == remote.uploads == []


@pytest.mark.parametrize("failure", ["submit-error", "network", "locked-marker", "locked-corrupt-receipt"])
def test_locked_attempt_failures_never_get_read_only_probe_phase(script, cfg, remote, monkeypatch, failure):
    if failure == "submit-error":
        remote.submit_error = True
    elif failure == "network":
        remote.network_mode = "before_receipt"
    elif failure == "locked-corrupt-receipt":
        remote.race_receipt = "broken"
    else:
        original = remote.ssh

        def ssh(host, command, timeout=120):
            if "sbatch --parsable" in command:
                remote.marker = True
            return original(host, command, timeout)

        monkeypatch.setattr(slurm, "run_ssh", ssh)
    with pytest.raises(executor.SubmissionUncertain) as failed:
        submit(script, cfg)
    assert failed.value.phase == "submit"
    assert failed.value.submission_state == "unknown"

