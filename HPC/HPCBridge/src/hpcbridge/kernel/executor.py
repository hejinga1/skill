"""hermes-hpc 执行器：ssh / scp 封装 + sbatch 脚本生成。

所有远端操作都走 ssh -o BatchMode=yes：批处理下没有人在场，
任何交互式提示都会让进程挂死直到超时。
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]
_TRANSPORT = ContextVar("hpc_transport", default=None)


@contextmanager
def bind_transport(transport):
    token = _TRANSPORT.set(transport)
    try:
        yield
    finally:
        _TRANSPORT.reset(token)


def run_ssh(host, command, timeout=120):
    transport = _TRANSPORT.get()
    if transport is None or transport.host != host:
        raise HpcExecutionError("An authorized matching transport must be bound")
    return transport.run(command, timeout)


def run_scp(local, remote, timeout=3600):
    transport = _TRANSPORT.get()
    if transport is None or not remote.startswith(transport.host + ":"):
        raise HpcExecutionError("An authorized matching upload transport must be bound")
    return transport.upload(local, remote.split(":", 1)[1], timeout)


def _quote(path):
    return "'" + path.replace("'", "'\"'\"'") + "'"


def _resolve_remote_root(host, remote_root):
    if not remote_root.startswith("~"):
        return remote_root
    if remote_root != "~" and not remote_root.startswith("~/"):
        raise HpcExecutionError("Other accounts' home paths are not supported")
    reply = run_ssh(host, 'printf %s "$HOME"')
    home = (reply.stdout or "").strip()
    if reply.returncode or not home.startswith("/") or any(c in home for c in "\r\n\x00"):
        raise HpcExecutionError("Unable to resolve the authorized remote home")
    return home + remote_root[1:]


def write_remote_file(host, remote_path, content, timeout=60):
    encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
    result = run_ssh(host, f"printf %s {encoded} | base64 -d > {_quote(remote_path)}", timeout)
    if result.returncode:
        raise HpcExecutionError("Remote script write failed")


def job_name(raw: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_]", "_", raw).strip("_") or "Job"
    if not name[0].isalpha():
        name = "J_" + name
    if len(name) > 100:
        # Truncation alone loses FRONT/BACK and other distinguishing suffixes.
        digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
        name = name[:83].rstrip("_") + "_" + digest
    return name


class HpcExecutionError(RuntimeError):
    """ssh/scp/sbatch 执行失败。"""


class SubmissionUncertain(HpcExecutionError):
    """远端可能已经开始提交；必须恢复回执，不能盲目重提。"""

    submission_state = "unknown"

    def __init__(self, message, *, phase="submit", receipt_evidence=False):
        super().__init__(message)
        self.phase = phase
        self.receipt_evidence = bool(receipt_evidence)


class SubmissionNotStarted(HpcExecutionError):
    """确定在任何 sbatch 尝试前失败，可安全重试准备/上传。"""

    submission_state = "not_submitted"


def clean_sbatch_prefix() -> str:
    """Remove every SBATCH_* option environment variable, never its value.

    Only shell-safe variable names are emitted by sed; unquoted expansion is
    deliberate here and contains only pairs of ``-u`` and validated names.
    Slurm otherwise lets inherited options override the approved directives.
    """
    return r"env $(env | sed -n 's/^\(SBATCH_[A-Za-z0-9_]*\)=.*/-u \1/p')"


def _submission_receipt_id(text: str) -> str | None:
    """Accept exactly one positive ASCII job ID line, optionally ;cluster."""
    if not isinstance(text, str):
        return None
    match = re.fullmatch(r"([0-9]+)(?:;[^\s]+)?\n?", text)
    if match is None:
        return None
    identifier = match.group(1).lstrip("0")
    return identifier or None


def read_submission_receipt(
    host: str,
    remote_path: str,
    timeout: int = 120,
    runner=None,
) -> str | None:
    """Read an existing receipt without touching remote files or local inputs.

    A missing receipt *and* marker is the only evidence of no prior attempt.
    Empty/corrupt receipts, dangling symlinks, markers and transport failures
    are ambiguous. Preserve trailing newlines with a sentinel so shell command
    substitution cannot silently turn multiple receipt lines into one. Probe
    errors separately report whether a marker/corrupt receipt was observed.
    """
    if not isinstance(remote_path, str):
        raise SubmissionUncertain("无法查询提交回执：无效的远端路径", phase="probe")
    receipt = _quote(remote_path.rstrip("/") + "/.hermes-job-id")
    marker = _quote(remote_path.rstrip("/") + "/.hermes-submitting")
    check = (
        "printf '%s' \"$receipt\" | LC_ALL=C awk "
        + _quote(
            "NR != 1 || $0 !~ /^0*[1-9][0-9]*(;[^[:space:]]+)?$/ { bad=1 } "
            "END { exit (bad || NR != 1) }"
        )
    )
    command = (
        f"if test -e {receipt} || test -L {receipt}; then "
        f"if test -L {receipt} && ! test -e {receipt}; then "
        "echo '提交回执为悬空 symlink，未覆盖远端输入' >&2; exit 44; fi; "
        f"receipt=$(cat -- {receipt} && printf '.') || exit 43; "
        "receipt=${receipt%.}; "
        f"if {check}; then printf '%s' \"$receipt\"; "
        "else check_rc=$?; if test \"$check_rc\" -eq 1; then "
        "echo '提交回执为空或损坏，未覆盖远端输入' >&2; exit 44; "
        "else echo '无法执行回执校验，未覆盖远端输入' >&2; exit 43; fi; fi; "
        f"elif test -e {marker} || test -L {marker}; then "
        "echo '提交结果待确认，无有效回执，未覆盖远端输入' >&2; exit 42; fi"
    )
    try:
        result = (run_ssh if runner is None else runner)(host, command, timeout=timeout)
    except Exception as exc:
        raise SubmissionUncertain(
            f"无法查询提交回执 {remote_path}：SSH/网络或读取错误：{exc}",
            phase="probe", receipt_evidence=False,
        ) from exc
    try:
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise SubmissionUncertain(
                f"无法查询提交回执 {remote_path}：{detail}",
                phase="probe", receipt_evidence=result.returncode in {42, 44},
            )
        text = result.stdout or ""
        if text == "":
            return None
        identifier = _submission_receipt_id(text)
        if identifier is None:
            raise SubmissionUncertain(
                f"提交回执损坏，未覆盖远端输入：{remote_path}",
                phase="probe", receipt_evidence=True,
            )
        return identifier
    except SubmissionUncertain:
        raise
    except Exception as exc:
        raise SubmissionUncertain(
            f"无法查询提交回执 {remote_path}：SSH/网络或读取错误：{exc}",
            phase="probe", receipt_evidence=False,
        ) from exc


