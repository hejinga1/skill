"""Explicit local installer; does not register tools or start CAE software."""
import argparse
import subprocess
import sys
import venv
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--venv", default=str(root / ".venv"))
    parser.add_argument("--wheelhouse", help="Offline wheels including setuptools and the optional MCP dependencies")
    parser.add_argument("--core-only", action="store_true")
    args = parser.parse_args()
    environment = Path(args.venv).resolve()
    if environment.exists():
        raise SystemExit("Virtual environment already exists; use a new --venv or install in it explicitly")
    venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    options = ["--no-index", "--find-links", str(Path(args.wheelhouse).resolve())] if args.wheelhouse else []
    package = str(root) + ("" if args.core_only else "[mcp]")
    subprocess.run([str(python), "-m", "pip", "install", *options, package], check=True)
    subprocess.run([str(python), "-m", "pip", "check"], check=True)
    if not args.core_only:
        subprocess.run([str(python), str(root / "scripts/export-mcp.py"), "--home", str(root), "--python", str(python)], check=True)
    print("Installed. Configure config.toml; do not copy this virtual environment to another machine.")


if __name__ == "__main__":
    main()
