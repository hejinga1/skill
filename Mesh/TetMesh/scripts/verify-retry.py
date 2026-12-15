import argparse
import json
import time
from pathlib import Path

from tet_mesh_opt.api import API
from tet_mesh_opt.store import TERMINAL


parser = argparse.ArgumentParser()
parser.add_argument("--cancelled-job", required=True)
parser.add_argument("--fixture", required=True)
parser.add_argument("--hypermesh-path", required=True)
parser.add_argument("--simlab-path", required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
api = API(root)
records = {}
path = root / ".runtime/verification/retry-verification.json"
def wait(name, submitted):
    assert submitted["success"], submitted
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        reply = api.call("tet_mesh_job_result", {"job_id": submitted["job_id"]})
        if reply["status"] in TERMINAL:
            result = reply["result"]
            records[name] = result
            path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{name}: {result['status']}", flush=True)
            return result
        time.sleep(0.5)
    api.call("tet_mesh_cancel_job", {"job_id": submitted["job_id"]})
    raise TimeoutError(name)
retried = wait("retry_cancelled", api.call("tet_mesh_retry_job", {"job_id": args.cancelled_job}))
assert retried["success"] and retried["validation_status"] == "passed", retried.get("error")
parent = wait("strict_quality_failure", api.call("tet_mesh_generate", {
    "input_model_path": args.fixture, "component_ids": [1], "maximum_size": 0.5,
    "hypermesh_path": args.hypermesh_path, "simlab_path": args.simlab_path,
    "simlab_timeout_seconds": 90,
}))
assert not parent["success"] and parent["generation_status"] == "success", parent
resumed = wait("resume_verified_generation", api.call("tet_mesh_retry_job", {"job_id": parent["job_id"]}))
assert not resumed["success"], "Unchanged failing quality threshold must not become successful"
assert resumed["native"]["solids"][0].get("resumed") == 1, resumed.get("error")
print(json.dumps({"cancelled_retry_passed": True, "checkpoint_reused": True, "strict_quality_failure_preserved": True}))
