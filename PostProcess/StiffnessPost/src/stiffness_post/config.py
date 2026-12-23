"""Explicit local runtime configuration; no Abaqus/Office processes on import."""
from dataclasses import asdict, dataclass
import os
from pathlib import Path
import tomllib

from .software_discovery import auto_path, discover_abaqus


@dataclass(frozen=True)
class Config:
    config_path: str
    runtime_directory: str
    abaqus_executable: str = ""
    timeout_seconds: int = 7200
    report_timeout_seconds: int = 600
    report_backend: str = "office"
    node_executable: str = ""
    node_modules: str = ""

    @classmethod
    def load(cls, path=None):
        path = Path(path or os.environ.get("STIFFNESS_POST_CONFIG") or Path.home() / ".stiffnesspost/config.toml").expanduser().resolve()
        data = tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        def resolve(value):
            if not value:
                return ""
            location = Path(value).expanduser()
            return str((location if location.is_absolute() else path.parent / location).resolve())
        execution = data.get("execution", {})
        for key in ("timeout_seconds", "report_timeout_seconds"):
            if type(execution.get(key, 7200 if key == "timeout_seconds" else 600)) is not int or execution.get(key, 1) <= 0:
                raise ValueError("Timeouts must be positive integers")
        report = data.get("report", {})
        backend = report.get("backend", "office")
        if backend not in {"office", "node"}:
            raise ValueError("Report backend must be office or node")
        abaqus_raw = (
            os.environ.get("STIFFNESS_POST_ABAQUS_EXECUTABLE", "").strip()
            or os.environ.get("ABAQUS_EXECUTABLE", "").strip()
            or str(data.get("software", {}).get("abaqus_executable", "")).strip()
        )
        if not abaqus_raw:
            abaqus_raw = auto_path(discover_abaqus())
        return cls(str(path), resolve(data.get("storage", {}).get("runtime_directory") or str(Path.home() / ".stiffnesspost/runtime")),
                   resolve(abaqus_raw), execution.get("timeout_seconds", 7200),
                   execution.get("report_timeout_seconds", 600), backend, resolve(report.get("node_executable", "")), resolve(report.get("node_modules", "")))

    def dump(self):
        return asdict(self)

    def native_ready(self):
        if not self.abaqus_executable or not Path(self.abaqus_executable).is_file():
            raise ValueError("Configure the actual Abaqus/SMALauncher executable before native inspection/analysis")
        if os.name == "nt" and Path(self.abaqus_executable).suffix.lower() != ".exe":
            raise ValueError("On Windows configure SMALauncher.exe, not a shell command or batch file")
