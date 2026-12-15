"""Install a non-editable wheel in an isolated target and inspect its assets."""
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    wheels = sorted((root / "dist").glob("envelopemesh_bridge-*.whl"), key=lambda p: p.stat().st_mtime)
    if not wheels:
        raise SystemExit("Build a wheel first with pip wheel . --no-deps --wheel-dir dist")
    wheel = wheels[-1]
    with ZipFile(wheel) as archive:
        for name in ("envelope_core.tcl", "driver.tcl", "validation.tcl", "provenance.json"):
            assert "envelopemesh/native/" + name in archive.namelist()
    with tempfile.TemporaryDirectory(prefix="envelopemesh wheel ", dir=root) as temp:
        folder = Path(temp)
        target = folder / "installed"
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--no-index", "--target", str(target), str(wheel)],
                       check=True, stdout=subprocess.DEVNULL)
        path = root / "scripts/verify-portability.py"
        spec = importlib.util.spec_from_file_location("portability", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        home = folder / "home"
        home.mkdir()
        result = module.probe(target, home)
        assert list(target.glob("**/share/envelopemesh-bridge/config.toml"))
        print(json.dumps({"wheel": wheel.name, "installed_non_editable": True, **result}))
