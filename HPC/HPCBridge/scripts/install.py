"""Explicit local installation. Does not register accounts, alter SSH configuration or start a monitor."""
import argparse
import subprocess
import sys
import venv
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--venv", default=str(root / ".venv"))
    parser.add_argument("--wheelhouse")
    args = parser.parse_args()
    environment = Path(args.venv).resolve()
    if environment.exists():
        raise SystemExit("Choose a new --venv or install in the existing environment explicitly")
    venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    options = ["--no-index", "--find-links", str(Path(args.wheelhouse).resolve())] if args.wheelhouse else []
    subprocess.run([str(python), "-m", "pip", "install", *options, str(root) + "[mcp]"], check=True)
    subprocess.run([str(python), "-m", "pip", "check"], check=True)
    print("Installed code only. Register HPC Portal and configure private SSH/profile data before use.")


if __name__ == "__main__":
    main()
