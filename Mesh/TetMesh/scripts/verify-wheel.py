import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
wheels = sorted((root / "dist").glob("tet_mesh_opt-*.whl"))
assert wheels, "build the wheel first: python -m build --wheel"
wheel = wheels[-1]
with zipfile.ZipFile(wheel) as archive:
    names = set(archive.namelist())
    for asset in ("NewTetmesh.tcl", "codec.tcl", "model.tcl", "driver.tcl", "launch_monitor.vbs", "provenance.json"):
        assert f"tet_mesh_opt/native/{asset}" in names, asset
    assert any(name.endswith("share/tet-mesh-opt/README.md") for name in names)
    assert not any(name.endswith(".pth") for name in names)
parent = root / ".runtime/verification"
with tempfile.TemporaryDirectory(prefix="wheel_", dir=parent) as temporary:
    target = Path(temporary) / "installed"
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps", "--target", str(target),
        str(wheel), "--disable-pip-version-check"], check=True, capture_output=True)
    code = f"""
import sys,json
sys.path.insert(0,{str(target)!r})
from tet_mesh_opt.api import API
from tet_mesh_opt.executor import RESOURCES
assert str(RESOURCES).startswith({str(target)!r})
result=API(home={str(Path(temporary) / 'data')!r}).call('tet_mesh_runtime_info')
assert result['success'] and result['status']=='needs_configuration'
assert len(API(home={str(Path(temporary) / 'data')!r}).tools())==12
print(json.dumps({{'wheel_installed':True,'core_without_dependencies':True,'assets_complete':True}}))
"""
    process = subprocess.run([sys.executable, "-I", "-c", code], check=True, capture_output=True, encoding="utf-8")
    result = json.loads(process.stdout)
(parent / "wheel-verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
print(json.dumps(result))
