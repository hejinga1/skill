"""Read-only discovery of installed Abaqus SMALauncher.exe on this machine."""
from __future__ import annotations

import os
import re
from pathlib import Path


def _registry_locations(keywords: tuple[str, ...]) -> list[tuple[str, str]]:
    if os.name != "nt":
        return []
    import winreg

    found: list[tuple[str, str]] = []
    hives = (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER)
    subkeys = (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    )
    for hive in hives:
        for subkey in subkeys:
            try:
                with winreg.OpenKey(hive, subkey) as root:
                    for index in range(winreg.QueryInfoKey(root)[0]):
                        try:
                            name = winreg.EnumKey(root, index)
                            with winreg.OpenKey(root, name) as item:
                                display = str(winreg.QueryValueEx(item, "DisplayName")[0])
                                if not any(word in display.lower() for word in keywords):
                                    continue
                                location = ""
                                for value_name in ("InstallLocation", "DisplayIcon"):
                                    try:
                                        value = str(winreg.QueryValueEx(item, value_name)[0]).strip('"')
                                        if value:
                                            location = value
                                            break
                                    except OSError:
                                        pass
                                if location:
                                    found.append((location, display))
                        except OSError:
                            continue
            except OSError:
                continue
    return found


def _walk_smalauncher(root: str | Path):
    root_path = Path(root).expanduser()
    try:
        if root_path.is_file():
            if root_path.name.lower() == "smalauncher.exe":
                yield root_path
            return
        if not root_path.is_dir():
            return
    except OSError:
        return
    root_path = root_path.resolve()
    name = "SMALauncher.exe"
    patterns = (
        name,
        f"code/bin/{name}",
        f"win_b64/code/bin/{name}",
        f"*/win_b64/code/bin/{name}",
        f"*/*/win_b64/code/bin/{name}",
        f"*/*/*/win_b64/code/bin/{name}",
    )
    for pattern in patterns:
        try:
            yield from root_path.glob(pattern)
        except OSError:
            continue


def _version(path: Path) -> str:
    match = re.search(r"(?<!\d)(20\d{2})(?!\d)", str(path))
    return match.group(1) if match else "unknown"


def discover_abaqus() -> list[dict]:
    """Read-only discovery of local Windows Abaqus SMALauncher.exe."""
    roots = [
        r"C:\SIMULIA", r"D:\SIMULIA", r"E:\SIMULIA",
        r"C:\Program Files\Dassault Systemes\SimulationServices",
        r"D:\soft", r"E:\soft",
    ]
    candidates: dict[str, dict] = {}

    def add(raw: str | Path, source: str) -> None:
        path = Path(raw).expanduser()
        try:
            if path.is_file():
                if path.name.lower() != "smalauncher.exe":
                    return
                path = path.resolve()
            elif path.is_dir():
                for match in _walk_smalauncher(path):
                    add(match, source)
                return
            else:
                return
        except OSError:
            return
        key = str(path).casefold()
        row = candidates.setdefault(key, {
            "path": str(path), "name": path.name, "version": _version(path),
            "sources": [], "exists": True,
        })
        if source not in row["sources"]:
            row["sources"].append(source)

    for env_key in ("STIFFNESS_POST_ABAQUS_EXECUTABLE", "ABAQUS_EXECUTABLE", "SIMULIA_HOME", "ABAQUS_HOME"):
        value = os.environ.get(env_key, "").strip()
        if value:
            add(value, "environment")
    for location, display in _registry_locations(("abaqus", "simulia", "estproducts")):
        add(location, "registry:" + display)
    for root in roots:
        add(root, "common-root")
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry:
            p = Path(entry)
            add(p / "SMALauncher.exe", "PATH")
            if p.name.lower() == "commands" and p.parent.is_dir():
                add(p.parent, "PATH-parent")
    return sorted(candidates.values(), key=lambda row: (row["version"], row["path"]), reverse=True)


def auto_path(candidates: list[dict]) -> str:
    return candidates[0]["path"] if len(candidates) == 1 else ""


def software_report(configured_path: str, candidates: list[dict]) -> dict:
    configured = Path(configured_path) if configured_path else None
    valid = bool(configured and configured.is_file() and (os.name != "nt" or configured.suffix.lower() == ".exe"))
    if valid:
        selection = "configured"
    elif len(candidates) == 1:
        selection = "auto_selected"
    elif len(candidates) > 1:
        selection = "needs_confirmation"
    else:
        selection = "not_found"
    return {
        "configured_path": str(configured) if configured else None,
        "configured_valid": valid,
        "candidates": candidates,
        "selection": selection,
        "policy": "explicit configuration wins; only a single discovered candidate is auto-selected",
    }
