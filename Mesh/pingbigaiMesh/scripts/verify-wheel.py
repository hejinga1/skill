import importlib.util
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(); parser.add_argument("--wheel"); args = parser.parse_args()
    wheels = sorted((root / "dist").glob("pingbigaimesh_bridge-*.whl"), key=lambda p: p.stat().st_mtime)
    if not wheels and not args.wheel:
        raise SystemExit("Build a non-editable wheel into dist first")
    wheel = Path(args.wheel).resolve() if args.wheel else wheels[-1]
    with ZipFile(wheel) as archive:
        for name in ("common.tcl", "driver.tcl", "mixed_core.tcl", "model_transaction.tcl",
                     "provenance.json", "source_contract.json", "source/SolidMixedMesh.tcl"):
            assert "pingbigaimesh/native/" + name in archive.namelist()
    with tempfile.TemporaryDirectory(prefix="pingbigaimesh installed ") as temp:
        folder = Path(temp); target = folder / "installed"
        env = {**os.environ, "TMP": str(folder), "TEMP": str(folder), "TMPDIR": str(folder), "PIP_CACHE_DIR": str(folder / "pip-cache")}
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--no-index", "--no-cache-dir", "--target", str(target), str(wheel)], check=True, stdout=subprocess.DEVNULL, env=env)
        spec = importlib.util.spec_from_file_location("portability", root / "scripts/verify-portability.py")
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        home = folder / "data"; home.mkdir()
        assert list(target.glob("**/share/pingbigaimesh-bridge/SKILL.md"))
        assert list(target.glob("**/share/pingbigaimesh-bridge/plugins/manifest.json"))
        print(json.dumps({"wheel": wheel.name, "installed_non_editable": True, **module.probe(target, home)}))
