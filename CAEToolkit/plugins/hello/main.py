"""Minimal plugin entry point; replace with project-specific functionality."""
import argparse


def main() -> int:
    parser = argparse.ArgumentParser(description="Example CAE toolkit plugin")
    parser.add_argument("--name", default="world")
    args = parser.parse_args()
    print(f"hello {args.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
