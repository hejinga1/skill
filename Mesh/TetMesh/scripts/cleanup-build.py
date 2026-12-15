"""Remove only disposable build/download artifacts produced inside this project."""
import shutil
from pathlib import Path

root = Path(__file__).resolve().parents[1]
removed = []
for pattern in ("pip-build-tracker-*", "pip-ephem-wheel-cache-*", "pip-install-*"):
    for path in root.glob(pattern):
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
            removed.append(path.name)
if (root / "build").is_dir():
    shutil.rmtree(root / "build")
    removed.append("build")
print(f"Removed {len(removed)} disposable build directories; wheel, code and verification data retained.")
