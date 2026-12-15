"""Approval and recovery methods shared by API/CLI/MCP."""
import hashlib
import json
from pathlib import Path
import re
import shlex
import time
import uuid

from . import drafts, software, store
from .config import RequestError
from .contracts import CASE_FIELDS, envelope
from .kernel import executor, slurm


class SubmissionMethods:
    def _probes(self):
        directory = self.config.state / "environment"
        return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in directory.glob("*.json")}

    def _check_environment(self, profile, args):
        names, modules = software.environment_plan(self.config, args["software"], args["executables"], args["modules"])
        definition = software.definition(self.config, args["software"]) if args["software"] else {}
        if any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_./+-]+", x) for x in modules):
            raise RequestError("INVALID_CONFIGURATION", "Invalid environment module name")
        prefix = "module load " + " ".join(shlex.quote(x) for x in modules) + " && " if modules else ""
        checks = [("test -f " + shlex.quote(x) + " && test -x " + shlex.quote(x))
                  if "/" in x else ("command -v " + shlex.quote(x) + " >/dev/null") for x in names]
        with self._connected(profile) as transport:
            result = executor.run_ssh(profile.ssh_alias, prefix + " && ".join(checks), profile.timeout("ssh", 120))
            if result.returncode:
                raise RequestError("ENVIRONMENT_UNAVAILABLE", "Required commands/modules not found; consult the HPC administrator")
            resolved_paths = {}
            if args["software"]:
                preset_executable = definition.get("executable")
                if isinstance(preset_executable, str) and preset_executable.startswith("/"):
                    resolved_paths[preset_executable] = preset_executable
            for value in args["executables"]:
                if not isinstance(value, str):
                    raise RequestError("INVALID_ARGUMENTS", "Executable entries must be absolute path strings")
                if value.startswith("/"):
                    resolved_paths[value] = value
                    continue
                resolved = executor.run_ssh(profile.ssh_alias, "command -v " + shlex.quote(value),
                                            profile.timeout("ssh", 120))
                path = (resolved.stdout or "").strip().splitlines()
                candidate = path[0].strip() if path else ""
                if (resolved.returncode or not candidate.startswith("/")
                        or any(c in candidate for c in "\r\n\x00\\")):
                    raise RequestError("NEEDS_ABSOLUTE_EXECUTABLE",
                        "Cannot resolve a bare command to an absolute executable; use the real absolute path")
                resolved_paths[value] = candidate
            proof_executables = sorted({resolved_paths.get(name, name) for name in names})
            # Slurm batch jobs do not source the user's ~/.bashrc; a command
            # present only in the login PATH will fail with "command not found".
            bare = [name for name in names if "/" not in name]
            batch_missing = []
            if bare:
                probes = ["env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin bash -c "
                          + shlex.quote("command -v " + name + " >/dev/null") + " || echo " + shlex.quote("MISSING:" + name)
                          for name in bare]
                batch = executor.run_ssh(profile.ssh_alias, " ; ".join(probes), profile.timeout("ssh", 120))
                if batch.returncode == 0:
                    batch_missing = [line.split(":", 1)[1] for line in batch.stdout.splitlines()
                                     if line.startswith("MISSING:")]
            binding = self.config.digest({"profile": profile.binding(), "connection": transport.binding()})
        key = self.config.digest({"binding": binding, "executables": proof_executables, "modules": modules,
                                  "software_definition": self.config.digest(definition)})
        probes = self._probes()
        probes[key] = {"checked_at": time.time(), "batch_path_missing": batch_missing,
                       "resolved_paths": resolved_paths, "executables": proof_executables,
                       "scope": "command/module resolution only; licenses and actual solver execution unknown"}
        directory = self.config.state / "environment"
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = directory / (key + "." + uuid.uuid4().hex + ".tmp")
        temporary.write_text(json.dumps(probes[key]), encoding="utf-8")
        temporary.replace(directory / (key + ".json"))
        warnings = []
        if batch_missing:
            warnings.append("These commands were found only in the interactive/login PATH and may be missing in Slurm batch jobs: "
                            + ", ".join(batch_missing) + ". Use an absolute path or export PATH/module load in script_text, then re-check and re-prepare.")
        return envelope("check_environment", True, "checked", {"profile": profile.name, "environment_ref": key,
            "requested": names, "executables": proof_executables, "resolved_paths": resolved_paths,
            "batch_path_missing": batch_missing,
            "scope": probes[key]["scope"], "native_verified": False}, warnings=warnings)

    def _prepare(self, args, profile):
        drafts.cleanup(self.config, self.context)
        supplied = args.get("cases")
        if supplied is not None and any(args[key] != value.get("default") for key, value in CASE_FIELDS.items()):
            raise RequestError("INVALID_ARGUMENTS", "Use cases or single-case fields, not both")
        values = supplied if supplied is not None else [{key: args[key] for key in CASE_FIELDS}]
        if not values or len(values) > 32:
            raise RequestError("INVALID_ARGUMENTS", "Prepare 1..32 ordinary jobs per batch")
        binding = self._binding(profile)
        identifier = uuid.uuid4().hex
        directory = self.config.state / "drafts" / identifier
        directory.mkdir(parents=True, exist_ok=False, mode=0o700)
        cases = [drafts.case(self.config, profile, value, directory, index) for index, value in enumerate(values, 1)]
        probes = self._probes()
        for case in cases:
            key = self.config.digest({"binding": binding, "executables": case["semantic"]["required_executables"],
                                      "modules": case["semantic"]["modules"], "software_definition": case["semantic"]["software_definition"]})
            proof = probes.get(key)
            if proof and not 0 <= time.time() - proof["checked_at"] <= 86400:
                proof = None
            case["semantic"]["environment_proof"] = proof
        semantic = {"principal": self.context.principal_id, "binding": binding, "code": drafts.code_digest(),
                    "cases": [case["semantic"] for case in cases]}
        fingerprint = self.config.digest({**semantic, "cases": [
            {key: value for key, value in case.items() if key != "environment_proof"} for case in semantic["cases"]]})
        metadata = {"owner": self.context.principal_id, "profile": profile.name, "kind": "generic",
            "created_at": time.time(), "binding": binding, "code": semantic["code"], "fingerprint": fingerprint, "cases": cases,
            "new_submission": args["new_submission"], "redaction_terms": [profile.linux_user, profile.ssh_alias]}
        (directory / "draft.json").write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        approval = store.issue_submission_approval(self.context.principal_id, self.context.session_id, fingerprint, args["new_submission"])
        missing = any(not case["semantic"]["environment_proof"] for case in cases)
        batch_missing = sorted({name for case in cases
                                for name in (case["semantic"]["environment_proof"] or {}).get("batch_path_missing", [])})
        license_notes = []
        for case in cases:
            name = case["semantic"]["software"]
            if name:
                item = software.definition(self.config, name)
                note = item.get("license_note")
                if note:
                    license_notes.append(note)
                elif item.get("license_file") or item.get("template") == "abaqus":
                    license_notes.append("License capacity for the requested CPUs is not verified; "
                                         "scheduler acceptance is not license availability. Confirm with the HPC administrator.")
                if item.get("nolicensecheck") is True:
                    license_notes.append("NOLICENSECHECK is enabled by operator config; "
                                         "ensure this complies with the site license terms and capacity.")
        preview = [{**case["semantic"], "script_text": case["snapshot"]["script_text"]} for case in cases]
        warnings = ["Preflight is not solver acceptance; wait for this batch's human confirmation"]
        if batch_missing:
            warnings.append("Batch PATH may not include: " + ", ".join(batch_missing)
                            + "; use an absolute path or export PATH/module load in the script, then re-check environment and re-prepare")
        if license_notes:
            warnings.append("; ".join(sorted(set(license_notes))))
        return envelope("prepare_job", True, "requires_confirmation", {"draft_id": identifier,
            "profile": profile.name, "job_count": len(cases), "cases": preview, **approval},
            warnings=warnings,
            next_action={"type": "check_environment_and_repeat_preflight" if missing else "confirm_this_exact_batch"})

    def _record(self, identifier):
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-f0-9]{32}", identifier):
            raise RequestError("INVALID_ARGUMENTS", "Invalid submission_id")
        record = store.submission(identifier)
        if record["owner"] != self.context.principal_id:
            raise RequestError("FORBIDDEN", "This batch does not belong to the authenticated caller")
        return record

    def _approve(self, metadata, reference, action="submit"):
        if self.config.mode == "shared" or self.context.provider != "local":
            if self.approval_verifier is None or not reference or not self.approval_verifier(self.context, metadata["fingerprint"], reference, action):
                raise RequestError("APPROVAL_PROVIDER_REQUIRED", "Shared mode needs a trusted human approval receipt")

    def _submit(self, args):
        if args["confirmed"] is not True:
            raise RequestError("CONFIRMATION_REQUIRED", "Wait for explicit human confirmation of this exact preflight")
        token_hash = hashlib.sha256(args["confirmation_token"].encode()).hexdigest()
        with store.connect() as conn:
            used = conn.execute("SELECT * FROM submission_approvals WHERE token_hash=?", (token_hash,)).fetchone()
        if used and (used["owner"] != self.context.principal_id or used["session_id"] != self.context.session_id):
            raise RequestError("FORBIDDEN", "Approval belongs to another caller/session")
        if used and used["submission_id"]:
            record = self._record(used["submission_id"])
            self._approve(json.loads(record["inputs"]), args["confirmation_ref"], "resume")
            return self._run(record)
        if not re.fullmatch(r"[a-f0-9]{32}", args["draft_id"]):
            raise RequestError("INVALID_ARGUMENTS", "Invalid draft_id")
        path = self.config.state / "drafts" / args["draft_id"] / "draft.json"
        metadata = json.loads(path.read_text(encoding="utf-8"))
        if metadata["owner"] != self.context.principal_id:
            raise RequestError("FORBIDDEN", "Draft belongs to another caller")
        profile = self._profile(metadata["profile"])
        if self._binding(profile) != metadata["binding"] or drafts.code_digest() != metadata["code"]:
            raise RequestError("CONFIGURATION_CHANGED", "Connection/code changed; repeat preflight and confirmation")
        semantic = {"principal": self.context.principal_id, "binding": metadata["binding"], "code": metadata["code"],
                    "cases": [case["semantic"] for case in metadata["cases"]]}
        stable = {**semantic, "cases": [{key: value for key, value in case.items() if key != "environment_proof"}
                                         for case in semantic["cases"]]}
        if self.config.digest(stable) != metadata["fingerprint"]:
            raise RequestError("DRAFT_CHANGED", "Prepared semantic manifest changed")
        for case in metadata["cases"]:
            semantic_case = case["semantic"]
            if semantic_case["software"] and self.config.digest(software.definition(self.config, semantic_case["software"])) != semantic_case["software_definition"]:
                raise RequestError("SOFTWARE_CHANGED", "Software configuration changed; repeat preflight and confirmation")
            drafts.verify_case(case)
            proof = case["semantic"]["environment_proof"]
            if not proof or not 0 <= time.time() - proof["checked_at"] <= 86400:
                raise RequestError("ENVIRONMENT_CHECK_REQUIRED", "Check environment, repeat preflight, then obtain new confirmation")
        self._approve(metadata, args["confirmation_ref"])
        record = store.approved_submission(args["confirmation_token"], self.context.principal_id, self.context.session_id,
            metadata["fingerprint"], "calculation", profile.ssh_alias, profile.remote_root, metadata, metadata["new_submission"])
        return self._run(record)
