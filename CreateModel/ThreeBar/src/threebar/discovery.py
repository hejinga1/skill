"""Read-only discovery of local HyperMesh hmbatch.exe and Abaqus Explicit template."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from .catalog import bundle_path, check_bundle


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


def _environment_paths(names: tuple[str, ...]) -> list[str]:
    values: list[str] = []
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            values.append(value)
    return values


def _path_entries() -> list[str]:
    return [item for item in os.environ.get("PATH", "").split(os.pathsep) if item]


def _walk_launch_files(root: str | Path, names: set[str]):
    root_path = Path(root).expanduser()
    try:
        if root_path.is_file():
            if root_path.name.lower() in names:
                yield root_path
            return
        if not root_path.is_dir():
            return
    except OSError:
        return
    root_path = root_path.resolve()
    patterns: set[str] = set()
    for name in names:
        patterns.update({
            name, f"*/{name}", f"*/*/{name}", f"*/bin/{name}", f"*/*/bin/{name}",
            f"*/hwdesktop/hm/bin/win64/{name}", f"hwdesktop/hm/bin/win64/{name}",
            f"*/hm/bin/win64/{name}", f"hm/bin/win64/{name}",
        })
    for pattern in patterns:
        try:
            yield from root_path.glob(pattern)
        except OSError:
            continue


def _version(path: Path) -> str:
    match = re.search(r"(?<!\d)(20\d{2})(?!\d)", str(path))
    return match.group(1) if match else "unknown"


def discover_hypermesh() -> list[dict[str, Any]]:
    """Read-only search for installed hmbatch.exe executables on this machine."""
    roots = [
        r"C:\Program Files\Altair", r"C:\Program Files (x86)\Altair",
        r"D:\soft\hypermesh", r"D:\Altair", r"C:\Altair",
        r"E:\Altair", r"E:\soft\hypermesh",
    ]
    launch_names = {"hmbatch.exe"}
    candidates: dict[str, dict[str, Any]] = {}

    def add(raw: str | Path, source: str) -> None:
        path = Path(raw).expanduser()
        try:
            if path.is_file():
                path = path.resolve()
            elif path.is_dir():
                for match in _walk_launch_files(path, launch_names):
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

    for value in _environment_paths(("THREEBAR_HMBATCH_PATH", "HYPERMESH_BATCH_EXE", "HYPERMESH_HOME", "ALTAIR_HOME", "HW_ROOTDIR")):
        add(value, "environment")
    for location, display in _registry_locations(("hypermesh", "altair")):
        add(location, "registry:" + display)
    for root in roots:
        add(root, "common-root")
    for entry in _path_entries():
        for name in launch_names:
            add(Path(entry) / name, "PATH")
    return sorted(candidates.values(), key=lambda row: (row["version"], row["path"]), reverse=True)


def derive_explicit_template(hmbatch_path: str | Path | None) -> Path | None:
    """Derive <hwdesktop>/templates/feoutput/abaqus/explicit next to hmbatch.exe."""
    if not hmbatch_path:
        return None
    exe = Path(hmbatch_path).expanduser()
    try:
        exe = exe.resolve()
    except OSError:
        return None
    search_bases: list[Path] = []
    for parent in exe.parents:
        if parent.name.lower() == "hwdesktop":
            search_bases.append(parent)
            break
    if len(exe.parents) >= 4:
        search_bases.append(exe.parents[3])
    if len(exe.parents) >= 3:
        search_bases.append(exe.parents[2])
    seen: set[str] = set()
    for base in search_bases:
        key = str(base).casefold()
        if key in seen:
            continue
        seen.add(key)
        candidate = base / "templates" / "feoutput" / "abaqus" / "explicit"
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate.resolve()
        except OSError:
            continue
    return None


def _valid_nonempty_file(raw: str | Path | None) -> Path | None:
    if raw is None or not str(raw).strip():
        return None
    path = Path(raw).expanduser()
    try:
        if path.is_file() and path.stat().st_size > 0:
            return path.resolve()
    except OSError:
        return None
    return None


def resolve_runtime_paths(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resolve local hmbatch_path and template_path without running HyperMesh."""
    data = cfg or {}
    warnings: list[str] = []
    candidates = discover_hypermesh()

    cfg_hm = str(data.get("hmbatch_path") or "").strip()
    env_hm = (os.environ.get("THREEBAR_HMBATCH_PATH") or os.environ.get("HYPERMESH_BATCH_EXE") or "").strip()
    explicit_hm = cfg_hm or env_hm
    hm_path: Path | None = None
    hm_selection = "not_found"

    if explicit_hm:
        hm_path = _valid_nonempty_file(explicit_hm)
        if hm_path is not None:
            hm_selection = "configured" if cfg_hm else "environment"
        else:
            hm_selection = "invalid"
            warnings.append(f"Configured hmbatch_path is missing or empty: {explicit_hm}")
    elif len(candidates) == 1:
        hm_path = _valid_nonempty_file(candidates[0]["path"])
        hm_selection = "auto_selected" if hm_path is not None else "not_found"
    elif len(candidates) > 1:
        hm_selection = "needs_confirmation"
        paths = ", ".join(item["path"] for item in candidates)
        warnings.append(
            f"Multiple local HyperMesh installations found ({len(candidates)}); set hmbatch_path in THREEBAR_CONFIG "
            f"or pass -HmbatchPath / HYPERMESH_BATCH_EXE: {paths}"
        )
    else:
        hm_selection = "not_found"
        warnings.append("No local HyperMesh hmbatch.exe found; install HyperMesh or configure hmbatch_path / HYPERMESH_BATCH_EXE.")

    cfg_tpl = str(data.get("template_path") or "").strip()
    env_tpl = (os.environ.get("THREEBAR_TEMPLATE_PATH") or "").strip()
    explicit_tpl = cfg_tpl or env_tpl
    tpl_path: Path | None = None
    tpl_selection = "not_found"

    if explicit_tpl:
        tpl_path = _valid_nonempty_file(explicit_tpl)
        if tpl_path is not None:
            tpl_selection = "configured" if cfg_tpl else "environment"
        else:
            tpl_selection = "invalid"
            warnings.append(f"Configured template_path is missing or empty: {explicit_tpl}")
    elif hm_path is not None:
        derived = derive_explicit_template(hm_path)
        if derived is not None:
            tpl_path = derived
            tpl_selection = "auto_derived"
        else:
            tpl_selection = "not_found"
            warnings.append(
                f"Abaqus explicit template not found next to {hm_path}; configure template_path in THREEBAR_CONFIG or THREEBAR_TEMPLATE_PATH."
            )

    return {
        "hmbatch_path": str(hm_path) if hm_path else None,
        "template_path": str(tpl_path) if tpl_path else None,
        "hmbatch_configured_path": explicit_hm or None,
        "hmbatch_configured_valid": bool(explicit_hm and hm_path is not None),
        "hmbatch_selection": hm_selection,
        "template_configured_path": explicit_tpl or None,
        "template_configured_valid": bool(explicit_tpl and tpl_path is not None),
        "template_selection": tpl_selection,
        "candidates": candidates,
        "warnings": warnings,
        "ready": bool(hm_path is not None and tpl_path is not None),
    }


def runtime_info(config_path: str | Path | None = None) -> dict[str, Any]:
    """Read-only readiness inspection for ThreeBar local HyperMesh runtime."""
    from .runtime import RuntimeError3Bar, find_config_path, load_config

    warnings: list[str] = []
    cfg: dict[str, Any] = {}
    resolved_cfg_path: str | None = None
    config_error: str | None = None

    found_path, is_explicit = find_config_path(config_path)
    if found_path is not None:
        resolved_cfg_path = str(found_path)
    try:
        cfg = load_config(config_path)
    except (RuntimeError3Bar, OSError, ValueError) as exc:
        config_error = str(exc)
        warnings.append(config_error)

    resolved = resolve_runtime_paths(cfg)
    warnings.extend(resolved["warnings"])

    resources = Path(cfg.get("scripts_dir") or bundle_path()).resolve()
    bundle = check_bundle(resources)
    if not bundle["ok"]:
        warnings.append("ThreeBar script/material bundle is incomplete.")

    ready = bool(config_error is None and resolved["ready"] and bundle["ok"])
    return {
        "status": "ready" if ready else "needs_configuration",
        "success": ready,
        "config_path": resolved_cfg_path,
        "config_explicit": is_explicit,
        "hmbatch_path": resolved["hmbatch_path"],
        "template_path": resolved["template_path"],
        "bundle_ok": bool(bundle["ok"]),
        "software_discovery": {
            "hypermesh": {
                "configured_path": resolved["hmbatch_configured_path"],
                "configured_valid": resolved["hmbatch_configured_valid"],
                "candidates": resolved["candidates"],
                "selection": resolved["hmbatch_selection"],
                "policy": "explicit configuration wins; only a single discovered candidate is auto-selected",
            },
            "abaqus_explicit_template": {
                "configured_path": resolved["template_configured_path"],
                "configured_valid": resolved["template_configured_valid"],
                "resolved_path": resolved["template_path"],
                "selection": resolved["template_selection"],
            },
        },
        "warnings": warnings,
        "native_execution_verified": False,
    }
