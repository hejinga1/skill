"""Install bundled projects into the current Python environment."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = {
    "geom-clean": ROOT.parent / "Geo_Clean",
    "tet-mesh-opt": ROOT.parent / "Mesh/TetMesh",
    "glassmesh": ROOT.parent / "Mesh/GlassMesh",
    "pingbigaimesh": ROOT.parent / "Mesh/pingbigaiMesh",
    "envelopemesh": ROOT.parent / "Mesh/EnvelopeMesh",
    "screwmesh": ROOT.parent / "Mesh/ScrewMesh",
    "pcbmesh": ROOT.parent / "Mesh/PCBMesh",
    "fpcmesh": ROOT.parent / "Mesh/FPCMesh",
    "threebar": ROOT.parent / "CreateModel/ThreeBar",
    "hpcbridge": ROOT.parent / "HPC/HPCBridge",
    "stiffness-post": ROOT.parent / "PostProcess/StiffnessPost",
    "hypermesh-expert": ROOT.parent / "HyperMeshExpert",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Install selected CAE projects")
    parser.add_argument("projects", nargs="*", choices=sorted(PROJECTS))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    selected = args.projects or list(PROJECTS)
    for project in selected:
        source = PROJECTS[project]
        if not (source / "pyproject.toml").is_file():
            print(f"missing: {source}", file=sys.stderr)
            return 2
        command = [sys.executable, "-m", "pip", "install", str(source)]
        print(" ".join(command), flush=True)
        if not args.dry_run:
            result = subprocess.run(command, check=False)
            if result.returncode:
                return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
