"""Software generation, diagnosis and artifact access are tested with in-memory transports."""
import json
from pathlib import Path
import pytest
from hpcbridge import artifacts, software
from test_api import service, prepare, submit


def configured_software(api):
    api.config.data["software"] = {"solver": {"executable": "/opt/solver/bin/solver-bin", "arguments": ["--input={input_relative}", "--threads={cpus}"],
        "foreground": True, "modules": ["solver/1.0"], "success_markers": ["ANALYSIS COMPLETED"], "failure_markers": ["FATAL ERROR"]}}


def template_job(api, workspace):
    configured_software(api)
    source = workspace / "model.k"; source.write_bytes(b"*KEYWORD\nmodel")
    assert api.call("hpc_check_environment", {"software": "solver"})["success"]
    preview = api.call("hpc_prepare_job", {"software": "solver", "input_files": [str(source)], "resources": {"cpus_per_task": 2}})
    assert preview["success"], preview
    return preview["data"]


def test_configured_software_generates_frozen_command_not_fixed_inp_mode(service):
    api, backend, workspace, _ = service
    preview = template_job(api, workspace)
    script = preview["cases"][0]["script_text"]
    assert "/opt/solver/bin/solver-bin" in script and "--input=model.k" in script and "--threads=2" in script
    assert 'export PATH=/opt/solver/bin:"$PATH"' in script
    assert "FRONT" not in script and "BACK" not in script
    assert submit(api, preview)["status"] == "submitted"


def test_unknown_software_can_use_agent_draft_and_explicit_modules(service):
    api, backend, _, _ = service
    assert api.call("hpc_check_environment", {"executables": ["/opt/custom-solver"], "modules": ["custom/1"]})["success"]
    preview = api.call("hpc_prepare_job", {"script_text": "#!/bin/bash\nmodule load custom/1\nexec /opt/custom-solver\n",
        "executables": ["/opt/custom-solver"], "modules": ["custom/1"]})
    assert preview["success"] and submit(api, preview["data"])["status"] == "submitted"


def test_software_change_and_missing_environment_block_submit(service):
    api, backend, workspace, _ = service
    preview = template_job(api, workspace)
    api.config.data["software"]["solver"]["arguments"] = ["different"]
    assert submit(api, preview)["error"]["code"] == "SOFTWARE_CHANGED"
    assert backend.submissions == 0
    no_probe = api.call("hpc_prepare_job", {"script_text": "#!/bin/bash\n/opt/never-checked\n", "executables": ["/opt/never-checked"]})
    assert submit(api, no_probe["data"])["error"]["code"] == "ENVIRONMENT_CHECK_REQUIRED"


def test_headers_are_hints_not_execution_authority(service):
    api, backend, workspace, _ = service
    source = workspace / "model.inp"; source.write_text("*HEADING\n*ELEMENT\n*STEP\n")
    hint = api.call("hpc_inspect_input", {"local_path": str(source)})
    assert hint["data"]["requires_selection"] and hint["data"]["candidates"][0]["software"] == "abaqus"
    assert not backend.commands


def test_abaqus_template_matches_verified_smalauncher_method(service):
    api, _, workspace, _ = service
    api.config.data["software"] = {"abaqus": {
        "template": "abaqus", "executable": "/opt/abaqus/SMALauncher",
        "partition": "comp", "license_file": "27800@10.0.0.1",
        "license_note": "Confirm Explicit token capacity with the administrator.",
        "double": "off", "mpi_implementation": "IMPI", "modules": [],
        "probe_executables": ["/opt/abaqus/SMALauncher"], "foreground": True,
        "supports_multinode": False,
        "success_markers": [], "failure_markers": []}}
    source = workspace / "model.inp"; source.write_bytes(b"*HEADING\n*STEP\n")
    assert api.call("hpc_check_environment", {"software": "abaqus"})["success"]
    preview = api.call("hpc_prepare_job", {"software": "abaqus", "input_files": [str(source)],
        "resources": {"ntasks": 1, "cpus_per_task": 64, "memory": "64G", "time": "24:00:00"}})
    assert preview["success"], preview
    script = preview["data"]["cases"][0]["script_text"]
    assert "#SBATCH --job-name=Abaqus-model" in script
    assert "#SBATCH --partition=comp" in script
    assert "#SBATCH --output=std.out" in script and "#SBATCH --error=std.err" in script
    assert '#SBATCH --export=ALL,EhpcOutputFile="",localRun="False"' in script
    assert 'export LD_LIBRARY_PATH=/usr/lib64/:${LD_LIBRARY_PATH:-}' in script
    assert "export DSY_Force_OS=linux_a64" in script
    assert "unset SLURM_MEM_PER_CPU" in script
    assert "srun hostname" in script and "mp_host_list=" in script
    assert "os.environ['I_MPI_FABRICS']='shm:tcp'" in script
    assert 'license_server_type=FLEXNET' in script
    assert 'abaquslm_license_file="27800@10.0.0.1"' in script
    assert 'exec /opt/abaqus/SMALauncher input=model.inp cpus=64 mp_mode=MPI job=model' in script
    assert 'double=off scratch="$PWD/tmp" int' in script
    assert "set -eo pipefail" in script and "set -euo" not in script
    assert "NOLICENSECHECK" not in script
    assert any("Confirm Explicit token capacity" in warning for warning in preview["warnings"])
    api.config.data["software"]["abaqus"]["nolicensecheck"] = True
    text, _ = software.render(api.config, "abaqus", [Path("model.inp")],
                              {"ntasks": 1, "cpus_per_task": 64, "memory": "64G", "time": "24:00:00"}, {}, "job")
    assert "export NOLICENSECHECK=true" in text


def test_bare_configured_executable_is_rejected(service):
    api, _, _, _ = service
    api.config.data["software"] = {"solver": {"executable": "solver-bin", "arguments": [], "foreground": True}}
    refused = api.call("hpc_check_environment", {"software": "solver"})
    assert refused["error"]["code"] == "NEEDS_ABSOLUTE_EXECUTABLE"
    assert refused["next_action"]["type"] == "resolve_absolute_executable"


def test_failure_evidence_is_classified_and_bounded():
    scheduler = {"scheduler_status": "FAILED", "exit_code": "127:0"}
    evidence = artifacts.classify_failure(
        "/var/spool/slurm/d/job1/slurm_script: line 6: abaqus: command not found\n" * 10, scheduler)
    assert evidence["categories"] == ["environment_command"]
    assert evidence["next_action"]["type"] == "resolve_absolute_executable"
    assert 1 <= len(evidence["evidence"]) <= 5
    module = artifacts.classify_failure("ModuleCmd_Load.c(213):ERROR:105: Unable to locate a modulefile for 'abaqus'",
                                        {"scheduler_status": "FAILED"})
    assert "environment_module" in module["categories"]
    license = artifacts.classify_failure("Licensing error: license checkout failed", {"scheduler_status": "FAILED"})
    assert "license" in license["categories"]
    completed = artifacts.classify_failure("license warning in a successful log", {"scheduler_status": "COMPLETED"})
    assert completed["categories"] == []


def test_solver_completion_requires_known_marker_and_good_scheduler_result():
    rules = {"success_markers": ["ANALYSIS COMPLETED"], "failure_markers": ["FATAL ERROR"]}
    scheduler = {"scheduler_status": "COMPLETED", "exit_code": "0:0"}
    assert artifacts.diagnose("", rules, scheduler)["solver_status"] == "unknown"
    assert artifacts.diagnose("ANALYSIS COMPLETED", rules, scheduler)["solver_status"] == "passed"
    assert artifacts.diagnose("FATAL ERROR", rules, scheduler)["solver_status"] == "failed"
    assert artifacts.diagnose("ANALYSIS COMPLETED", rules, {**scheduler, "exit_code": "1:0"})["solver_status"] == "unknown"


def test_artifacts_are_owned_scoped_and_download_does_not_overwrite(service):
    api, backend, workspace, _ = service
    accepted = submit(api, template_job(api, workspace))
    sid = accepted["data"]["submission_id"]
    remote = next(iter(backend.remotes))
    backend.remotes[remote].status = "COMPLETED"
    backend.artifacts[(remote, "stdout.log")] = b"ANALYSIS COMPLETED"
    read = api.call("hpc_job_log", {"submission_id": sid})
    assert read["success"] and read["data"]["solver"]["solver_status"] == "passed"
    assert api.call("hpc_job_log", {"submission_id": sid, "relative_path": "../../.ssh/id_rsa"})["error"]["code"] == "FORBIDDEN_ARTIFACT"
    destination = workspace / "result.txt"
    downloaded = api.call("hpc_download_result", {"submission_id": sid, "relative_path": "stdout.log", "local_path": str(destination), "confirmed": True})
    assert downloaded["success"] and destination.read_bytes() == b"ANALYSIS COMPLETED"
    refused = api.call("hpc_download_result", {"submission_id": sid, "relative_path": "stdout.log", "local_path": str(destination), "confirmed": True})
    assert not refused["success"]
