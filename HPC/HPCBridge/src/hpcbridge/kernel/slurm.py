"""Content-bound Slurm packets, local approval snapshots and guarded submission.

Only explicitly selected files are read/uploaded. No local program is executed
and no user directory is scanned. A durable remote receipt is always consulted
before reading even a frozen packet; ambiguous attempts are never resubmitted.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import posixpath
import re
import shlex
import sys
import uuid
from pathlib import Path, PurePosixPath

from .executor import (
    HpcExecutionError,
    SubmissionNotStarted,
    SubmissionUncertain,
    _quote,
    clean_sbatch_prefix,
    job_name,
    read_submission_receipt,
    run_scp,
    run_ssh,
    write_remote_file,
)


# A required argument terminates a compact short-option group: -oa.out is
# output data, whereas -va1-3 contains the unsupported array option -a.
_SHORT_WITH_VALUE = frozenset("ABbcCdDeGiJLMmNnopqStwx")
_LONG_WITH_VALUE = frozenset({
    "--account", "--acctg-freq", "--array", "--batch", "--bb", "--bbf",
    "--begin", "--chdir", "--cluster-constraint", "--clusters", "--comment",
    "--constraint", "--container", "--container-id", "--core-spec",
    "--cores-per-socket", "--cpu-bind", "--cpu-freq", "--cpus-per-gpu",
    "--cpus-per-task", "--deadline", "--delay-boot", "--dependency",
    "--distribution", "--error", "--export", "--export-file", "--extra",
    "--extra-node-info", "--gid", "--gpu-bind", "--gpu-freq", "--gpus",
    "--gpus-per-node", "--gpus-per-socket", "--gpus-per-task", "--gres",
    "--gres-flags", "--hint", "--input", "--job-name", "--kill-on-invalid-dep",
    "--licenses", "--mail-type", "--mail-user", "--mcs-label", "--mem",
    "--mem-bind", "--mem-per-cpu", "--mem-per-gpu", "--mincpus", "--network",
    "--nodefile", "--nodelist", "--nodes", "--ntasks", "--ntasks-per-core",
    "--ntasks-per-gpu", "--ntasks-per-node", "--ntasks-per-socket",
    "--open-mode", "--output", "--partition", "--prefer", "--priority",
    "--profile", "--qos", "--reservation", "--signal", "--sockets-per-node",
    "--switches", "--thread-spec", "--threads-per-core", "--time", "--time-min",
    "--tmp", "--tres-bind", "--tres-per-task", "--uid", "--wait-all-nodes",
    "--wckey", "--wrap", "--exclude",
})
_LONG_FLAGS = frozenset({
    "--exclusive", "--ignore-pbs", "--no-kill", "--overcommit", "--oversubscribe",
    "--parsable", "--quiet", "--reboot", "--requeue", "--no-requeue", "--verbose",
    "--wait", "--test-only", "--hold", "--get-user-env", "--nice", "--help",
    "--usage", "--version",
})
_PATH_OPTIONS = {"--chdir": "chdir", "--output": "output", "--error": "error", "--input": "input"}
_SHORT_PATH_OPTIONS = {"D": "chdir", "o": "output", "e": "error", "i": "input"}
_RECEIPT_RE = re.compile(r"([0-9]+)(?:;[^\s]+)?")
_SHA_RE = re.compile(r"[0-9a-f]{64}")
_RECEIPT_SHELL_RE = r"^0*[1-9][0-9]*(;[^[:space:]]+)?$"
_RECEIPT_SHELL_CHECK = (
    "printf '%s' \"$receipt\" | LC_ALL=C awk "
    + _quote(
        f"NR != 1 || $0 !~ /{_RECEIPT_SHELL_RE}/ {{ bad=1 }} "
        "END { exit (bad || NR != 1) }"
    )
)
_SNAPSHOT_RECORD = ".hermes-snapshot.json"
_MANIFEST_KEYS = frozenset({
    "plan_version", "script_path", "script_resolved_path", "script_relative",
    "script_text", "script_sha256", "input_root", "resolved_input_root",
    "files", "directives", "log_plan",
})


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _fingerprint(path: Path) -> tuple[str, int]:
    sha = hashlib.sha256()
    size = 0
    try:
        before = path.stat()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                sha.update(chunk)
                size += len(chunk)
        after = path.stat()
    except OSError as exc:
        raise HpcExecutionError(f"读取依赖文件失败：{path}") from exc
    identity = lambda stat: (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
    if identity(before) != identity(after) or size != after.st_size:
        raise HpcExecutionError(f"依赖文件在校验期间变化：{path}")
    return sha.hexdigest(), size


def _receipt_id(text: str) -> str | None:
    match = _RECEIPT_RE.fullmatch(text.removesuffix("\n"))
    if match:
        return match.group(1).lstrip("0") or None
    return None


def _safe_relative(relative: str, *, directory=False) -> str:
    if not isinstance(relative, str):
        raise HpcExecutionError("相对目标路径必须是字符串")
    parts = PurePosixPath(relative).parts
    if directory and relative == ".":
        return relative
    if (not parts or PurePosixPath(relative).is_absolute()
            or ".." in relative.split("/")
            or any(p.casefold().startswith(".hermes-") for p in parts)
            or any(c in relative for c in "\x00\r\n\\")):
        raise HpcExecutionError(f"不安全或保留的相对目标路径（不能 escape）：{relative}")
    return PurePosixPath(relative).as_posix()


def _relative(path: Path, root: Path) -> str:
    try:
        return _safe_relative(path.relative_to(root).as_posix())
    except ValueError as exc:
        raise HpcExecutionError(f"本地文件必须在 input_root 内：{path}") from exc


def _contained(entity: Path, resolved_root: Path) -> None:
    try:
        entity.relative_to(resolved_root)
    except ValueError as exc:
        raise HpcExecutionError(f"symlink 实体必须仍在 resolved input_root 内：{entity}") from exc


def _regular(path: Path) -> Path:
    try:
        resolved = Path(path).resolve(strict=True)
        if not resolved.is_file():
            raise HpcExecutionError(f"本地路径不存在或不是普通文件：{path}")
        return resolved
    except (OSError, ValueError, RuntimeError) as exc:
        raise HpcExecutionError(f"本地路径不存在或不是普通文件：{path}") from exc


def _check_directive(directive: str) -> dict[str, str]:
    try:
        tokens = shlex.split(directive.lstrip()[len("#SBATCH"):], comments=True)
    except ValueError as exc:
        raise HpcExecutionError(f"SBATCH 指令引号无效：{directive}") from exc
    paths = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            break
        if token in {"hetjob", "packjob", "--hetjob", "--packjob"}:
            raise HpcExecutionError("不支持 Slurm heterogeneous/hetjob 作业")
        if token.startswith("--"):
            option, separator, argument = token.partition("=")
            if len(option) > 2 and ("--array".startswith(option) or "--clusters".startswith(option)):
                raise HpcExecutionError("不支持 Slurm array 或跨集群 clusters 作业")
            candidates = [known for known in _LONG_WITH_VALUE | _LONG_FLAGS if known.startswith(option)]
            canonical = option if option in _LONG_WITH_VALUE else (candidates[0] if len(candidates) == 1 else option)
            if canonical == "--wrap":
                raise HpcExecutionError("--wrap is not supported; provide an explicit approved script file")
            if canonical in _LONG_WITH_VALUE:
                if not separator:
                    index += 1
                    if index >= len(tokens):
                        raise HpcExecutionError(f"SBATCH 参数缺少值：{option}")
                    argument = tokens[index]
                if canonical in _PATH_OPTIONS:
                    paths[_PATH_OPTIONS[canonical]] = argument
        elif token.startswith("-") and token != "-":
            for offset, flag in enumerate(token[1:], start=1):
                if flag in {"a", "M"}:
                    raise HpcExecutionError("不支持 Slurm array/-a 或跨集群 clusters/-M 作业")
                if flag in _SHORT_WITH_VALUE:
                    argument = token[offset + 1:]
                    if not argument:
                        index += 1
                        if index >= len(tokens):
                            raise HpcExecutionError(f"SBATCH 参数缺少值：-{flag}")
                        argument = tokens[index]
                    if flag in _SHORT_PATH_OPTIONS:
                        paths[_SHORT_PATH_OPTIONS[flag]] = argument
                    break
        index += 1
    return paths


def _directives(text: str) -> list[str]:
    result = []
    for line in text.splitlines():
        stripped = line.lstrip()
        if not stripped:
            continue
        if not stripped.startswith("#"):
            break  # Slurm stops processing directives at the first executable line.
        if re.match(r"^#SBATCH(?:\s|$)", stripped):
            _check_directive(line)
            result.append(line)
    return result


def inject_path(text: str, directories) -> str:
    """Insert a managed PATH block after #SBATCH directives, before execution.

    Directories must be absolute POSIX paths; they are shell-quoted and the
    trailing $PATH stays unquoted so the original environment is preserved.
    """
    unique = []
    for directory in directories or []:
        if not isinstance(directory, str) or not directory.startswith("/") or any(c in directory for c in "\r\n\x00\\"):
            raise HpcExecutionError("受管 PATH 只接受绝对目录")
        if directory not in unique:
            unique.append(directory)
    if not unique:
        return text
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or not lines[0].startswith("#!"):
        return text
    insert = 1
    for index, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped:
            continue
        if re.match(r"^#SBATCH(?:\s|$)", stripped):
            insert = index + 1
            continue
        if stripped.startswith("#"):
            continue
        break
    block = ["# HPCBridge managed PATH (verified absolute executables)",
             "export PATH=" + ":".join(shlex.quote(directory) for directory in unique) + ':"$PATH"']
    return "\n".join(lines[:insert] + block + lines[insert:])


def _path_value(value: str, label: str) -> str:
    if not value or any(c in value for c in "\x00\r\n\\"):
        raise HpcExecutionError(f"SBATCH {label} 路径无效")
    return value


def _log_plan(directives: list[str]) -> dict:
    options = {}
    for directive in directives:
        options.update(_check_directive(directive))
    chdir = _path_value(options.get("chdir", "."), "chdir")
    if "%" in chdir:
        raise HpcExecutionError("chdir 中的 Slurm % 占位目录不支持预先准备，未提交")
    absolute_work = chdir.startswith("/")
    work = chdir if absolute_work else _safe_relative(chdir, directory=True)
    create = set() if absolute_work else {work}
    validate = {work} if absolute_work else set()
    output = _path_value(options.get("output", "slurm-%j.out"), "output")
    error = _path_value(options.get("error", output), "error")
    for label, value in (("output", output), ("error", error)):
        parent = posixpath.dirname(value) or "."
        if "%" in parent:
            raise HpcExecutionError(f"SBATCH {label} 父目录含 Slurm % 占位；jobID 前无法安全创建，不支持此路径")
        if value.startswith("/"):
            validate.add(parent)
        else:
            _safe_relative(value)
            if absolute_work:
                validate.add(posixpath.join(work, parent))
            else:
                create.add(_safe_relative(posixpath.join(work, parent).removeprefix("./"), directory=True))
    input_path = _path_value(options.get("input", "/dev/null"), "input")
    if "input" in options and input_path != "none":
        if "%" in input_path:
            raise HpcExecutionError("SBATCH input 中的 Slurm % 占位不支持预检")
        if not input_path.startswith("/"):
            _safe_relative(input_path)
    return {
        "working_directory": {"kind": "absolute" if absolute_work else "relative", "path": work},
        "output": output, "error": error, "input": input_path,
        "explicit": sorted(options),
        "create_directories": sorted(create),
        "validate_directories": sorted(validate),
    }


def _check_targets(relatives: list[str], log_plan: dict) -> None:
    targets = {}
    full_targets = {target.casefold() for target in relatives}
    if len(full_targets) != len(relatives):
        raise HpcExecutionError("输入目标重复或大小写冲突")
    # Log directories/chdir must not collide with approved file targets either.
    paths = [(target, False) for target in relatives]
    paths += [(directory, True) for directory in log_plan["create_directories"] if directory != "."]
    for target, is_directory in paths:
        parts = PurePosixPath(target).parts
        for count in range(1, len(parts) + 1):
            prefix = "/".join(parts[:count])
            key = prefix.casefold()
            if key in targets and targets[key] != prefix:
                raise HpcExecutionError(f"输入/日志目标大小写冲突：{prefix}")
            if (count < len(parts) or is_directory) and key in full_targets:
                raise HpcExecutionError(f"输入/日志目标文件/目录冲突：{prefix}")
            targets[key] = prefix


def prepare_script(script_path: Path, input_files: list[Path] | None = None,
                   input_root: Path | None = None) -> dict:
    """Bind logical upload names separately from resolved, in-root entities.

    Normalize only the UTF-8 script (BOM/newlines). Aliases keep their selected
    logical name; resolving a symlink is solely a containment/content check.
    """
    script = Path(script_path).absolute()
    root = Path(input_root if input_root is not None else script.parent).absolute()
    try:
        resolved_root = root.resolve(strict=True)
        if not resolved_root.is_dir():
            raise HpcExecutionError("input_root 必须是存在的目录")
    except (OSError, ValueError, RuntimeError) as exc:
        raise HpcExecutionError("input_root 必须是存在的目录") from exc
    relative = _relative(script, root)
    entity = _regular(script)
    _contained(entity, resolved_root)
    try:
        text = entity.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, UnicodeError) as exc:
        raise HpcExecutionError("Slurm 脚本必须是可读取的 UTF-8 文本") from exc
    if not text.startswith("#!") or "\x00" in text:
        raise HpcExecutionError("Slurm 脚本必须以 #! shebang 开头且不能含空字符")
    directives = _directives(text)
    logs = _log_plan(directives)
    seen_paths = {script}
    files = []
    for source in input_files or []:
        local = Path(source).absolute()
        resolved = _regular(local)
        target = _relative(local, root)
        _contained(resolved, resolved_root)
        if local in seen_paths:
            raise HpcExecutionError(f"重复输入文件（包括脚本本身）：{local}")
        seen_paths.add(local)
        checksum, size = _fingerprint(resolved)
        if _regular(local) != resolved:
            raise HpcExecutionError(f"依赖 symlink 在校验期间变化：{local}")
        files.append({"local_path": str(local), "resolved_path": str(resolved),
                      "relative_path": target, "sha256": checksum, "size_bytes": size})
    if _regular(script) != entity or root.resolve(strict=True) != resolved_root:
        raise HpcExecutionError("脚本/input_root symlink 在校验期间变化")
    _check_targets([relative, *(item["relative_path"] for item in files)], logs)
    return {"plan_version": 2, "script_path": str(script), "script_resolved_path": str(entity),
            "script_relative": relative, "script_text": text,
            "script_sha256": _digest(text.encode("utf-8")),
            "input_root": str(root), "resolved_input_root": str(resolved_root),
            "files": files, "directives": directives, "log_plan": logs}


def _manifest(plan: dict) -> dict:
    """Validate the approved layout without consulting any original local file."""
    try:
        manifest = {key: copy.deepcopy(value) for key, value in plan.items() if key != "snapshot"}
        if set(manifest) != _MANIFEST_KEYS or manifest["plan_version"] != 2:
            raise ValueError("unsupported manifest")
        root = Path(manifest["input_root"])
        resolved_root = Path(manifest["resolved_input_root"])
        script = Path(manifest["script_path"])
        entity = Path(manifest["script_resolved_path"])
        if not all(path.is_absolute() for path in (root, resolved_root, script, entity)):
            raise ValueError("non-absolute source")
        if _relative(script, root) != manifest["script_relative"]:
            raise ValueError("script target")
        _contained(entity, resolved_root)
        text = manifest["script_text"]
        if not isinstance(text, str) or not text.startswith("#!") or any(c in text for c in "\x00\r"):
            raise ValueError("script text")
        if _digest(text.encode("utf-8")) != manifest["script_sha256"]:
            raise ValueError("script SHA256")
        directives = _directives(text)
        if directives != manifest["directives"] or _log_plan(directives) != manifest["log_plan"]:
            raise ValueError("directives/log plan")
        seen = {script}
        relatives = [manifest["script_relative"]]
        if not isinstance(manifest["files"], list):
            raise ValueError("files")
        for item in manifest["files"]:
            if set(item) != {"local_path", "resolved_path", "relative_path", "sha256", "size_bytes"}:
                raise ValueError("file fields")
            local, resolved = Path(item["local_path"]), Path(item["resolved_path"])
            if not local.is_absolute() or not resolved.is_absolute() or local in seen:
                raise ValueError("file source")
            seen.add(local)
            _contained(resolved, resolved_root)
            if _relative(local, root) != item["relative_path"]:
                raise ValueError("file target")
            if not isinstance(item["sha256"], str) or not _SHA_RE.fullmatch(item["sha256"]):
                raise ValueError("file SHA256")
            if type(item["size_bytes"]) is not int or item["size_bytes"] < 0:
                raise ValueError("file size")
            relatives.append(item["relative_path"])
        _check_targets(relatives, manifest["log_plan"])
        return manifest
    except (AttributeError, KeyError, TypeError, ValueError, HpcExecutionError) as exc:
        raise HpcExecutionError("Slurm 提交计划无效或已变化，未提交作业") from exc


def _snapshot_path(snapshot: dict, relative: str) -> Path:
    root = Path(snapshot["root"])
    path = root.joinpath(*PurePosixPath(_safe_relative(relative)).parts)
    # A frozen file and every in-packet parent must remain real, not symlinks.
    current = root
    for part in PurePosixPath(relative).parts:
        current = current / part
        if current.is_symlink():
            raise HpcExecutionError(f"snapshot 路径已变化（symlink）：{current}")
    entity = _regular(path)
    if entity != Path(snapshot["resolved_root"]).joinpath(*PurePosixPath(relative).parts):
        raise HpcExecutionError(f"snapshot 实体路径已变化：{path}")
    return path


def _snapshot_record(manifest: dict) -> dict:
    return {"version": 1, "manifest_sha256": _digest(_json_bytes(manifest))}


def _checked_plan(plan: dict) -> dict:
    try:
        if "script_text" not in plan and "snapshot" in plan:
            # Persisted approvals may omit script_text: rehydrate only from the
            # frozen relative tree, then bind it to the original script SHA.
            snapshot = plan["snapshot"]
            root = Path(snapshot["root"])
            if (root.is_symlink() or not root.is_absolute()
                    or root.resolve(strict=True) != Path(snapshot["resolved_root"])):
                raise HpcExecutionError("snapshot 根目录已变化")
            data = _snapshot_path(snapshot, plan["script_relative"]).read_bytes()
            if _digest(data) != plan["script_sha256"]:
                raise HpcExecutionError("snapshot 脚本已变化/篡改")
            plan = dict(plan, script_text=data.decode("utf-8"))
    except HpcExecutionError:
        raise
    except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        raise HpcExecutionError("Slurm 提交计划/snapshot 无效或已变化，未提交作业") from exc
    manifest = _manifest(plan)
    try:
        if "snapshot" not in plan:
            fresh = prepare_script(Path(manifest["script_path"]),
                                   [Path(item["local_path"]) for item in manifest["files"]],
                                   Path(manifest["input_root"]))
            if fresh != manifest:
                raise HpcExecutionError("本地脚本/依赖内容或提交计划已变化，未提交作业")
            return fresh
        snapshot = copy.deepcopy(plan["snapshot"])
        record = _snapshot_record(manifest)
        if (set(snapshot) != {"version", "root", "resolved_root", "manifest_sha256"}
                or snapshot["version"] != record["version"]
                or snapshot["manifest_sha256"] != record["manifest_sha256"]):
            raise HpcExecutionError("snapshot 与原批准 manifest 不匹配")
        root, resolved_root = Path(snapshot["root"]), Path(snapshot["resolved_root"])
        if (not root.is_absolute() or not resolved_root.is_absolute() or root.is_symlink()
                or not root.is_dir() or root.resolve(strict=True) != resolved_root):
            raise HpcExecutionError("snapshot 根目录已变化或不存在")
        record_path = root / _SNAPSHOT_RECORD
        if record_path.is_symlink() or record_path.resolve(strict=True) != resolved_root / _SNAPSHOT_RECORD:
            raise HpcExecutionError("snapshot 记录路径已变化")
        if record_path.read_bytes() != _json_bytes(record):
            raise HpcExecutionError("snapshot 记录已篡改或与批准 manifest 不匹配")
        script = _snapshot_path(snapshot, manifest["script_relative"])
        if script.read_bytes() != manifest["script_text"].encode("utf-8"):
            raise HpcExecutionError("snapshot 脚本已变化/篡改")
        for item in manifest["files"]:
            checksum, size = _fingerprint(_snapshot_path(snapshot, item["relative_path"]))
            if (checksum, size) != (item["sha256"], item["size_bytes"]):
                raise HpcExecutionError(f"snapshot 依赖已变化/篡改：{item['relative_path']}")
        return dict(manifest, snapshot=snapshot)
    except HpcExecutionError:
        raise
    except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        raise HpcExecutionError("Slurm 提交计划/snapshot 无效或已变化，未提交作业") from exc


def _atomic_frozen_file(root: Path, relative: str, content: bytes, expected: str) -> None:
    """Install without overwrite (including races), then verify the durable bytes."""
    path = root.joinpath(*PurePosixPath(relative).parts)
    current = root
    for part in PurePosixPath(relative).parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise HpcExecutionError(f"snapshot 父目录不能是 symlink：{current}")
        current.mkdir(exist_ok=True)
    if path.is_symlink():
        raise HpcExecutionError(f"snapshot 文件不能是 symlink：{path}")
    if path.exists():
        if _fingerprint(path) != (expected, len(content)):
            raise HpcExecutionError(f"已冻结文件与 expected 不同，拒绝覆盖：{path}")
        return
    temporary = path.parent / (".hermes-freeze-" + uuid.uuid4().hex)
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if _fingerprint(temporary) != (expected, len(content)):
            raise HpcExecutionError("snapshot atomic 写入校验失败")
        try:
            os.link(temporary, path)  # Atomic create-if-absent, never replace approval bytes.
        except FileExistsError:
            pass
        if path.is_symlink() or _fingerprint(path) != (expected, len(content)):
            raise HpcExecutionError(f"已冻结文件与 expected 不同，拒绝覆盖：{path}")
    finally:
        temporary.unlink(missing_ok=True)


def _atomic_frozen_source(root, relative, source, expected, size):
    path = root.joinpath(*PurePosixPath(relative).parts)
    parent = root
    for part in PurePosixPath(relative).parts[:-1]:
        parent = parent / part
        if parent.is_symlink():
            raise HpcExecutionError("snapshot parent cannot be a symlink")
        parent.mkdir(exist_ok=True)
    if path.is_symlink():
        raise HpcExecutionError("snapshot target cannot be a symlink")
    if path.exists():
        if _fingerprint(path) != (expected, size):
            raise HpcExecutionError("snapshot content differs; no overwrite")
        return
    temporary = path.parent / (".hermes-freeze-" + uuid.uuid4().hex)
    try:
        with Path(source).open("rb") as incoming, temporary.open("xb") as outgoing:
            for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                outgoing.write(chunk)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        if _fingerprint(temporary) != (expected, size):
            raise HpcExecutionError("input changed during streaming snapshot")
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
        if path.is_symlink() or _fingerprint(path) != (expected, size):
            raise HpcExecutionError("snapshot publication differs from approval")
    finally:
        temporary.unlink(missing_ok=True)


def freeze_plan(plan: dict, folder: Path) -> dict:
    """Freeze approved bytes under folder; return unchanged manifest + snapshot.

    snapshot={version, root, resolved_root, manifest_sha256}; the binding hashes
    ONLY the original manifest, not a location-dependent rewritten manifest.
    Callers can persist manifest and snapshot separately and combine on resume.
    A completed same-folder snapshot is reusable even after sources disappear.
    """
    if "script_text" not in plan and "snapshot" in plan:
        plan = _checked_plan(plan)
    manifest = _manifest(plan)
    root = Path(folder).absolute()
    try:
        if root.is_symlink():
            raise HpcExecutionError("snapshot 根目录不能是 symlink")
        root.mkdir(parents=True, exist_ok=True)
        snapshot = dict(_snapshot_record(manifest), root=str(root), resolved_root=str(root.resolve(strict=True)))
        frozen = dict(manifest, snapshot=snapshot)
        if (root / _SNAPSHOT_RECORD).exists() or (root / _SNAPSHOT_RECORD).is_symlink():
            return _checked_plan(frozen)  # Never demand original sources for an existing snapshot.
        checked = _checked_plan(plan)
        _atomic_frozen_file(root, manifest["script_relative"], manifest["script_text"].encode("utf-8"),
                            manifest["script_sha256"])
        for item in manifest["files"]:
            source = (_snapshot_path(checked["snapshot"], item["relative_path"])
                      if "snapshot" in checked else Path(item["local_path"]))
            _atomic_frozen_source(root, item["relative_path"], source, item["sha256"], item["size_bytes"])
        _checked_plan(checked)
        record = _json_bytes(_snapshot_record(manifest))
        _atomic_frozen_file(root, _SNAPSHOT_RECORD, record, _digest(record))
        return _checked_plan(frozen)
    except HpcExecutionError:
        raise
    except (OSError, ValueError, RuntimeError) as exc:
        raise HpcExecutionError(f"冻结 Slurm approval snapshot 失败：{exc}") from exc


def recover_frozen_plan(original_manifest: dict, folder: Path) -> dict:
    """Recover a completed packet whose descriptor was not persisted yet.

    The approval is original_manifest, NEVER the on-disk sidecar. V2 only gets
    its omitted script_text back. V1's source paths were already canonical, so
    new entity fields can be copied from those signed strings without resolving
    or reading a source. Every existing signed field, layout, SHA, directive and
    size is preserved. A complete sidecar must bind the reconstructed full plan;
    missing/inconsistent proofs are errors, not permission to refreeze/reapprove.
    This function is entirely read-only, including on failure.
    """
    try:
        if not isinstance(original_manifest, dict) or "snapshot" in original_manifest:
            raise HpcExecutionError("恢复必须使用原批准 manifest，不能使用 snapshot 自行授权")
        approved = copy.deepcopy(original_manifest)
        version = approved.get("plan_version", 1)
        if type(version) is not int or version not in {1, 2}:
            raise HpcExecutionError("不支持的原批准 manifest 版本")
        root = Path(folder).absolute()
        if root.is_symlink() or not root.is_dir():
            raise HpcExecutionError("snapshot 不完整：完成 packet 根目录不存在或已变化")
        resolved_root = root.resolve(strict=True)
        record_path = root / _SNAPSHOT_RECORD
        if not record_path.exists() and not record_path.is_symlink():
            raise HpcExecutionError("snapshot 不完整：缺少完成 sidecar，拒绝从无证明缓存恢复")
        if record_path.is_symlink() or record_path.resolve(strict=True) != resolved_root / _SNAPSHOT_RECORD:
            raise HpcExecutionError("snapshot 完成 sidecar 路径已变化/篡改")
        record = json.loads(record_path.read_bytes())
        if (not isinstance(record, dict) or set(record) != {"version", "manifest_sha256"}
                or type(record["version"]) is not int or record["version"] != 1
                or not isinstance(record["manifest_sha256"], str)
                or not _SHA_RE.fullmatch(record["manifest_sha256"])):
            raise HpcExecutionError("snapshot 完成 sidecar 无效/篡改")
        snapshot = dict(record, root=str(root), resolved_root=str(resolved_root))
        data = _snapshot_path(snapshot, approved["script_relative"]).read_bytes()
        if _digest(data) != approved["script_sha256"]:
            raise HpcExecutionError("snapshot 脚本与原批准 SHA256 不同，拒绝自行新授权")
        text = data.decode("utf-8")  # Do NOT normalize altered cache bytes into apparent success.
        if "script_text" in approved and approved["script_text"] != text:
            raise HpcExecutionError("snapshot 脚本与原批准文本不同")
        plan = dict(approved, script_text=text)
        if version == 1:
            def canonical_string(value):
                # V1 prepare_script stored resolve() results. Check spelling
                # only: resolving here would consult deleted original sources.
                if not isinstance(value, str):
                    raise HpcExecutionError("旧 manifest canonical 源路径无效")
                path = Path(value)
                if not path.is_absolute() or ".." in path.parts or str(path) != value:
                    raise HpcExecutionError("旧 manifest 源路径必须是已批准 canonical 绝对路径")
                return value

            additions = {
                "script_resolved_path": canonical_string(approved["script_path"]),
                "resolved_input_root": canonical_string(approved["input_root"]),
                "log_plan": _log_plan(_directives(text)),
            }
            for key, value in additions.items():
                if key in approved and approved[key] != value:
                    raise HpcExecutionError(f"旧批准 manifest 签字段不可变化：{key}")
                plan[key] = value
            plan["plan_version"] = 2
            files = []
            for item in approved["files"]:
                resolved = canonical_string(item["local_path"])
                if "resolved_path" in item and item["resolved_path"] != resolved:
                    raise HpcExecutionError("旧批准依赖 canonical 实体路径不可变化")
                files.append(dict(item, resolved_path=resolved))
            plan["files"] = files
        # Validates raw script normalization, every signed legacy field and all
        # relative names before accepting the sidecar's expected manifest hash.
        manifest = _manifest(plan)
        return _checked_plan(dict(manifest, snapshot=snapshot))
    except HpcExecutionError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        raise HpcExecutionError(f"完成 snapshot 恢复失败，未读取原源或新授权：{exc}") from exc


def _resolve_remote_root(host: str, remote_root: str) -> str:
    """Default adapter uses THIS module's mockable SSH for HOME resolution."""
    if not remote_root.startswith("~"):
        return remote_root
    result = run_ssh(host, 'printf %s "$HOME"')
    home = (result.stdout or "").strip()
    if result.returncode != 0 or not home.startswith("/"):
        raise HpcExecutionError("无法解析远端 HOME：" + (result.stderr or result.stdout or ""))
    return home + remote_root[1:]


def _ssh(host: str, command: str, timeout: int, action: str, runner, *, uncertain=False):
    failure = SubmissionUncertain if uncertain else SubmissionNotStarted
    try:
        result = runner(host, command, timeout=timeout)
    except Exception as exc:
        raise failure(f"{action}：SSH/网络错误；未盲目重新提交：{exc}") from exc
    if result.returncode != 0:
        raise failure(f"{action}：{(result.stderr or result.stdout or '').strip()}")
    return result


def _receipt_command(receipt: str, marker: str) -> str:
    return (
        f"if test -e {_quote(receipt)} || test -L {_quote(receipt)}; then "
        f"receipt=$(cat -- {_quote(receipt)} && printf '.') || exit 44; "
        "receipt=${receipt%.}; "
        f"if {_RECEIPT_SHELL_CHECK}; then "
        "printf '%s' \"$receipt\"; else echo '提交回执损坏，未覆盖远端输入' >&2; exit 44; fi; "
        f"elif test -e {_quote(marker)} || test -L {_quote(marker)}; then "
        "echo '提交结果待确认，无有效回执，未覆盖远端输入' >&2; exit 42; "
    )


def _remote_directories(log_plan: dict, remote_dir: str) -> tuple[list[str], list[str]]:
    create = set()
    for relative in log_plan["create_directories"]:
        parts = PurePosixPath(relative).parts if relative != "." else ()
        # Every prefix gets its own symlink check before any mkdir can traverse it.
        for count in range(1, len(parts) + 1):
            create.add(posixpath.join(remote_dir, *parts[:count]))
    required = {remote_dir, *create, *log_plan["validate_directories"]}
    return sorted(create, key=lambda value: (value.count("/"), value)), sorted(required)


def _directory_tests(paths: list[str]) -> list[str]:
    return [f"test -d {_quote(path)} || {{ echo 'SBATCH chdir/日志父目录不存在，未创建外部目录' >&2; exit 46; }}"
            for path in paths]


def submit_script(host, plan, cfg, remote_root, name, on_submitted=None,
                  recover_only=False, io=None) -> dict:
    """Recover first; stage/hash/lock/publish exactly one approved ordinary job.

    io may be executor: all remote APIs, including root/receipt resolution, then
    use that adapter. The default preserves slurm.run_ssh/scp/write mocks.
    """
    adapter = io if io is not None else sys.modules[__name__]
    if (not isinstance(remote_root, str) or any(c in remote_root for c in "\x00\r\n\\")
            or not (remote_root.startswith("/") or remote_root == "~" or remote_root.startswith("~/"))):
        raise SubmissionNotStarted("remote_root 必须是 Linux 绝对目录或 ~/ 开头的目录")
    try:
        resolved_root = adapter._resolve_remote_root(host, remote_root)
    except Exception as exc:
        raise SubmissionUncertain(f"解析远端目录失败：{exc}", phase="probe") from exc
    if not isinstance(resolved_root, str) or not resolved_root.startswith("/") or any(c in resolved_root for c in "\x00\r\n\\"):
        raise SubmissionNotStarted("解析后的 remote_root 必须是安全的绝对目录")
    safe_name = job_name(name)
    remote_dir = posixpath.join(posixpath.normpath(resolved_root), safe_name)
    timeout = cfg.timeout("ssh", 120)
    runner = adapter.run_ssh

    def finish(receipt_text, *, phase="submit"):
        identifier = _receipt_id(str(receipt_text))
        if not identifier:
            raise SubmissionUncertain(f"提交回执无效 {remote_dir}；请确认远端状态，未盲目重提",
                                      phase=phase, receipt_evidence=True)
        job = {"job_name": safe_name, "job_id": identifier, "remote_path": remote_dir}
        if on_submitted is not None:
            on_submitted(job)
        return job

    # No manifest validation, source read or snapshot read precedes recovery.
    recovered = adapter.read_submission_receipt(host, remote_dir, timeout=timeout, runner=runner)
    if recovered is not None:
        return finish(recovered, phase="probe")
    if recover_only:
        raise SubmissionUncertain("没有远端提交回执；recover_only 结果待确认，拒绝上传或提交")
    try:
        checked = _checked_plan(plan)
    except HpcExecutionError as exc:
        raise SubmissionNotStarted(str(exc)) from exc
    stage = remote_dir + "/.hermes-stage-" + uuid.uuid4().hex
    targets = [(checked["script_relative"], checked["script_sha256"])]
    targets.extend((item["relative_path"], item["sha256"]) for item in checked["files"])
    directories = sorted({stage, *(posixpath.dirname(posixpath.join(stage, relative)) for relative, _ in targets)})
    create, required = _remote_directories(checked["log_plan"], remote_dir)
    preparation = [f"test ! -L {_quote(path)} || {{ echo '远端包/日志目录不能是 symlink' >&2; exit 46; }}"
                   for path in [remote_dir, *create]]
    # Absolute chdir/output/error parents are read-only checks, never mkdir targets.
    preparation += _directory_tests(checked["log_plan"]["validate_directories"])
    preparation.append("mkdir -p -- " + " ".join(_quote(path) for path in [*directories, *create]) + " || exit 45")
    preparation += _directory_tests(sorted({*required, *directories}))
    _ssh(host, "\n".join(preparation), timeout, "创建/验证远端作业、chdir 和日志父目录失败", runner)
    try:
        adapter.write_remote_file(host, posixpath.join(stage, checked["script_relative"]),
                                  checked["script_text"], timeout=timeout)
        for item in checked["files"]:
            local = (_snapshot_path(checked["snapshot"], item["relative_path"])
                     if "snapshot" in checked else Path(item["local_path"]))
            transferred = adapter.run_scp(local, f"{host}:{posixpath.join(stage, item['relative_path'])}",
                                          timeout=cfg.timeout("scp", 3600))
            if transferred.returncode != 0:
                raise HpcExecutionError(f"上传依赖失败 {local.name}："
                                        f"{(transferred.stderr or transferred.stdout or '').strip()}")
        _checked_plan(checked)
    except Exception as exc:
        raise SubmissionNotStarted(f"上传失败，未提交 Slurm 作业：{exc}") from exc
    for relative, expected in targets:
        verified = _ssh(host, f"sha256sum -- {_quote(posixpath.join(stage, relative))}",
                        timeout, f"远端 SHA256 校验失败 {relative}，未提交作业", runner)
        fields = (verified.stdout or "").split()
        if not fields or fields[0].lower() != expected:
            raise SubmissionNotStarted(f"远端 SHA256 不符 {relative}，未提交作业")

    publication = []
    for relative, _ in targets:
        parent = posixpath.dirname(relative)
        if parent:
            parts = PurePosixPath(parent).parts
            for count in range(1, len(parts) + 1):
                prefix = "./" + "/".join(parts[:count])
                publication.append(f"  test ! -L {_quote(prefix)} || exit 45")
            publication.append(f"  mkdir -p -- {_quote(parent)} || exit 45")
        publication.append(f"  mv -T -- {_quote(posixpath.join(stage, relative))} {_quote('./' + relative)} || exit 45")
    locked_probe = _receipt_command(".hermes-job-id", ".hermes-submitting")
    directory_check = "\n".join("  " + line for line in _directory_tests(required))
    # Do not override the script's --chdir/resources/--export. The shell's fixed
    # submission directory plus complete SBATCH_* cleanup determine actual paths.
    command = f"""cd {_quote(remote_dir)} && (
flock -n 9 || {{ echo '提交锁被占用，未重新提交' >&2; exit 41; }}
{locked_probe}else
{directory_check}
  touch .hermes-submitting || exit 45
{chr(10).join(publication)}
  if {adapter.clean_sbatch_prefix().rstrip()} sbatch --parsable --job-name={_quote(safe_name)} --ignore-pbs -- {_quote('./' + checked['script_relative'])} > .hermes-job-id.tmp; then
    receipt=$(cat -- .hermes-job-id.tmp && printf '.') || exit 44
    receipt=${{receipt%.}}
    if ! ( {_RECEIPT_SHELL_CHECK} ); then
      echo 'sbatch 未返回有效作业号，保留提交标记，请人工确认' >&2; exit 44
    fi
    mv -T -- .hermes-job-id.tmp .hermes-job-id || exit 45
    rm -f -- .hermes-submitting || exit 45
    printf '%s' "$receipt"
  else
    rc=$?; echo 'sbatch 失败，保留提交标记，请确认远端状态后再处理' >&2; exit "$rc"
  fi
fi
) 9>.hermes-submit.lock"""
    submitted = _ssh(host, command, timeout,
                     f"提交失败 {safe_name}（保留提交标记；请查询回执，未盲目重新提交）", runner, uncertain=True)
    return finish(submitted.stdout or "")
