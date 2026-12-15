"""Upload a regular file without submitting jobs or overwriting remote files."""
from __future__ import annotations

import posixpath
from pathlib import Path

from .executor import HpcExecutionError, _quote, _resolve_remote_root, run_scp, run_ssh


def upload_file(host: str, local: Path, cfg, remote_dir: str) -> dict:
    if not local.is_file():
        raise HpcExecutionError(f"本地文件不存在或不是普通文件：{local}")
    if any(c in remote_dir for c in "\x00\r\n\\") or not (
        remote_dir.startswith("/") or remote_dir == "~" or remote_dir.startswith("~/")
    ):
        raise HpcExecutionError("remote_dir 必须是 Linux 绝对目录或 ~/ 开头的当前用户目录")
    if any(c in local.name for c in "\x00\r\n"):
        raise HpcExecutionError("文件名不能包含换行或空字符")

    remote_dir = posixpath.normpath(_resolve_remote_root(host, remote_dir))
    target = posixpath.join(remote_dir, local.name)
    before = local.stat()
    ssh_timeout = cfg.timeout("ssh", 120)
    # Reject existing files, directories and dangling symlinks before transferring.
    prepare = run_ssh(host,
        f"mkdir -p -- {_quote(remote_dir)} && "
        f"if test -e {_quote(target)} || test -L {_quote(target)}; then "
        "echo '远端同名目标已存在，不覆盖' >&2; exit 43; "
        f"else mktemp -- {_quote(posixpath.join(remote_dir, '.hermes-upload-XXXXXXXXXX'))}; fi",
        timeout=ssh_timeout)
    if prepare.returncode != 0:
        raise HpcExecutionError(f"准备上传失败 {target}：{(prepare.stderr or prepare.stdout).strip()}")
    temp = (prepare.stdout or "").strip()
    # Only clean up the exact temporary file returned inside the chosen directory.
    if (posixpath.dirname(temp) != remote_dir
            or not posixpath.basename(temp).startswith(".hermes-upload-")
            or any(c in temp for c in "\x00\r\n")):
        raise HpcExecutionError("远端临时文件回执无效，未执行上传或清理")
    try:
        transferred = run_scp(local, f"{host}:{temp}", timeout=cfg.timeout("scp", 3600))
        if transferred.returncode != 0:
            raise HpcExecutionError(f"上传失败 {local.name}：{(transferred.stderr or transferred.stdout).strip()}")
        after = local.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise HpcExecutionError("本地文件在上传期间发生变化，未发布目标文件，请重试")
        size = run_ssh(host, f"stat -c %s -- {_quote(temp)}", timeout=ssh_timeout)
        if size.returncode != 0 or size.stdout.strip() != str(before.st_size):
            raise HpcExecutionError("远端文件大小校验失败，未发布目标文件")
        # A same-directory hard link publishes atomically and fails if the target
        # appeared during upload. -T also prevents linking into an existing directory.
        published = run_ssh(host, f"ln -T -- {_quote(temp)} {_quote(target)}", timeout=ssh_timeout)
        if published.returncode != 0:
            raise HpcExecutionError(
                f"发布上传文件失败 {target}（不会覆盖同名目标）：{(published.stderr or published.stdout).strip()}")
        return {"remote_dir": remote_dir, "remote_path": target, "size_bytes": before.st_size}
    finally:
        # Do not hide a transfer failure or turn a published file into a failed upload.
        # A failed cleanup leaves only a hidden temporary link, never deletes target.
        try:
            run_ssh(host, f"rm -f -- {_quote(temp)}", timeout=ssh_timeout)
        except Exception:
            pass
