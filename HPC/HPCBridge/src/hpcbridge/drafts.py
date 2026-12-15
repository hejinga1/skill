"""Prepare immutable packets before confirmation; no SSH/network execution here."""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
import shutil
import uuid

from .config import Config, RequestError, normalize_path
from .contracts import CASE_FIELDS, validate
from .kernel import slurm, executor
from .policy import digest, input_file
from . import software, store


def code_digest():
    root = Path(__file__).parent
    value = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        value.update(path.relative_to(root).as_posix().encode())
        value.update(path.read_bytes())
    return value.hexdigest()


def _tree_bytes(root):
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())


def cleanup(config, context, older_than_seconds=24 * 3600, dry_run=False):
    """Remove expired unsubmitted drafts and heavy snapshots for fully accepted batches."""
    root = config.state / "drafts"
    stats = {"expired_drafts_removed": 0, "submitted_snapshots_removed": 0,
             "bytes_reclaimed": 0, "dry_run": bool(dry_run)}
    if not root.is_dir():
        return stats
    submissions = {}
    with store.bind_database(config.state / "jobs.sqlite3"), store.connect() as conn:
        rows = conn.execute("SELECT id, request_key, inputs FROM submissions WHERE owner=?", (context.principal_id,)).fetchall()
        for row in rows:
            metadata = json.loads(row["inputs"])
            expected = {case["semantic"]["item_id"] for case in metadata.get("cases", [])}
            jobs = conn.execute("SELECT item_id, job_id FROM jobs WHERE submission_id=?", (row["id"],)).fetchall()
            accepted = {job["item_id"] for job in jobs if job["job_id"]}
            submissions[row["request_key"]] = bool(expected) and expected <= accepted
    now = time.time()
    for directory in root.iterdir():
        if not directory.is_dir() or directory.is_symlink():
            continue
        draft_file = directory / "draft.json"
        if not draft_file.is_file() or draft_file.is_symlink():
            continue
        try:
            metadata = json.loads(draft_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if metadata.get("owner") != context.principal_id:
            continue
        fingerprint = metadata.get("fingerprint")
        if fingerprint in submissions:
            if submissions[fingerprint]:
                for child in directory.iterdir():
                    if child.is_dir() and not child.is_symlink() and child.name.startswith("job_"):
                        size = _tree_bytes(child)
                        if not dry_run:
                            shutil.rmtree(child)
                        stats["submitted_snapshots_removed"] += 1
                        stats["bytes_reclaimed"] += size
            continue
        created = metadata.get("created_at") or draft_file.stat().st_mtime
        if now - created <= older_than_seconds:
            continue
        size = _tree_bytes(directory)
        if not dry_run:
            shutil.rmtree(directory)
        stats["expired_drafts_removed"] += 1
        stats["bytes_reclaimed"] += size
    return stats


def case(config, profile, value, folder, index):
    args = validate(value, CASE_FIELDS)
    item_id = f"job_{index:03d}"
    name = executor.job_name(args["job_name"])[:80] + "_" + item_id
    files = [input_file(path, profile, config.state) for path in args["input_files"]]
    if len(set(files)) != len(files):
        raise RequestError("INVALID_ARGUMENTS", "Duplicate computation inputs")
    script = input_file(args["script_path"], profile, config.state) if args["script_path"] else None
    if script and args["script_text"]:
        raise RequestError("INVALID_ARGUMENTS", "Choose script_path or script_text, not both")
    if not script and not args["script_text"] and not args["software"]:
        raise RequestError("NEEDS_SOFTWARE_CONFIGURATION", "Choose a software profile or provide an Agent-authored/user script draft")
    has_script = bool(script) or bool(args["script_text"])
    if has_script:
        if not args["executables"]:
            raise RequestError("NEEDS_ABSOLUTE_EXECUTABLE",
                "Provide at least one absolute solver executable path; bare commands cannot be verified in Slurm batch jobs")
        for executable in args["executables"]:
            software.absolute_executable(executable)
    input_root, _ = normalize_path(args["input_root"], "input_root") if args["input_root"] else (None, False)
    base = Path(input_root).expanduser().resolve() if input_root else script.parent if script else files[0].parent if files else profile.workspace
    if not base.is_dir() or not base.is_relative_to(profile.workspace):
        raise RequestError("FORBIDDEN_FILE", "Input root must belong to the caller's workspace")
    if any(not path.is_relative_to(base) for path in [*files, *([script] if script else [])]):
        raise RequestError("INVALID_ARGUMENTS", "Explicit inputs must all belong to input_root")
    relative = [path.relative_to(base) for path in files]
    rendered_resources = {}
    if has_script:
        if args["resources"] or args["parameters"]:
            raise RequestError("INVALID_ARGUMENTS", "User/draft script resources come from #SBATCH; do not mix template overrides")
        if script and script.stat().st_size > 2 * 1024 * 1024:
            raise RequestError("INVALID_ARGUMENTS", "Submission scripts must be bounded text")
        text = script.read_text(encoding="utf-8-sig") if script else args["script_text"]
        missing = [executable for executable in args["executables"] if executable not in text]
        if missing:
            raise RequestError("SCRIPT_EXECUTABLE_MISMATCH",
                "Script must reference the declared absolute executable path(s): " + ", ".join(missing))
        text = slurm.inject_path(text, software.path_directories(args["executables"]))
    else:
        text, rendered_resources = software.render(config, args["software"], relative, args["resources"], args["parameters"], name)
    if not isinstance(text, str) or len(text.encode("utf-8")) > 2 * 1024 * 1024 or "PRIVATE KEY-----" in text:
        raise RequestError("INVALID_ARGUMENTS", "Script must be bounded text without credential material")
    if re.search(r"(?im)^\s*(?:export\s+)?(?:SSH_PASSWORD|PORTAL_PASSWORD|PASSWORD|PASSWD|FEISHU_APP_SECRET|AWS_SECRET_ACCESS_KEY|API_KEY|ACCESS_TOKEN)\s*=", text):
        raise RequestError("SENSITIVE_SCRIPT", "Configure credentials outside computation scripts")
    if re.search(r"(?m)(?:^|[;&|])\s*(?:sudo|su|sbatch)\b", text):
        raise RequestError("UNSUPPORTED_SCRIPT", "No privilege escalation or nested job submission; scripts are still not a sandbox")
    packet = folder / item_id / "packet"
    packet.mkdir(parents=True, mode=0o700)
    script_relative = script.relative_to(base) if script else Path("submit.hpcbridge.sh")
    if script in files or script_relative in relative:
        raise RequestError("INVALID_ARGUMENTS", "Script/input target collision")
    target = packet / script_relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    originals = []
    for source, logical in zip(files, relative):
        expected = digest(source)
        copy = packet / logical
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, copy)
        if digest(copy) != expected or digest(source) != expected:
            raise RequestError("INPUT_CHANGED", "Input changed during packet preparation")
        originals.append({"relative": logical.as_posix(), "sha256": expected, "size": copy.stat().st_size})
    try:
        prepared = slurm.prepare_script(target, [packet / name for name in relative], packet)
        snapshot = slurm.freeze_plan(prepared, folder / item_id / "snapshot")
    finally:
        # The frozen snapshot is self-contained; keeping the staging packet would
        # duplicate every large input and serve no recovery purpose.
        shutil.rmtree(packet, ignore_errors=True)
    required, modules = software.environment_plan(config, args["software"], args["executables"], args["modules"])
    definition = software.definition(config, args["software"]) if args["software"] else {}
    semantic = {"item_id": item_id, "job_name": name, "software": args["software"],
        "software_definition": config.digest(definition), "files": originals,
        "script_relative": prepared["script_relative"], "script_sha256": prepared["script_sha256"],
        "required_executables": required, "modules": modules, "resources": rendered_resources,
        "directives": prepared["directives"], "log_plan": prepared["log_plan"],
        "solver_rules": {key: definition.get(key, []) for key in ("success_markers", "failure_markers")}}
    return {"semantic": semantic, "snapshot": snapshot, "solver_rules": semantic["solver_rules"]}


def verify_case(value):
    checked = slurm._checked_plan(value["snapshot"])
    semantic = value["semantic"]
    if value["solver_rules"] != semantic["solver_rules"]:
        raise RequestError("SNAPSHOT_CHANGED", "Solver rules differ from the approved semantic manifest")
    files = [{"relative": item["relative_path"], "sha256": item["sha256"], "size": item["size_bytes"]} for item in checked["files"]]
    if (checked["script_sha256"] != semantic["script_sha256"] or checked["script_relative"] != semantic["script_relative"]
            or files != semantic["files"] or checked["directives"] != semantic["directives"] or checked["log_plan"] != semantic["log_plan"]):
        raise RequestError("SNAPSHOT_CHANGED", "Frozen packet differs from the approved semantic manifest")
    return checked
