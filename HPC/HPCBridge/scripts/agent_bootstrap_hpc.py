"""Deprecated HPC-only entrypoint; use the single safe monorepo bootstrap."""
from __future__ import annotations

from pathlib import Path
import runpy
import sys


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if any(value.split("=", 1)[0] in {"--skill", "--skills", "--profile"} for value in arguments):
        raise RuntimeError("This entrypoint is HPC-only; use scripts/bootstrap.ps1 to select other Skills")
    bootstrap = Path(__file__).resolve().parents[3] / "scripts/bootstrap.py"
    if not bootstrap.is_file():
        raise RuntimeError("The complete monorepo is required; use its scripts/bootstrap.ps1 -Skill hpcbridge")
    module = runpy.run_path(str(bootstrap))
    return module["main"]([*arguments, "--skill", "hpcbridge"])


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
