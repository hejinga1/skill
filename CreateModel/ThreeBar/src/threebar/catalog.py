"""Portable, fail-closed metadata for the 3Bar project. No native execution."""
from __future__ import annotations

import os
from hashlib import sha256
from pathlib import Path
from typing import Any


SCRIPT_FILES = (
    "3bar.tcl", "3bar_step1.tcl", "3bar_batch.tcl", "mat_pro.tcl",
    "TieManage.tcl", "PresetComponentCleanup.tcl", "mesh/NewTetmesh.tcl",
    "mesh/fpcmesh.tcl", "mesh/envelope.tcl", "Mat/MaterialMapping.csv",
)


def bundle_path() -> Path:
    override = os.environ.get("THREEBAR_BUNDLE")
    if override:
        return Path(override).expanduser().resolve()
    # The script/material bundle ships inside this package (threebar/assets/3Bar)
    # so wheels stay self-contained; THREEBAR_BUNDLE or scripts_dir can override.
    return Path(__file__).resolve().parent / "assets" / "3Bar"


def describe() -> dict[str, Any]:
    return {
        "name": "3bar-planner",
        "execution_enabled": False,
        "model_processing_status": "not_run",
        "runtime_actions": [],
        "blocked_actions": ["inspect", "import_step", "build_case", "export_inp", "run_mesh", "apply_materials"],
        "pipeline": ["component_review", "external_mesh_validation", "rod_creation", "rod_meshing", "materials", "connections", "case", "checks", "export"],
        "phase_details": {
            "component_review": "Identify source components and confirm metal/plastic membership; candidate names are not authorization.",
            "external_mesh_validation": "Require upstream meshes for all participating non-rod components; ThreeBar does not mesh them.",
            "rod_creation": "Create LoadRod and two SupportRod bodies parametrically in HyperMesh.",
            "rod_meshing": "Mesh only the three rods with HyperMesh solidmap as C3D8R.",
            "materials": "Bind material and property and element types; disabled in this package.",
            "connections": "Tie, cohesive and contact creation; disabled in this package.",
            "case": "Create rods, supports, loading and FRONT/BACK cases; disabled in this package.",
            "checks": "Verify mesh/material/connections/rods/loads/output/template in HyperMesh; disabled in this package.",
            "export": "Export Abaqus Explicit FRONT/BACK INP; disabled in this package.",
        },
        "warning": "The legacy build_case validates upstream non-rod meshes, creates and meshes only the three rods, then updates materials, connections and case writes; do not invoke it to skip phases.",
    }


def _hash_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_bundle(root: str | Path | None = None) -> dict[str, Any]:
    base = Path(root) if root is not None else bundle_path()
    entries: dict[str, dict] = {}
    for relative in SCRIPT_FILES:
        path = base / relative
        if path.is_file() and not path.is_symlink():
            entries[relative] = {"status": "present", "sha256": _hash_file(path)}
        else:
            entries[relative] = {"status": "missing", "sha256": None}
    matdir = base / "Mat" / "ExplicitMat"
    materials = sorted(p for p in matdir.glob("*.inp") if p.is_file() and not p.is_symlink()) if matdir.is_dir() else []
    all_present = all(row["status"] == "present" for row in entries.values()) and bool(materials)
    return {"bundle": str(base), "ok": all_present, "script_count": len(SCRIPT_FILES),
            "files": entries, "material_file_count": len(materials),
            "materials": {p.name: _hash_file(p) for p in materials},
            "requires_local_configuration": True, "model_processing_status": "not_run",
            "local_dependencies": ["HyperMesh/hmbatch and license", "Abaqus Explicit export template",
                                   "Local Python >=3.11 for CLI/MCP (not for Tcl)", "Potential Abaqus launcher only if explicitly authorized later"]}


def plan(input_path: str, metal_component: str, plastic_component: str) -> dict[str, Any]:
    """Metadata only: does not parse or execute a model or batch script."""
    source = Path(input_path).expanduser().resolve(strict=True)
    if not source.is_file() or source.suffix.lower() not in {".hm", ".step", ".stp"} or source.stat().st_size == 0:
        raise ValueError("input_path must be a nonempty STEP or HM file")
    metal, plastic = metal_component.strip(), plastic_component.strip()
    if not metal or not plastic or metal.casefold() == plastic.casefold():
        raise ValueError("metal_component and plastic_component must be distinct nonempty names")
    if any("\n" in item or "\r" in item or "\x00" in item for item in (metal, plastic)):
        raise ValueError("component names must be single-line")
    return {"input_path": str(source), "metal_component": metal, "plastic_component": plastic,
            "input_sha256": _hash_file(source), "components_are_verified": False,
            "model_processing_status": "not_run", "execution_enabled": False,
            "next_step": "Review source components in a separately approved native environment; this project does not run HyperMesh."}
