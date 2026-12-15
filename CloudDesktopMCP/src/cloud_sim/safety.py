"""Trust-boundary checks shared by the HTTP service and local client."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import uuid

CHUNK_SIZE = 256 * 1024
MAX_MODEL = 512 * 1024 * 1024
MAX_BODY = 1024 * 1024


class BridgeError(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def require(ok, code="invalid-request", status=400):
    if not ok:
        raise BridgeError(code, status)


def uid(value):
    require(isinstance(value, str), "invalid-id")
    try:
        require(str(uuid.UUID(value)) == value, "invalid-id")
    except ValueError:
        raise BridgeError("invalid-id") from None
    return value


def sha(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
            result.update(chunk)
    return result.hexdigest()


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate-json-key")
            result[key] = value
        return result
    def invalid(_):
        raise BridgeError("non-finite-json")
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)
    except (ValueError, UnicodeError, RecursionError):
        raise BridgeError("invalid-json") from None


def fields(value, required, optional=()):
    require(isinstance(value, dict) and set(required) <= set(value)
            and set(value) <= set(required) | set(optional))


def text(value, limit=2000, empty=False):
    require(isinstance(value, str) and len(value) <= limit and (empty or bool(value.strip())))
    require(all(ord(c) >= 32 or c in "\n\t" for c in value), "invalid-text")
    return value


def safe_path(root, path):
    root, path = Path(root).absolute(), Path(path).absolute()
    require(".." not in path.parts and path.is_relative_to(root), "path-outside-root", 403)
    require(not str(path).startswith(("\\\\", "//")), "network-path-refused", 403)
    for item in (path, *path.parents):
        junction = getattr(os.path, "isjunction", lambda _: False)(item)
        require(not item.is_symlink() and not junction, "linked-path-refused", 403)
    return path


def read_key(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), "credential-file-required", 503)
    value = path.read_text(encoding="ascii").strip()
    require(bool(re.fullmatch(r"[0-9a-f]{64}", value)), "invalid-credential-file", 503)
    return value


def new_key(path):
    path = Path(path)
    with path.open("x", encoding="ascii") as out:
        out.write(secrets.token_hex(32) + "\n")
    path.chmod(0o600)
