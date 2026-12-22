from __future__ import annotations

import os
from importlib.resources import files as package_files
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from .software_discovery import auto_path, discover_hypermesh, software_report


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def default_data_root() -> Path:
    if (PROJECT_ROOT/'pyproject.toml').is_file() and (PROJECT_ROOT/'src/geom_clean').is_dir():
        return PROJECT_ROOT
    return Path.home()/'.geom-clean'


DEFAULT_RULES = [
    {"rule": "prefix", "pattern": r"^(?P<base>04_PANDORA_MID_COVER_(?:MET|PLA)_).*$"},
    {"rule": "alpha_suffix", "pattern": r"^(?P<base>[^\d]*?[^\W\d_])[_\-\s.]*\d+(?:[_\-\s.]*\d+)*$"},
    {"rule": "body_suffix", "pattern": r"^(?P<base>.+?)(?P<path>(?:_+[0-9]+)*)_body(?P<body>[0-9]+)(?:\.(?P<copy>[0-9]+))?$"},
    {"rule": "copy_suffix", "pattern": r"^(?P<base>.+)\.(?P<copy>[0-9]+)$"},
    {"rule": "trailing_number", "pattern": r"^(?P<prefix>.*[^0-9])(?P<suffix>[0-9]+)$"},
]


class GeometryChecks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    detect_free_edges: Literal[True] = True
    classify_free_edges: Literal[True] = True


class RepairPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delete_duplicate_surfaces: bool = True
    delete_isolated_surfaces: bool = True
    patch_gap_line_groups: bool = True
    patch_method: Literal["surfacecreateruled_selfstitch", "surfacesplineonlinesloop_67"] = "surfacecreateruled_selfstitch"
    stitch_tolerance: PositiveFloat = Field(default=0.01, allow_inf_nan=False)
    create_solids: Literal["auto", "skip"] = "auto"


class FileRetention(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keep_final_hm_only: Literal[True] = True
    cleanup_on_success: Literal[True] = True
    cleanup_on_failure: Literal[True] = True
    cleanup_on_cancel: Literal[True] = True
    error_output: Literal["return_only"] = "return_only"


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    backend: Literal["hypermesh"] = "hypermesh"
    model_units: Literal["auto", "unknown", "mm", "cm", "m", "um"] = "auto"
    target_components: Literal["all"] = "all"
    component_policy: Literal["name_prefix"] = "name_prefix"
    merge_requires_assembly: bool = True
    hmbatch_path: str = ""
    staging_dir: str = ""
    timeout_seconds: PositiveInt = 180
    lock_timeout_seconds: PositiveInt = 180
    native_retries: int = Field(default=2, ge=0, le=5)
    max_iterations: PositiveInt = 3
    geometry_precision: PositiveFloat = Field(default=1e-6, allow_inf_nan=False)
    part_intent: Literal["auto", "solid", "sheet", "wire"] = "auto"
    sheet_component_patterns: list[str] = Field(default_factory=list)
    solid_component_patterns: list[str] = Field(default_factory=list)
    component_name_rules: list[dict[str, str]] = Field(default_factory=lambda: [dict(r) for r in DEFAULT_RULES])
    geometry_check: GeometryChecks = Field(default_factory=GeometryChecks)
    repair_policy: RepairPolicy = Field(default_factory=RepairPolicy)
    file_retention: FileRetention = Field(default_factory=FileRetention)
    project_root: Path = Field(default_factory=default_data_root, exclude=True)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        if os.environ.get('GEOM_CLEAN_ROOT'):
            root = Path(os.environ['GEOM_CLEAN_ROOT']).expanduser().resolve()
        elif path:
            root = Path(path).expanduser().resolve().parent
        else:
            root = default_data_root()
        files = [Path(path).expanduser().resolve()] if path else [root / "config/config.example.yaml", root / "config/config.local.yaml"]
        values = yaml.safe_load(package_files('geom_clean').joinpath('resources/config.example.yaml').read_text(encoding='utf-8'))
        def merge(base, extra):
            for key, value in extra.items():
                if isinstance(value, dict) and isinstance(base.get(key), dict):
                    merge(base[key], value)
                else:
                    base[key] = value
        for file in files:
            if file.is_file():
                data = yaml.safe_load(file.read_text(encoding="utf-8-sig")) or {}
                if not isinstance(data, dict):
                    raise ValueError(f"Configuration must be a mapping: {file}")
                merge(values, data)
            elif path:
                raise FileNotFoundError(file)
        values["project_root"] = root
        result = cls.model_validate(values)
        import re
        if not result.component_name_rules or len({r["rule"] for r in result.component_name_rules}) != len(result.component_name_rules):
            raise ValueError("Name rules must be nonempty and unique")
        for rule in result.component_name_rules:
            if rule["rule"] not in {"prefix", "alpha_suffix", "body_suffix", "copy_suffix", "trailing_number"}:
                raise ValueError("Unknown component name rule")
            regex = re.compile(rule["pattern"])
            required = {"prefix", "suffix"} if rule["rule"] == "trailing_number" else {"base"}
            if not required <= regex.groupindex.keys():
                raise ValueError(f"Name rule requires captures: {sorted(required)}")
        return result

    def executable(self) -> Path:
        value = os.environ.get("HYPERMESH_BATCH_EXE", "").strip() or self.hmbatch_path.strip()
        if value:
            path = Path(value).expanduser()
            if not path.is_absolute():
                path = self.project_root / path
            path = path.resolve()
            if not path.is_file():
                raise FileNotFoundError(f"HyperMesh batch executable not found: {path}")
            return path
        candidates = discover_hypermesh()
        if len(candidates) == 1:
            path = Path(candidates[0]["path"]).resolve()
            if path.is_file():
                return path
        if len(candidates) > 1:
            listed = ", ".join(item["path"] for item in candidates)
            raise ValueError(
                f"Multiple local HyperMesh installations found ({len(candidates)}); "
                f"configure hmbatch_path or HYPERMESH_BATCH_EXE: {listed}"
            )
        raise ValueError("Configure hmbatch_path or HYPERMESH_BATCH_EXE")

    def runtime_info(self) -> dict:
        candidates = discover_hypermesh()
        explicit = os.environ.get("HYPERMESH_BATCH_EXE", "").strip() or self.hmbatch_path.strip()
        configured = ""
        if explicit:
            path = Path(explicit).expanduser()
            if not path.is_absolute():
                path = self.project_root / path
            configured = str(path.resolve())
        report = software_report(configured, candidates)
        resolved = ""
        if report["configured_valid"]:
            resolved = report["configured_path"]
        elif report["selection"] == "auto_selected":
            resolved = auto_path(candidates)
        ready = bool(resolved and Path(resolved).is_file())
        warnings = []
        if not ready:
            if report["selection"] == "needs_confirmation":
                warnings.append("Multiple local HyperMesh installations found; set HYPERMESH_BATCH_EXE or hmbatch_path.")
            elif configured:
                warnings.append(f"Configured HyperMesh hmbatch.exe is missing or invalid: {configured}")
            else:
                warnings.append("Configure local HyperMesh hmbatch.exe via HYPERMESH_BATCH_EXE or config/config.local.yaml.")
        return {
            "status": "ready" if ready else "needs_configuration",
            "success": ready,
            "hmbatch_path": resolved or None,
            "software_discovery": {"hypermesh": report},
            "warnings": warnings,
            "native_execution_verified": False,
        }

    def scratch_root(self) -> Path:
        root = Path(self.staging_dir).expanduser() if self.staging_dir else self.project_root / ".runtime"
        if not root.is_absolute():
            root = self.project_root / root
        root = root.resolve()
        if not str(root).isascii():
            import tempfile
            fallback = Path(tempfile.gettempdir()) / "geom-clean"
            if not str(fallback).isascii():
                raise ValueError("HyperMesh 2020 requires an ASCII staging_dir")
            root = fallback
        root.mkdir(parents=True, exist_ok=True)
        return root
