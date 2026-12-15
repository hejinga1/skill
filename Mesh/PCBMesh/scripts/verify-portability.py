"""Relocated source or installed target probe, under isolated Python."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def probe(source, home):
    code = r'''
import importlib.abc, json, sys
from pathlib import Path
class BlockAgent(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'hermes','tools','gateway','opencode','geom_clean','fpcmesh','glassmesh','tet_mesh_opt','pingbigaimesh'}:
            raise AssertionError('Unexpected external dependency: '+fullname)
sys.meta_path.insert(0, BlockAgent())
sys.path.insert(0, sys.argv[1])
from pcbmesh.api import API
from pcbmesh.runtime import RESOURCES
api=API(sys.argv[2])
assert len(api.tools())==11 and api.call('pcbmesh_runtime_info')['success']
assert all((RESOURCES/name).is_file() for name in ('common.tcl','driver.tcl','pcb_core.tcl','provenance.json'))
assert not Path(sys.argv[2],'.runtime').exists()
print(json.dumps({'tools':11,'harness_independent':True,'native_execution':False}))
'''
    result = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(source), str(home)], capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="pcbmesh relocated ") as temp:
        folder = Path(temp)
        shutil.copytree(root / "src/pcbmesh", folder / "packages/pcbmesh", ignore=shutil.ignore_patterns("__pycache__"))
        home = folder / "data"; home.mkdir()
        print(json.dumps(probe(folder / "packages", home)))
