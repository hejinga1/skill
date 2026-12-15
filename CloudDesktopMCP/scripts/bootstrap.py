"""Source launcher which locates the bundled backend relative to this project."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "vendor" / "threebar-assistant" / "src"))

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "mcp":
        from cloud_sim.mcp_server import main
        main()
    else:
        from cloud_sim.cli import main
        raise SystemExit(main(sys.argv[1:]))
