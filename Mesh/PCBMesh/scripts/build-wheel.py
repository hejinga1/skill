"""Build from a disposable source copy, without modifying checkout metadata."""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(root / "dist"))
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if not output.exists():
        if not output.parent.is_dir():
            raise SystemExit("Build output parent must exist")
        output.mkdir()
    with tempfile.TemporaryDirectory(prefix="pcbmesh build source ") as temp:
        source = Path(temp) / "source"; source.mkdir()
        for name in ("pyproject.toml", "README.md", "SKILL.md", "config.toml", "CHANGELOG.md", "mcp.connection.example.json"):
            shutil.copy2(root / name, source / name)
        for name in ("src", "docs", "integrations", "examples", "scripts"):
            shutil.copytree(root / name, source / name, ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        target = Path(temp) / "wheels"; target.mkdir()
        command = "from setuptools.build_meta import build_wheel; build_wheel(" + repr(str(target)) + ")"
        subprocess.run([sys.executable, "-B", "-c", command], cwd=source, check=True)
        for wheel in target.glob("*.whl"):
            destination = output / wheel.name
            shutil.copy2(wheel, destination)
            print(destination)


if __name__ == "__main__":
    main()
