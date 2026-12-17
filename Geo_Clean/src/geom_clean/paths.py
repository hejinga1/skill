from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable


def fingerprint(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_copy(source: Path, destination: Path, overwrite: bool = True) -> None:
    if destination.is_symlink():
        raise ValueError(f"Output must not be a symbolic link: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() == destination.resolve():
        return
    if not overwrite and (destination.exists() or destination.is_symlink()):
        raise FileExistsError(destination)
    import uuid
    temporary = destination.parent / (".geom-clean-" + uuid.uuid4().hex + ".tmp")
    try:
        with source.open("rb") as src, temporary.open("xb") as dst:
            shutil.copyfileobj(src, dst)
            dst.flush()
            os.fsync(dst.fileno())
        if overwrite:
            os.replace(temporary, destination)
        else:
            # A hard link publishes the completed file atomically and fails if
            # another process created the destination first.
            os.link(temporary, destination)
            temporary.unlink()
    finally:
        temporary.unlink(missing_ok=True)


@dataclass
class WorkContext:
    source: Path
    work_dir: Path
    final_path: Path
    output_path: Path
    source_sha256: str
    current: Path | None = None
    owned: set[Path] = field(default_factory=set)
    preserved: set[Path] = field(default_factory=set)
    in_place_hm: bool = False
    in_place_committed: bool = False
    published: bool = False

    @staticmethod
    def _available_output_path(source: Path, parent: Path) -> Path:
        index = 1 if source.suffix.lower() == ".hm" else 0
        while True:
            name = f"{source.stem}-{index:02d}.hm" if index else f"{source.stem}.hm"
            candidate = parent / name
            if not candidate.exists() and not candidate.is_symlink():
                return candidate
            index += 1

    @classmethod
    def create(cls, raw: str | Path, now: datetime | None = None, output_root: str | Path | None = None,
               in_place_hm: bool = False, work_root: str | Path | None = None) -> "WorkContext":
        raw_path = Path(raw).expanduser()
        if in_place_hm and raw_path.is_symlink():
            raise ValueError("In-place mode does not accept a symbolic link input")
        source = raw_path.resolve(strict=True)
        if not source.is_file() or source.suffix.lower() not in {".stp", ".step", ".hm"} or not source.stat().st_size:
            raise ValueError("Input must be a nonempty .stp/.step/.hm file")
        if in_place_hm and source.suffix.lower() != ".hm":
            raise ValueError("In-place mode only accepts .hm input; STEP files must be saved as a new HM")
        if in_place_hm and output_root:
            raise ValueError("In-place mode cannot be combined with an alternate output root")
        sha = fingerprint(source)
        parent = Path(output_root).expanduser().resolve() if output_root else source.parent
        if not parent.is_dir():
            raise ValueError("Output directory must already exist")
        output_path = source if in_place_hm else cls._available_output_path(source, parent)
        temporary_root = Path(work_root).expanduser().resolve() if work_root else Path(tempfile.gettempdir()) / "geom-clean"
        temporary_root.mkdir(parents=True, exist_ok=True)
        work_dir = Path(tempfile.mkdtemp(prefix="task_", dir=temporary_root))
        final_path = work_dir / (source.stem + ".hm")
        return cls(source, work_dir, final_path, output_path, sha, in_place_hm=in_place_hm)

    def path(self, name: str) -> Path:
        path = self.work_dir / name
        if path.parent != self.work_dir or path == self.source:
            raise ValueError("Invalid workspace artifact name")
        self.owned.add(path)
        return path

    def accept(self, path: str | Path) -> None:
        path = Path(path).absolute()
        if path.is_symlink() or path.suffix.lower() != ".hm" or path.parent != self.work_dir or not path.is_file() or not path.stat().st_size:
            raise ValueError("Operation did not produce a saved HM in this workspace")
        self.current = path
        self.owned.add(path)

    def preserve(self, path: str | Path) -> None:
        """Register a workspace artifact cleanup must keep (e.g. a caller-provided file)."""
        path = Path(path).absolute()
        if path.parent != self.work_dir or path == self.source:
            raise ValueError("Only workspace artifacts can be preserved")
        self.preserved.add(path)

    def finalize(self) -> None:
        if self.current:
            if not self.current.is_file() or not self.current.stat().st_size:
                raise ValueError("Last saved model is missing or empty")
            if self.final_path.is_symlink():
                raise ValueError("Final model path must not be a symbolic link")
            if self.current != self.final_path:
                os.replace(self.current, self.final_path)
            self.current = self.final_path
            self.owned.add(self.final_path)

    def publish_default(self) -> Path:
        """Publish the validated working HM directly to the selected output path."""
        if self.in_place_hm:
            raise ValueError("In-place mode uses commit_in_place()")
        if self.published:
            return self.output_path
        if not self.final_path.is_file() or not self.final_path.stat().st_size:
            raise ValueError("Final model is missing or empty")
        atomic_copy(self.final_path, self.output_path, overwrite=False)
        self.published = True
        return self.output_path

    def _remove(self, path: Path, errors: list[str]) -> None:
        try:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
        except OSError as error:
            errors.append(f"Cannot clean {path}: {error}")

    def cleanup(self, keep_final: bool = True) -> list[str]:
        """Delete generated artifacts, optionally keeping the final model.

        Default mode keeps the final HM and the last recovery HM when
        finalization failed. In-place mode calls this with ``keep_final=False``
        so a failed or cancelled run leaves no generated model behind.
        """
        errors = []
        keep = {path for path in (self.final_path, self.current) if path is not None} if keep_final else set()
        for path in sorted(self.owned):
            if path not in keep:
                self._remove(path, errors)
        if self.work_dir.is_dir():
            for path in list(self.work_dir.iterdir()):
                if path not in keep and path not in self.preserved:
                    self._remove(path, errors)
        try:
            if fingerprint(self.source) != self.source_sha256:
                errors.append("Original input content changed during execution")
        except OSError as error:
            errors.append(f"Cannot verify original input: {error}")
        try:
            if self.work_dir.is_dir() and not any(self.work_dir.iterdir()):
                self.work_dir.rmdir()
        except OSError as error:
            errors.append(f"Cannot remove empty workspace {self.work_dir}: {error}")
        return errors

    def commit_in_place(self, cancel_check: Callable[[], None] | None = None) -> tuple[str, str]:
        """Atomically replace the accepted HM only after final validation.

        The validated model is staged beside the source, the entire task
        workspace is removed, and only then is the source replaced. Any error
        before ``os.replace`` leaves the original bytes untouched. The optional
        cancellation callback is checked immediately before the replace as well
        as during staging and cleanup.
        """
        def check_cancelled() -> None:
            if cancel_check is not None:
                cancel_check()

        check_cancelled()
        if not self.in_place_hm:
            raise ValueError("WorkContext is not in in-place mode")
        if self.in_place_committed:
            raise ValueError("In-place commit already completed")
        if not self.final_path.is_file() or not self.final_path.stat().st_size:
            raise ValueError("Final model is missing or empty")
        if fingerprint(self.source) != self.source_sha256:
            raise ValueError("Original input changed before in-place commit")
        import uuid
        staged = self.source.parent / (".geom-clean-inplace-" + uuid.uuid4().hex + ".tmp")
        replaced = False
        try:
            atomic_copy(self.final_path, staged)
            shutil.copystat(self.source, staged)
            after_sha256 = fingerprint(staged)
            check_cancelled()
            errors = self.cleanup(keep_final=False)
            if errors:
                raise OSError("; ".join(errors))
            check_cancelled()
            os.replace(staged, self.source)
            replaced = True
        finally:
            if not replaced:
                staged.unlink(missing_ok=True)
        self.in_place_committed = True
        self.current = self.source
        self.final_path = self.source
        return self.source_sha256, after_sha256
