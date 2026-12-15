"""Exercise the ported native fallback with real HyperMesh, then reload through API."""
import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path

from tet_mesh_opt.api import API
from tet_mesh_opt.contracts import native_parameters
from tet_mesh_opt.executor import RESOURCES, native_environment
from tet_mesh_opt.store import TERMINAL
from tet_mesh_opt.util import file_lock, hex_literal, hidden_process, short_path, write_request

parser = argparse.ArgumentParser()
parser.add_argument("--fixture", required=True)
parser.add_argument("--hypermesh-path", required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
api = API(root)
parent = root / ".runtime/verification"
folder = Path(tempfile.mkdtemp(prefix="native_fallback_", dir=parent))
output = folder / "fallback.hm"
receipt = folder / "fallback.json"
request = folder / "request.hex"
write_request(request, {**native_parameters({}, api.config), "model_path": args.fixture,
    "working_path": str(short_path(output)), "simlab_path": ""})
script = folder / "run.tcl"
script.write_text(f"""
source -encoding utf-8 {hex_literal(short_path(RESOURCES / 'driver.tcl'))}
::TetMeshOpt::ReadRequest {hex_literal(short_path(request))}
::TetMeshOpt::Configure
::TetMeshOpt::LoadModel
::TetMeshOpt::Checkpoint
set before [::TetMeshOpt::Snapshot]
set ::NewTetmesh::lastTaskDir {hex_literal(short_path(folder))}
set generated [::NewTetmesh::NativeVolumeMesh 1 cube]
if {{![dict get $generated ok]}} {{error $generated}}
::NewTetmesh::ProcessTetMeshInHyperMesh [dict get $generated inp] 1 cube
lassign [::TetMeshOpt::ExpectedGeometry 1] volume bbox
set quality [::TetMeshOpt::Quality 1 $volume $bbox]
if {{![dict get $quality passed]}} {{error $quality}}
if {{[llength [::TetMeshOpt::CheckPreserved $before {{}}]]}} {{error "Original data preservation failed"}}
::TetMeshOpt::Checkpoint
::TetMeshOpt::WriteJson {hex_literal(short_path(receipt))} [::TetMeshOpt::NumericObject $quality]
""", encoding="ascii")
exe = Path(args.hypermesh_path)
with file_lock(Path(api.config.runtime_directory) / "native.lock", 180):
    native = subprocess.run([str(exe), "-tcl", str(short_path(script))], cwd=short_path(folder),
        env=native_environment(exe, short_path(folder), ""), stdin=subprocess.DEVNULL,
        capture_output=True, timeout=180, **hidden_process())
(folder / "native.log").write_bytes(native.stdout + native.stderr)
assert native.returncode == 0 and receipt.is_file(), f"Inspect {folder / 'native.log'}"
submitted = api.call("tet_mesh_check", {"input_model_path": str(output), "component_ids": [1], "hypermesh_path": args.hypermesh_path})
assert submitted["success"], submitted
deadline = time.monotonic() + 180
while time.monotonic() < deadline:
    result = api.call("tet_mesh_job_result", {"job_id": submitted["job_id"]})
    if result["status"] in TERMINAL:
        assert result["result"]["success"] and result["result"]["validation_status"] == "passed", result
        report = {"native_quality": json.loads(receipt.read_text(encoding="utf-8")), "reload": result["result"]}
        (parent / "fallback-verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"native_fallback": "passed", "reload_job_id": submitted["job_id"], "element_count": report["native_quality"]["element_count"]}))
        break
    time.sleep(0.5)
else:
    raise TimeoutError("Fallback reload acceptance")
