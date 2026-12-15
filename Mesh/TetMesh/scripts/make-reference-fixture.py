"""Create a separate verification HM with material/property, Assembly and opt_ collision."""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from tet_mesh_opt.config import Config
from tet_mesh_opt.executor import native_environment
from tet_mesh_opt.util import digest, file_lock, hex_literal, hidden_process


parser = argparse.ArgumentParser()
parser.add_argument("--input-model", required=True)
parser.add_argument("--hypermesh-path", required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
config = Config.load(root)
parent = root / ".runtime/verification"
parent.mkdir(parents=True, exist_ok=True)
folder = Path(tempfile.mkdtemp(prefix="fixture_", dir=parent))
output = folder / "references.hm"
script = folder / "fixture.tcl"
code = f"""
*readfile {hex_literal(Path(args.input_model).resolve())} 0
if {{[hm_getvalue comps id=1 dataname=name] ne "cube"}} {{*setvalue comps id=1 name=cube}}
*createentity mats name=verification_material
set m [hm_getvalue mats name=verification_material dataname=id]
*createentity props name=verification_property
set p [hm_getvalue props name=verification_property dataname=id]
*setvalue props id=$p materialid=$m
*setvalue comps id=1 propertyid=$p
*createentity assems name=verification_assembly
set a [hm_getvalue assems name=verification_assembly dataname=id]
*createmark comps 1 1
*assemblyaddmark $a comps 1
*createentity comps name=opt_cube
hm_answernext yes
*writefile {hex_literal(output)} 1
puts VERIFIED_REFERENCE_FIXTURE
"""
script.write_text(code, encoding="ascii")
exe = Path(args.hypermesh_path)
with file_lock(Path(config.runtime_directory) / "native.lock", 180):
    result = subprocess.run([str(exe), "-tcl", str(script)], cwd=folder,
        env=native_environment(exe, folder, ""), stdin=subprocess.DEVNULL,
        capture_output=True, timeout=120, **hidden_process())
(folder / "fixture.log").write_bytes(result.stdout + result.stderr)
if result.returncode or b"VERIFIED_REFERENCE_FIXTURE" not in result.stdout or not output.is_file():
    raise RuntimeError(f"Reference fixture creation failed; inspect {folder / 'fixture.log'}")
print(json.dumps({"model_path": str(output), "model_sha256": digest(output)}))
