from __future__ import annotations

import os
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

from .util import short_path
from .software_discovery import auto_path, discover_hypermesh, discover_simlab


class ConfigurationError(ValueError):
    code = "NEEDS_CONFIGURATION"


def default_home():
    explicit = os.environ.get("SCREWMESH_HOME")
    if explicit:
        return Path(explicit).expanduser().resolve()
    project = Path(__file__).resolve().parents[2]
    return project if (project / "pyproject.toml").is_file() else Path.home() / ".screwmesh"


def resolve_path(value, base):
    if not value:
        return ""
    path = Path(os.path.expandvars(value)).expanduser()
    return str((path if path.is_absolute() else base / path).resolve())


@dataclass(frozen=True)
class Config:
    home: str
    config_path: str
    runtime_directory: str
    output_directory: str
    hypermesh_path: str = ""
    simlab_path: str = ""
    meshopt_script: str = ""
    inpclean_script: str = ""
    timeout_seconds: int = 1800
    lock_timeout_seconds: int = 1800

    @classmethod
    def load(cls, home=None, config_path=None):
        home = Path(home).expanduser().resolve() if home else default_home()
        path = Path(config_path or os.environ.get("SCREWMESH_CONFIG") or home / "config.toml").expanduser().resolve()
        data = tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        software = data.get("software", {})
        storage = data.get("storage", {})
        execution = data.get("execution", {})
        def duration(key):
            value = execution.get(key, 1800)
            if type(value) is not int or not 1 <= value <= 86400:
                raise ConfigurationError(f"execution.{key} must be an integer in 1..86400")
            return value
        hypermesh = os.environ.get("SCREWMESH_HYPERMESH_PATH") or software.get("hypermesh_path", "")
        simlab = os.environ.get("SCREWMESH_SIMLAB_PATH") or software.get("simlab_path", "")
        if not hypermesh:
            hypermesh = auto_path(discover_hypermesh())
        if not simlab:
            simlab = auto_path(discover_simlab())
        return cls(str(home), str(path),
                   resolve_path(os.environ.get("SCREWMESH_RUNTIME") or storage.get("runtime_directory") or str(home / ".runtime"), path.parent),
                   resolve_path(os.environ.get("SCREWMESH_OUTPUTS") or storage.get("output_directory") or str(home / "outputs"), path.parent),
                   resolve_path(hypermesh, path.parent),
                   resolve_path(simlab, path.parent),
                   resolve_path(os.environ.get("SCREWMESH_MESHOPT_SCRIPT") or software.get("meshopt_script", ""), path.parent),
                   resolve_path(os.environ.get("SCREWMESH_INPCLEAN_SCRIPT") or software.get("inpclean_script", ""), path.parent),
                   duration("timeout_seconds"), duration("lock_timeout_seconds"))

    def dump(self):
        return asdict(self)

    def simlab_preflight(self):
        values = {"simlab_path": self.simlab_path, "meshopt_script": self.meshopt_script,
                  "inpclean_script": self.inpclean_script}
        labels = {"simlab_path": "SimLab -auto launcher", "meshopt_script": "compatible mesh optimization script",
                  "inpclean_script": "compatible Abaqus input cleanup script"}
        for key, value in values.items():
            if not value or not Path(value).is_file():
                raise ConfigurationError(f"structure_tet requires software.{key}: a {labels[key]}")
        if os.name != "nt":
            raise ConfigurationError("SimLab structure_tet execution requires Windows")
        return self

    def preflight(self, override=None):
        path = resolve_path(override, Path(self.config_path).parent) if override else self.hypermesh_path
        if not path:
            raise ConfigurationError(f"Configure software.hypermesh_path in {self.config_path}, SCREWMESH_HYPERMESH_PATH, or --hypermesh-path")
        exe = Path(path)
        if not exe.is_file() or exe.name.lower() != "hmbatch.exe":
            raise ConfigurationError("HyperMesh hmbatch.exe launch file is missing or invalid")
        if os.name != "nt":
            raise ConfigurationError("Native execution requires Windows HyperMesh; API/CLI/MCP are harness-independent")
        if not str(short_path(self.runtime_directory)).isascii():
            raise ConfigurationError("HM 2020 requires an ASCII runtime path or a usable 8.3 alias")
        return Config(**{**self.dump(), "hypermesh_path": str(exe)})
