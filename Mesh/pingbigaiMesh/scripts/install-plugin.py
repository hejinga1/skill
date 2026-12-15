"""Export a skill/plugin bundle to a new explicit directory."""
import argparse
import shutil
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True)
    parser.add_argument("--format", choices=["generic", "hermes"], default="generic")
    args = parser.parse_args()
    target = Path(args.target).resolve()
    if target.exists() or not target.parent.is_dir():
        raise SystemExit("Choose a new bundle directory under an existing parent")
    source = root / "integrations" / ("hermes/adapter" if args.format == "hermes" else "plugins")
    if not source.is_dir():
        source = root / "plugins" / "hermes" if args.format == "hermes" else root / "plugins"
    shutil.copytree(source, target)
    shutil.copy2(root / "SKILL.md", target / "SKILL.md")
    shutil.copytree(root / "docs", target / "docs")
    print("Bundle exported. Install pingbigaimesh-bridge in the Agent Python and register its entrypoint.")


if __name__ == "__main__":
    main()
