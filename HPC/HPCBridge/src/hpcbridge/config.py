"""Local configuration and trusted identity context; never consume identity from tool arguments."""
from __future__ import annotations

from dataclasses import dataclass
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import tomllib


class RequestError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


PATH_ESCAPES = (("\t", "\\t"), ("\n", "\\n"), ("\r", "\\r"), ("\f", "\\f"), ("\v", "\\v"), ("\b", "\\b"))


def normalize_path(value, field="path"):
    """Repair JSON/console escape damage (e.g. ``\\t`` becoming a tab).

    Returns ``(text, repaired)``. Callers must use the returned absolute path
    from the resolved Path object in responses, never the raw user string.
    """
    if not isinstance(value, str) or not value.strip():
        raise RequestError("INVALID_ARGUMENTS", field + " must be a nonempty path string")
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'`":
        text = text[1:-1]
    repaired = False
    for char, escape in PATH_ESCAPES:
        if char in text:
            text = text.replace(char, escape)
            repaired = True
    if any(ord(char) < 32 for char in text):
        raise RequestError("INVALID_ARGUMENTS", field + " contains control characters; use forward slashes or escape backslashes")
    return text, repaired


@dataclass(frozen=True)
class Context:
    principal_id: str
    session_id: str = "local"
    provider: str = "local"

    @classmethod
    def local(cls):
        identity = getpass.getuser() + "@" + socket.gethostname()
        return cls("local:" + hashlib.sha256(identity.encode()).hexdigest()[:24])


@dataclass(frozen=True)
class Profile:
    name: str
    ssh_alias: str
    linux_user: str
    owner: str
    workspace: Path
    remote_root: str
    timeouts: dict
    credential_ref: str
    login_host: str = ""
    port: int = 22
    proxy_jump: str = ""

    def timeout(self, key, default):
        return self.timeouts.get(key, default)

    def binding(self):
        return {"name": self.name, "ssh_alias": self.ssh_alias, "linux_user": self.linux_user,
                "owner": self.owner, "workspace": str(self.workspace), "remote_root": self.remote_root,
                "timeouts": self.timeouts, "credential_ref": self.credential_ref,
                "login_host": self.login_host, "port": self.port, "proxy_jump": self.proxy_jump}


class Config:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("HPCBRIDGE_CONFIG") or Path.home() / ".hpcbridge/config.toml").expanduser().resolve()
        self.data = tomllib.loads(self.path.read_text(encoding="utf-8-sig")) if self.path.is_file() else {}
        storage = self.data.get("storage", {})
        state = Path(os.environ.get("HPCBRIDGE_STATE") or storage.get("state_directory")
                     or Path.home() / ".hpcbridge/state").expanduser()
        self.state = (state if state.is_absolute() else self.path.parent / state).resolve()
        self.mode = self.data.get("mode", "local")
        if self.mode not in {"local", "shared"}:
            raise RequestError("INVALID_CONFIGURATION", "mode must be local or shared")
        self.portal_url = self.data.get("portal_url", "")
        if self.portal_url and not str(self.portal_url).startswith("https://"):
            raise RequestError("INVALID_CONFIGURATION", "Use the operator-approved HTTPS Portal registration URL")

    def _toml_profile(self, name):
        item = self.data.get("profiles", {}).get(name)
        return item if isinstance(item, dict) else None

    def _query_store(self, function):
        from . import store
        try:
            store.database_path()
        except RuntimeError:
            with store.bind_database(self.state / "jobs.sqlite3"):
                return function()
        return function()

    def _stored_profile(self, name, context):
        if not (self.state / "jobs.sqlite3").is_file():
            return None
        try:
            from . import store
            return self._query_store(lambda: store.get_profile(context.principal_id, name))
        except (OSError, RuntimeError, ValueError):
            return None

    def profiles_for(self, context):
        items = {}
        for name, item in self.data.get("profiles", {}).items():
            if not isinstance(item, dict):
                continue
            owner = item.get("owner", Context.local().principal_id if self.mode == "local" else "")
            if owner == context.principal_id:
                items[name] = item
        if (self.state / "jobs.sqlite3").is_file():
            try:
                from . import store
                items.update(self._query_store(lambda: store.list_profiles(context.principal_id)))
            except (OSError, RuntimeError, ValueError):
                pass
        return items

    def profile(self, name, context):
        item = self._stored_profile(name, context) or self._toml_profile(name)
        if not isinstance(item, dict):
            raise RequestError("NEEDS_REGISTRATION", "Register an HPC Portal account and configure its private SSH profile first")
        return self.resolve_profile(name, item, context)

    def resolve_profile(self, name, item, context):
        """Validate a TOML/DB profile without requiring it to be persisted yet."""
        if not isinstance(item, dict):
            raise RequestError("NEEDS_REGISTRATION", "Register an HPC Portal account and configure its private SSH profile first")
        if self.mode == "shared" and context.provider == "local":
            raise RequestError("IDENTITY_PROVIDER_REQUIRED", "Shared deployment requires a trusted channel authentication adapter")
        owner = item.get("owner", Context.local().principal_id if self.mode == "local" else "")
        if not owner or owner != context.principal_id:
            raise RequestError("FORBIDDEN", "This connection profile is not authorized for this caller")
        user = str(item.get("account") or item.get("linux_user") or "").strip()
        alias = str(item.get("ssh_alias") or "").strip()
        login_host = str(item.get("login_host") or "").strip()
        port = item.get("port", 22)
        proxy = str(item.get("proxy_jump") or "").strip()
        if not user or not (alias or login_host):
            raise RequestError("NEEDS_REGISTRATION", "Provide the cluster login address and your account; never send a password")
        if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,63}", user):
            raise RequestError("INVALID_CONFIGURATION", "Use the lowercase Linux account name shown by your HPC portal")
        if user == "root":
            raise RequestError("INVALID_CONFIGURATION", "Use a non-privileged HPC account, not root")
        if alias:
            if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", alias):
                raise RequestError("INVALID_CONFIGURATION", "Invalid advanced SSH alias")
            target = alias
        else:
            if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", login_host):
                raise RequestError("INVALID_CONFIGURATION", "Login address must be a hostname or IPv4 address, not a command")
            target = user + "@" + login_host
        if type(port) is not int or not 1 <= port <= 65535:
            raise RequestError("INVALID_CONFIGURATION", "Port must be an integer in 1..65535")
        if proxy and not re.fullmatch(r"(?:[A-Za-z0-9_.-]+@)?[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", proxy):
            raise RequestError("INVALID_CONFIGURATION", "ProxyJump must be host or user@host, not a command")
        if not item.get("workspace_root"):
            raise RequestError("INVALID_CONFIGURATION", "Configure an existing caller-owned workspace_root")
        workspace_text, _ = normalize_path(item.get("workspace_root"), "workspace_root")
        workspace = Path(workspace_text).expanduser()
        workspace = (workspace if workspace.is_absolute() else self.path.parent / workspace).resolve()
        if not workspace.is_dir() or self.state.is_relative_to(workspace) or self.path.is_relative_to(workspace):
            raise RequestError("INVALID_CONFIGURATION", "Workspace must exist and must not contain service state or credentials")
        remote = item.get("remote_workshop", "~/workshop")
        if not isinstance(remote, str) or not (remote.startswith("/") or remote.startswith("~/")) or any(c in remote for c in "\r\n\x00\\"):
            raise RequestError("INVALID_CONFIGURATION", "Remote workshop must be an absolute path or current-user ~/ path")
        timeouts = {"ssh": 120, "scp": 3600, **self.data.get("timeouts", {})}
        if any(type(value) is not int or value <= 0 for value in timeouts.values()):
            raise RequestError("INVALID_CONFIGURATION", "Timeouts must be positive integers")
        return Profile(name, target, user, owner, workspace, remote, timeouts, item.get("credential_ref", target),
                       login_host, port, proxy)

    def ensure_state(self):
        if self.state.is_symlink():
            raise RequestError("PRIVATE_STATE_REQUIRED", "Service state must not be a symlink")
        try:
            self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError as exc:
            raise RequestError("PRIVATE_STATE_REQUIRED",
                "Private state directory is not writable; set [storage] state_directory to a writable private path") from exc
        if os.name == "posix" and self.state.stat().st_mode & 0o077:
            raise RequestError("PRIVATE_STATE_REQUIRED", "Restrict service state permissions before storing account metadata")

    @staticmethod
    def digest(value):
        return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()
