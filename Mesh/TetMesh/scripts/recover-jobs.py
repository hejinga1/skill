import argparse
from pathlib import Path

from tet_mesh_opt.api import API
from tet_mesh_opt.executor import recover_native
from tet_mesh_opt.util import file_lock

parser = argparse.ArgumentParser()
parser.add_argument("--home", required=True)
parser.add_argument("job_id")
args = parser.parse_args()
api = API(args.home)
job = api.observe(args.job_id)
if job["status"] != "interrupted":
    raise ValueError("Recovery requires an interrupted job")
with file_lock(Path(api.config.runtime_directory) / "native.lock", api.config.lock_timeout_seconds):
    recover_native(Path(job["request"]["job_directory"]))
result = {**job["result"], "cleanup_required": False}
api.store.finish(args.job_id, result)
print("Owned process cleanup confirmed; job remains interrupted.")
