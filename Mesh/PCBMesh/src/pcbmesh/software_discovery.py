"""Read-only discovery of installed HyperMesh and SimLab launch files."""
from __future__ import annotations

import os
import re
from pathlib import Path


def _registry_locations(keywords):
    if os.name != "nt":
        return []
    import winreg

    found = []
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


def _environment_paths(names):
    values = []
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            values.append(value)
    return values


def _path_entries():
    return [item for item in os.environ.get("PATH", "").split(os.pathsep) if item]


def _walk_launch_files(root, names, max_depth=7):
    root = Path(root).expanduser()
    try:
        if root.is_file():
            if root.name.lower() in names:
                yield root
            return
        if not root.is_dir():
            return
    except OSError:
        return
    root = root.resolve()
    patterns = set()
    for name in names:
        patterns.update({
            name, f"*/{name}", f"*/*/{name}", f"*/bin/{name}", f"*/*/bin/{name}",
            f"*/hwdesktop/hm/bin/win64/{name}", f"hwdesktop/hm/bin/win64/{name}",
            f"*/hm/bin/win64/{name}", f"hm/bin/win64/{name}",
        })
    for pattern in patterns:
        try:
            yield from root.glob(pattern)
        except OSError:
            continue


def _version(path):
    match = re.search(r"(?<!\d)(20\d{2})(?!\d)", str(path))
    return match.group(1) if match else "unknown"


def _collect(env_names, registry_keywords, common_roots, launch_names):
    candidates = {}

    def add(path, source):
        path = Path(path).expanduser()
        try:
            if path.is_file():
                path = path.resolve()
            elif path.is_dir():
                matches = list(_walk_launch_files(path, launch_names))
                for match in matches:
                    add(match, source)
                return
            else:
                return
        except OSError:
            return
        if path.name.lower() not in launch_names:
            return
        key = str(path).casefold()
        row = candidates.setdefault(key, {
            "path": str(path), "name": path.name, "version": _version(path),
            "sources": [], "exists": True,
        })
        if source not in row["sources"]:
            row["sources"].append(source)

    for value in _environment_paths(env_names):
        add(value, "environment")
    for location, display in _registry_locations(registry_keywords):
        add(location, "registry:" + display)
    for root in common_roots:
        add(root, "common-root")
    for entry in _path_entries():
        for name in launch_names:
            add(Path(entry) / name, "PATH")
    return sorted(candidates.values(), key=lambda row: (row["version"], row["path"]), reverse=True)


def discover_hypermesh():
    roots = [
        r"C:\Program Files\Altair", r"C:\Program Files (x86)\Altair",
        r"D:\soft\hypermesh", r"D:\Altair", r"C:\Altair",
    ]
    return _collect(
        ("HYPERMESH_HOME", "ALTAIR_HOME", "HW_ROOTDIR", "HYPERMESH_BATCH_EXE"),
        ("hypermesh", "altair"), roots, {"hmbatch.exe"},
    )


def discover_simlab():
    roots = [
        r"C:\Program Files\SimLab", r"C:\Program Files (x86)\SimLab",
        r"D:\soft\simlab", r"D:\SimLab", r"C:\SimLab",
    ]
    return _collect(
        ("SIMLAB_HOME", "SIMLAB_PATH", "SIMLAB_LAUNCHER"),
        ("simlab",), roots, {"simlab.bat", "simlab.exe"},
    )


def auto_path(candidates):
    return candidates[0]["path"] if len(candidates) == 1 else ""


def software_report(configured_path, candidates, kind):
    configured = Path(configured_path) if configured_path else None
    valid = bool(configured and configured.is_file())
    if valid and kind == "hypermesh":
        valid = configured.name.lower() == "hmbatch.exe"
    if valid and kind == "simlab":
        valid = configured.suffix.lower() in {".bat", ".exe"}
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
