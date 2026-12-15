"""Create an independent environment; optional offline wheelhouse installation."""
import argparse
import subprocess
import sys
import venv
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    p = argparse.ArgumentParser()
    p.add_argument("--venv", default=str(root / ".venv"))
    p.add_argument("--wheelhouse")
    p.add_argument("--core-only", action="store_true")
    args = p.parse_args()
    target = Path(args.venv).resolve()
    if target.exists() or not target.parent.is_dir():
        raise SystemExit("Choose a new environment under an existing parent directory")
    venv.EnvBuilder(with_pip=True).create(target)
    python = target / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    options = ["--no-index", "--find-links", str(Path(args.wheelhouse).resolve())] if args.wheelhouse else []
    subprocess.run([str(python), "-m", "pip", "install", *options, str(root) + ("" if args.core_only else "[mcp]")], check=True)
    subprocess.run([str(python), "-m", "pip", "check"], check=True)
    if not args.core_only:
        subprocess.run([str(python), str(root / "scripts/export-mcp.py"), "--python", str(python), "--home", str(root)], check=True)
    print("Installed. Configure software.hypermesh_path and import SKILL/MCP/plugin in your Agent.")


if __name__ == "__main__":
    main()
