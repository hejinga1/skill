"""Copy only package sources and prove no harness/old resource pack is needed."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def probe(package_path, home):
    code = '''
import importlib.abc, json, sys
from pathlib import Path
class NoHarness(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'hermes', 'tools', 'gateway', 'opencode', 'geom_clean'}:
            raise AssertionError('Unexpected harness import: ' + fullname)
sys.meta_path.insert(0, NoHarness())
sys.path.insert(0, sys.argv[1])
from envelopemesh.api import API
from envelopemesh.executor import BUNDLED_CORE, RESOURCES
api = API(sys.argv[2])
assert len(api.tools()) == 10
result = api.call('envelopemesh_runtime_info')
assert result['success'] and not result['native_verified']
assert BUNDLED_CORE.is_file() and (RESOURCES / 'validation.tcl').is_file()
assert not Path(sys.argv[2], '.runtime').exists()
print(json.dumps({'tools': len(api.tools()), 'harness_independent': True, 'native_execution': False}))
'''
    result = subprocess.run([sys.executable, "-I", "-c", code, str(package_path), str(home)],
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="envelopemesh portable ", dir=root) as temp:
        folder = Path(temp)
        shutil.copytree(root / "src/envelopemesh", folder / "package/envelopemesh", ignore=shutil.ignore_patterns("__pycache__"))
        home = folder / "data"
        home.mkdir()
        print(json.dumps(probe(folder / "package", home)))
