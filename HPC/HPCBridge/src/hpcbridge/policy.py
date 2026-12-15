"""Caller-owned input paths and conservative credential exclusions."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

from .config import RequestError, normalize_path


SECRET_NAMES = {"credentials.db", "id_rsa", "id_dsa", "id_ed25519", "id_ecdsa"}


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def input_file(path, profile, state):
    path, _ = normalize_path(path, "local_path")
    if "\x00" in path:
        raise RequestError("INVALID_ARGUMENTS", "File path must not contain NUL")
    candidate = Path(path).expanduser().resolve(strict=True)
    if not candidate.is_file() or not candidate.is_relative_to(profile.workspace) or candidate.is_relative_to(state):
        raise RequestError("FORBIDDEN_FILE", "Only regular files in the caller-owned workspace are allowed")
    if any(part.lower() in {".ssh", ".hpcbridge", "credentials"} for part in candidate.parts) or candidate.name.lower() in SECRET_NAMES or candidate.name.startswith(".env"):
        raise RequestError("SENSITIVE_FILE", "Credential/configuration files are not computation inputs")
    with candidate.open("rb") as stream:
        header = stream.read(8192)
    if b"PRIVATE KEY-----" in header or header.startswith(b"PuTTY-User-Key-File"):
        raise RequestError("SENSITIVE_FILE", "Private keys cannot be read or transferred as computation inputs")
    return candidate


ACCOUNT_EXEMPT_KEYS = {"resolved_paths", "executables", "script_text"}


def redact(value, profile=None, *, keep_accounts=False):
    if isinstance(value, dict):
        return {k: redact(v, profile, keep_accounts=keep_accounts or k in ACCOUNT_EXEMPT_KEYS)
                for k, v in value.items()
                if k not in {"linux_user", "ssh_alias", "credential_ref", "configuration", "owner"}}
    if isinstance(value, (list, tuple)):
        return [redact(v, profile, keep_accounts=keep_accounts) for v in value]
    if isinstance(value, str):
        value = re.sub(r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token)\s*[:=]\s*[^\s,;]+", r"\1=[redacted]", value)
        if "PRIVATE KEY-----" in value:
            return "[sensitive content omitted]"
        if profile and not keep_accounts:
            for private in (profile.linux_user, profile.ssh_alias):
                value = re.sub(r"(?<![A-Za-z0-9_])" + re.escape(private) + r"(?![A-Za-z0-9_])", "[account]", value)
        return value
    return value
