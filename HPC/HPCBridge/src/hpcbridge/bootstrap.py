"""Local-only key bootstrap. The password is typed to the system ssh client,
never collected by HPCBridge, an agent, MCP, logs or configuration.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def ensure_keypair(directory=None):
    directory = Path(directory or (Path.home() / ".ssh")).expanduser()
    private = directory / "id_ed25519"
    public = private.with_name(private.name + ".pub")
    if private.is_file() and public.is_file():
        return {"available": True, "private": str(private), "public": str(public), "created": False}
    if shutil.which("ssh-keygen") is None:
        return {"available": False, "reason": "ssh-keygen not found; install OpenSSH client"}
    try:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        result = subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C", "hpcbridge",
                                 "-f", str(private)], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": False, "reason": type(exc).__name__}
    if result.returncode or not public.is_file():
        return {"available": False, "reason": (result.stderr or "").strip()[:300] or "ssh-keygen failed"}
    return {"available": True, "private": str(private), "public": str(public), "created": True}


def copy_id_command(public, host, port, account):
    return "ssh-copy-id -i " + public + " -p " + str(port) + " " + account + "@" + host


def install_key(host, port, account, directory=None):
    """Run ssh-copy-id with inherited stdio so the user's password never enters
    this process. Falls back to a copy-paste command when unavailable."""
    keys = ensure_keypair(directory)
    if not keys["available"]:
        return keys
    target = account + "@" + host
    command = copy_id_command(keys["public"], host, port, account)
    if shutil.which("ssh-copy-id") is None:
        return {"available": False, "method": "manual", "public_key": keys["public"],
                "command": command,
                "instruction": "在本地终端运行该命令并输入一次密码；密码不会经过 HPCBridge。Windows 可用 Git Bash/WSL。"}
    try:
        result = subprocess.run(["ssh-copy-id", "-i", keys["public"], "-p", str(port), target], timeout=1800)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": False, "method": "ssh-copy-id", "reason": type(exc).__name__, "command": command}
    return {"available": result.returncode == 0, "method": "ssh-copy-id", "returncode": result.returncode,
            "public_key": keys["public"], "command": command}


def test_key(host, port, account, timeout=30):
    try:
        result = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                                 "-p", str(port), account + "@" + host, "whoami"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": False, "reason": type(exc).__name__}
    return {"available": result.returncode == 0, "account": (result.stdout or "").strip() or None,
            "reason": None if result.returncode == 0 else (result.stderr or "").strip()[:300]}
