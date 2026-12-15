from __future__ import annotations

import tomllib
from pathlib import Path

from .core import runtime_root


class PluginError(ValueError):
    pass


def plugins_dir() -> Path:
    import os
    return Path(os.environ.get("CAE_TOOLKIT_PLUGINS_DIR", runtime_root() / "plugins"))


def discover_plugins(root: Path | None = None) -> list[dict]:
    root = root or plugins_dir()
    if not root.is_dir():
        return []
    plugins = []
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        manifest = directory / "plugin.toml"
        if not manifest.is_file():
            raise PluginError(f"Missing plugin.toml in {directory}")
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise PluginError(f"Cannot read {manifest}: {exc}") from exc
        entry = data.get("entry", "main.py")
        if not isinstance(entry, str) or not (directory / entry).is_file():
            raise PluginError(f"Invalid entry for plugin {directory.name}: {entry!r}")
        plugins.append({"id": data.get("id", directory.name), "version": str(data.get("version", "0.1.0")),
                        "entry": entry, "path": directory, "manifest": data})
    ids = [p["id"] for p in plugins]
    if len(ids) != len(set(ids)):
        raise PluginError("Duplicate plugin ids")
    return plugins


def run_plugin(plugin_id: str, arguments: list[str]) -> int:
    """Run a registered Python entry point without a shell."""
    import subprocess
    import sys
    matches = [p for p in discover_plugins() if p["id"] == plugin_id]
    if not matches:
        raise PluginError(f"Unknown plugin: {plugin_id}")
    plugin = matches[0]
    return subprocess.call([sys.executable, str(plugin["path"] / plugin["entry"]), *arguments], check=False)
