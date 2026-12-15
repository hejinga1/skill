from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

# Opaque, server-minted identity. Deliberately narrow: no path separators, no
# whitespace, no leading dot — an identity is never a path fragment.
CALLER_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")

INPUT_SUFFIXES = {".stp", ".step", ".hm"}
MODEL_SUFFIX = ".hm"
AUDIT_DIRECTORY = "audit"
AUDIT_FILE = "operations.jsonl"
AUDIT_MESSAGE_LIMIT = 200


class CallerError(RuntimeError):
    """A request without a verified caller, or one reaching outside its workspace."""


@dataclass(frozen=True)
class Caller:
    """One verified caller and the only directory tree it may read or write.

    The identity is injected at process start by the platform backend (CLI
    argument or environment). It is never taken from tool arguments, because a
    model can write anything into an argument.
    """

    caller_id: str
    workspace_root: Path

    @classmethod
    def create(cls, caller_id: str, workspace_root: str | Path) -> "Caller":
        if not isinstance(caller_id, str) or not CALLER_ID_PATTERN.match(caller_id):
            raise CallerError(f"Caller identity is missing or malformed: {caller_id!r}")
        root = Path(workspace_root).expanduser()
        if not root.is_absolute():
            raise CallerError("Caller workspace must be an absolute directory")
        root = root.resolve()
        if not root.is_dir():
            raise CallerError(f"Caller workspace is not a directory: {root}")
        return cls(caller_id, root)

    def _inside(self, raw: str, suffixes: set[str] | None, must_exist: bool) -> Path:
        if not isinstance(raw, str) or not raw.strip():
            raise CallerError("A path is required")
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            raise CallerError(f"Only absolute paths inside the caller workspace are accepted: {raw}")
        # resolve() follows symlinks, so a link inside the workspace that points
        # outside resolves outside and is refused here.
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self.workspace_root)
        except ValueError:
            raise CallerError(f"Path is outside the caller workspace: {raw}") from None
        if suffixes is not None and resolved.suffix.lower() not in suffixes:
            raise CallerError(f"Unsupported file type for this operation: {resolved.suffix.lower() or raw}")
        if must_exist:
            if not resolved.is_file():
                raise CallerError(f"Model file does not exist: {raw}")
            if not resolved.stat().st_size:
                raise CallerError(f"Model file is empty: {raw}")
        return resolved

    def resolve_input(self, raw: str) -> Path:
        """An existing .stp/.step/.hm input inside this workspace."""
        return self._inside(raw, INPUT_SUFFIXES, must_exist=True)

    def resolve_model(self, raw: str) -> Path:
        """An existing .hm model inside this workspace."""
        return self._inside(raw, {MODEL_SUFFIX}, must_exist=True)

    def resolve_output(self, raw: str, not_equal_to: Path | None = None) -> Path:
        """A new .hm output inside this workspace; never a symlink or existing file."""
        candidate = Path(raw).expanduser()
        resolved = self._inside(raw, {MODEL_SUFFIX}, must_exist=False)
        if candidate.is_symlink():
            raise CallerError(f"output_path must not be a symbolic link: {raw}")
        parent = resolved.parent
        try:
            parent.relative_to(self.workspace_root)
        except ValueError:
            raise CallerError(f"Output directory is outside the caller workspace: {raw}") from None
        if not_equal_to is not None and resolved == not_equal_to:
            raise CallerError("output_path must not overwrite the checked input model")
        if resolved.exists():
            raise CallerError(f"Output path already exists: {raw}")
        parent.mkdir(parents=True, exist_ok=True)
        return resolved

    def relative(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.workspace_root))
        except ValueError:
            return "<outside-workspace>"

    def record(self, record: dict) -> None:
        """Append one bounded audit record; auditing never fails an operation."""
        entry = {"ts": datetime.now(timezone.utc).isoformat(), "caller_id": self.caller_id}
        error = record.get("error")
        if isinstance(error, dict):
            message = str(error.get("message", ""))[:AUDIT_MESSAGE_LIMIT]
            error = {"stage": str(error.get("stage", ""))[:64], "message": message}
        entry.update({
            "operation": str(record.get("operation", ""))[:64],
            "status": str(record.get("status", ""))[:32],
            "input": str(record.get("input", ""))[:512],
            "output": str(record.get("output", ""))[:512],
            "model_sha256": str(record.get("model_sha256", ""))[:64],
            "duration_ms": record.get("duration_ms"),
            **({"error": error} if error else {}),
        })
        try:
            directory = self.workspace_root / AUDIT_DIRECTORY
            directory.mkdir(parents=True, exist_ok=True)
            with (directory / AUDIT_FILE).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            # An unwritable audit trail must not silently pass as written, but it
            # also must not corrupt the operation result the caller receives.
            pass
