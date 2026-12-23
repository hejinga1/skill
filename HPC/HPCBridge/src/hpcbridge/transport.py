"""OpenSSH credentials stay in the operator's SSH configuration; no password/key arguments."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from .config import RequestError


def _openssh_executable(name):
    """Prefer Windows OpenSSH over Git's MSYS ssh/scp wrappers."""
    if os.name == "nt":
        system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        candidate = system_root / "System32" / "OpenSSH" / (name + ".exe")
        if candidate.is_file():
            return str(candidate)
    return shutil.which(name) or name


def _openssh_env(base_env=None):
    """Restore required Windows system directory vars when an MCP stdio host strips them.

    Windows System32\\OpenSSH\\ssh.exe exits 255 with empty stderr if ProgramData is missing
    (for example under MCP StdioClientTransport's default Windows env allowlist).
    """
    env = dict(os.environ if base_env is None else base_env)
    if os.name != "nt":
        return env
    lower_map = {k.lower(): k for k in env}

    def _get(name):
        k = lower_map.get(name.lower())
        return env.get(k, "") if k else ""

    def _set_default(name, value):
        if not _get(name) and value:
            env[name] = value
            lower_map[name.lower()] = name

    drive = _get("SystemDrive") or "C:"
    _set_default("SystemDrive", drive)
    sys_root = _get("SystemRoot") or _get("WINDIR") or f"{drive}\\Windows"
    _set_default("SystemRoot", sys_root)
    _set_default("WINDIR", sys_root)
    prog_data = _get("ProgramData") or _get("ALLUSERSPROFILE") or f"{drive}\\ProgramData"
    _set_default("ProgramData", prog_data)
    _set_default("ALLUSERSPROFILE", prog_data)
    _set_default("ComSpec", f"{sys_root}\\System32\\cmd.exe")
    return env


class OpenSSHTransport:
    def __init__(self, profile):
        self.profile = profile
        self.host = profile.ssh_alias
        self.ssh_executable = _openssh_executable("ssh")
        self.scp_executable = _openssh_executable("scp")
        self.options = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ForwardAgent=no",
                        "-o", "ClearAllForwardings=yes", "-o", "ConnectTimeout=15", "-o", "User=" + profile.linux_user]
        if profile.login_host:
            self.options += ["-o", "Port=" + str(profile.port)]
        if profile.proxy_jump:
            self.options += ["-o", "ProxyJump=" + profile.proxy_jump]
        self.details = self._resolve()
        self._binding = self._digest(self.details)

    @staticmethod
    def _digest(values):
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()

    def _resolve(self):
        result = subprocess.run([self.ssh_executable, *self.options, "-G", self.host], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", env=_openssh_env(), timeout=15)
        if result.returncode:
            raise RequestError("NEEDS_CREDENTIALS", "Configure the approved SSH alias and host-key trust outside chat")
        values = {}
        allowed = {"hostname", "port", "user", "identityfile", "certificatefile", "proxyjump", "hostkeyalias", "userknownhostsfile"}
        for line in result.stdout.splitlines():
            key, _, value = line.partition(" ")
            if key in allowed:
                values.setdefault(key, []).append(value)
        if values.get("user") != [self.profile.linux_user]:
            raise RequestError("IDENTITY_MISMATCH", "SSH identity does not match the approved account")
        if self.profile.login_host and values.get("hostname") != [self.profile.login_host]:
            raise RequestError("CONNECTION_CHANGED", "Resolved host differs from the configured login address")
        if self.profile.login_host and values.get("port") != [str(self.profile.port)]:
            raise RequestError("CONNECTION_CHANGED", "Resolved port differs from the configured port")
        # Bind routing and credential references, never read/store private-key contents.
        return values

    def binding(self):
        return self._binding

    def identity_files(self):
        """Candidate paths and which exist; never private-key contents."""
        values, seen = [], set()
        for value in self.details.get("identityfile", []):
            if not value or value == "none":
                continue
            path = Path(value).expanduser()
            text = str(path)
            if text in seen:
                continue
            seen.add(text)
            values.append({"path": text, "exists": path.is_file()})
        return values

    def _check(self):
        if self._digest(self._resolve()) != self._binding:
            raise RequestError("CONNECTION_CHANGED", "SSH configuration changed; repeat preflight and confirmation")

    def run(self, command, timeout=120):
        self._check()
        return subprocess.run([self.ssh_executable, *self.options, self.host, command], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", env=_openssh_env(), timeout=timeout)

    def upload(self, local, remote, timeout=3600):
        self._check()
        return subprocess.run([self.scp_executable, *self.options, str(local), self.host + ":" + remote],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=_openssh_env(), timeout=timeout)

    def download(self, remote, local, timeout=3600):
        self._check()
        return subprocess.run([self.scp_executable, *self.options, self.host + ":" + remote, str(local)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=_openssh_env(), timeout=timeout)

    def close(self):
        pass
