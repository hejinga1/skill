from __future__ import annotations

import os
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from .util import short_path
from .software_discovery import auto_path, discover_hypermesh, discover_simlab


class ConfigurationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def default_home() -> Path:
    if os.environ.get("TET_MESH_OPT_HOME"):
        return Path(os.environ["TET_MESH_OPT_HOME"]).expanduser().resolve()
    project = Path(__file__).resolve().parents[2]
    if (project / "pyproject.toml").is_file():
        return project
    return Path.home() / ".tet-mesh-opt"


def resolve_path(value: str, base: Path) -> str:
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
    timeout_seconds: int = 18000
    simlab_timeout_seconds: int = 3600
    lock_timeout_seconds: int = 18000
    cancel_grace_seconds: int = 110

    @classmethod
    def load(cls, home: str | Path | None = None, config_path: str | Path | None = None):
        base = Path(home).expanduser().resolve() if home else default_home()
        path = Path(config_path or os.environ.get("TET_MESH_OPT_CONFIG") or base / "config.toml").expanduser().resolve()
        data = tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        software, storage, execution = (data.get(section, {}) for section in ("software", "storage", "execution"))
        def setting(name, default):
            value = execution.get(name, default)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ConfigurationError("INVALID_CONFIGURATION", f"execution.{name} 必须为正整数")
            return value
        hypermesh = os.environ.get("TET_MESH_OPT_HYPERMESH_PATH") or software.get("hypermesh_path", "")
        simlab = os.environ.get("TET_MESH_OPT_SIMLAB_PATH") or software.get("simlab_path", "")
        if not hypermesh:
            hypermesh = auto_path(discover_hypermesh())
        if not simlab:
            simlab = auto_path(discover_simlab())
        return cls(str(base), str(path),
            resolve_path(os.environ.get("TET_MESH_OPT_RUNTIME") or storage.get("runtime_directory") or str(base / ".runtime"), path.parent),
            resolve_path(os.environ.get("TET_MESH_OPT_OUTPUTS") or storage.get("output_directory") or str(base / "outputs"), path.parent),
            resolve_path(hypermesh, path.parent),
            resolve_path(simlab, path.parent),
            **{name: setting(name, default) for name, default in (
                ("timeout_seconds", 18000), ("simlab_timeout_seconds", 3600),
                ("lock_timeout_seconds", 18000), ("cancel_grace_seconds", 110))})

    def dump(self) -> dict:
        return asdict(self)

    def software(self, name: str, override: str | None = None) -> Path:
        value = resolve_path(override, Path(self.config_path).parent) if override else getattr(self, name)
        prefix = "SIMLAB" if name == "simlab_path" else "HYPERMESH"
        if not value:
            raise ConfigurationError(f"{prefix}_PATH_NOT_CONFIGURED",
                f"尚未配置 {'SimLab' if prefix == 'SIMLAB' else 'HyperMesh'} 启动路径。"
                f"请设置 {self.config_path} 的 software.{name}，或传入 {name} / --{name.replace('_', '-')}。"
                "首次使用及迁移设备后需重新配置本机软件路径。")
        path = Path(value)
        suffixes = {".bat", ".exe"} if name == "simlab_path" else {".exe"}
        if not path.is_file() or path.suffix.lower() not in suffixes:
            raise ConfigurationError(f"{prefix}_PATH_INVALID", f"启动文件不存在或类型不支持：{path}")
        if prefix == "HYPERMESH" and path.name.lower() != "hmbatch.exe":
            raise ConfigurationError("HEADLESS_HYPERMESH_REQUIRED", "TetMesh 禁止 GUI 启动器；请配置 hmbatch.exe")
        if os.name != "nt":
            raise ConfigurationError("UNSUPPORTED_NATIVE_PLATFORM", "当前 CAE 后端需要 Windows；MCP/API/CLI 接口与 harness 无关。")
        if prefix == "SIMLAB":
            try:
                str(short_path(path)).encode("gbk")
            except UnicodeEncodeError as exc:
                raise ConfigurationError("SIMLAB_PATH_ENCODING", "当前 SimLab 批处理启动器要求路径可用 Windows CP936 表示。") from exc
        return path

    def preflight(self, simlab: bool, overrides: dict) -> dict:
        result = {"hypermesh_path": str(self.software("hypermesh_path", overrides.get("hypermesh_path")))}
        if simlab:
            result["simlab_path"] = str(self.software("simlab_path", overrides.get("simlab_path")))
        # HM 2020's startup Tcl reader uses the Windows system code page.
        if not str(short_path(self.runtime_directory)).isascii():
            raise ConfigurationError("NATIVE_RUNTIME_PATH_ENCODING",
                "HyperMesh 2020 工作目录请使用 ASCII 路径；设置 storage.runtime_directory 或 TET_MESH_OPT_RUNTIME。模型源文件可使用中文路径。")
        return result
