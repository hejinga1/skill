"""Python installer; no harness or PowerShell execution-policy dependency."""
import argparse
import os
import subprocess
import sys
import venv
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--core-only", action="store_true", help="Install stdlib API/CLI without MCP dependencies")
    parser.add_argument("--wheelhouse", help="Offline dependency wheel directory")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    environment = root / ".venv"
    if not (environment / "pyvenv.cfg").is_file():
        venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    options = ["--no-index", "--find-links", str(Path(args.wheelhouse).resolve())] if args.wheelhouse else []
    if not args.core_only:
        subprocess.run([str(python), "-m", "pip", "install", *options, "-r", str(root / "requirements.lock.txt")], check=True)
    else:
        subprocess.run([str(python), "-m", "pip", "install", *options, "setuptools>=68", "wheel"], check=True)
    subprocess.run([str(python), "-m", "pip", "install", "--no-deps", "--no-build-isolation", "-e", str(root)], check=True)
    subprocess.run([str(python), str(root / "scripts/export-mcp.py"), "--home", str(root)], check=True)
    print(f"Configure software.hypermesh_path and software.simlab_path: {root / 'config.toml'}")
    print("SimLab MUST be configured on first use and after device migration.")
    subprocess.run([str(python), "-m", "tet_mesh_opt.cli", "--home", str(root), "runtime-info"], check=True)


if __name__ == "__main__":
    main()
