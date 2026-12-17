"""Atomic single-HM publication with owned temporary-file cleanup."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from contextlib import suppress
from pathlib import Path


def sha256(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def _register(directory, token, temporary, destination, mesh_sha, original_sha):
    if directory is None:
        return None
    record = Path(directory) / ("publish-" + token + ".json")
    data = {"owner": "pcbmesh", "token": token, "path": str(temporary),
            "destination": str(destination), "mesh_sha256": mesh_sha, "input_sha256": original_sha}
    created = False
    try:
        with record.open("x", encoding="utf-8") as stream:
            created = True
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        if created:
            with suppress(OSError):
                record.unlink(missing_ok=True)
        raise
    return record


def cleanup_publication_files(directory):
    directory = Path(directory)
    if not directory.exists():
        return
    for manifest in directory.glob("publish-*.json"):
        if manifest.is_symlink():
            raise OSError("Refusing a symlinked publication record")
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not {"path", "destination", "token"} <= data.keys():
                raise ValueError("Missing publication ownership fields")
        except (ValueError, TypeError) as exc:
            raise OSError("Invalid mesh publication ownership record") from exc
        token = data.get("token", "")
        if data.get("owner") != "pcbmesh" or not re.fullmatch(r"[a-f0-9]{32}", token):
            raise OSError("Invalid mesh publication ownership record")
        temporary, destination = Path(data["path"]), Path(data["destination"])
        if (manifest.name != "publish-" + token + ".json" or
            temporary.name != ".pcbmesh-" + token + ".tmp" or
            temporary.parent.resolve() != destination.parent.resolve() or
            destination.suffix.lower() != ".hm" or temporary.is_symlink()):
            raise OSError("Refusing to delete an unowned publication file")
        temporary.unlink(missing_ok=True)
        manifest.unlink()


def publish_mesh(source, destination, *, expected_input_sha256=None,
                 expected_mesh_sha256=None, job_directory=None, cancelled=lambda: False):
    """Publish one accepted HM without overwriting any existing path."""
    source, destination = Path(source), Path(destination)
    if source.suffix.lower() != ".hm" or not source.is_file() or not source.stat().st_size:
        raise ValueError("Accepted source must be a nonempty HM")
    if destination.suffix.lower() != ".hm" or not destination.parent.is_dir() or destination.is_symlink():
        raise ValueError("Mesh destination must be a regular HM path in an existing directory")
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {destination}")
    if cancelled():
        raise InterruptedError("Cancelled before mesh publication")
    mesh_sha = sha256(source)
    if expected_mesh_sha256 and mesh_sha != expected_mesh_sha256:
        raise ValueError("Accepted mesh changed before publication")
    token = uuid.uuid4().hex
    temporary = destination.parent / (".pcbmesh-" + token + ".tmp")
    manifest = _register(job_directory, token, temporary, destination, mesh_sha, expected_input_sha256)
    created = False
    try:
        with temporary.open("xb") as target:
            created = True
            with source.open("rb") as model:
                shutil.copyfileobj(model, target)
                target.flush()
                os.fsync(target.fileno())
        if sha256(temporary) != mesh_sha or sha256(source) != mesh_sha:
            raise ValueError("Accepted mesh changed while publishing")
        if cancelled():
            raise InterruptedError("Cancelled before mesh commit")
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"Refusing to overwrite existing output: {destination}")
        if os.name == "nt":
            os.rename(temporary, destination)
        else:
            os.link(temporary, destination)
        return mesh_sha
    finally:
        temporary_removed = not created
        if created:
            try:
                temporary.unlink(missing_ok=True)
                temporary_removed = True
            except OSError:
                pass
        if manifest is not None and temporary_removed:
            with suppress(OSError):
                manifest.unlink(missing_ok=True)
