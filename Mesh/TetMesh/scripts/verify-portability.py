import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


root = Path(__file__).resolve().parents[1]
parent = root / ".runtime/verification"
parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(prefix="relocation_", dir=parent) as temporary:
    relocated = Path(temporary) / "package with spaces"
    relocated.mkdir()
    shutil.copytree(root / "src", relocated / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    for name in ("pyproject.toml", "config.toml"):
        shutil.copy2(root / name, relocated / name)
    code = f"""
import sys, json, importlib.abc
sys.path.insert(0, {str(relocated / 'src')!r})
class BlockHarness(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {{'hermes', 'tools', 'gateway', 'opencode', 'geom_clean'}}:
            raise ImportError('Harness dependency detected: ' + fullname)
sys.meta_path.insert(0, BlockHarness())
from tet_mesh_opt.api import API
api = API()
info = api.runtime_info()
assert info['configuration']['home'] == {str(relocated)!r}, info
assert not info['software']['simlab_path']['configured'], info
assert len(api.tools()) == 12
print(json.dumps({{'relocated_home': True, 'harness_dependencies': False, 'tools': 12}}))
"""
    env = {key: value for key, value in os.environ.items() if not key.startswith("TET_MESH_OPT_")}
    result = subprocess.run([sys.executable, "-I", "-c", code], check=True, capture_output=True,
        encoding="utf-8", env=env, cwd=relocated)
    payload = json.loads(result.stdout)
(parent / "portability.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
print(json.dumps(payload))
