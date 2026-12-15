"""Shared standard API schemas; platform/identity/credentials are not user arguments."""
from __future__ import annotations

import copy
from . import SCHEMA_VERSION, __version__
from .config import RequestError


def field(kind, default=...):
    result = {"type": kind}
    if default is not ...:
        result["default"] = default
    return result


def tool(name, properties, required=()):
    return {"name": "hpc_" + name, "description": name.replace("_", " ") + "; operates only on the authenticated caller's profile",
            "inputSchema": {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}}


PROFILE = {"profile": field("string", "default")}
CASE_FIELDS = {"input_files": field("array", []), "input_root": field(["string", "null"], None),
               "script_path": field(["string", "null"], None), "script_text": field(["string", "null"], None),
               "software": field(["string", "null"], None), "resources": field("object", {}),
               "parameters": field("object", {}), "executables": field("array", []), "modules": field("array", []),
               "job_name": field("string", "calculation")}
TOOLS = [
    tool("runtime_info", {}),
    tool("onboarding_status", {}),
    tool("discover_environment", {**PROFILE, "executables": field("array", [])}),
    tool("configure_profile", {"profile": field("string", "default"),
        "login_host": field(["string", "null"], None), "account": field("string"),
        "workspace_root": field("string"), "port": field("integer", 22),
        "remote_workshop": field("string", "~/workshop"),
        "proxy_jump": field(["string", "null"], None), "ssh_alias": field(["string", "null"], None)},
        ("account", "workspace_root")),
    tool("verify_connection", PROFILE.copy()),
    tool("monitor_status", {}),
    tool("notification_status", {}),
    tool("list_software", {}),
    tool("inspect_input", {**PROFILE, "local_path": field("string")}, ("local_path",)),
    tool("check_environment", {**PROFILE, "software": field(["string", "null"], None), "executables": field("array", []), "modules": field("array", [])}),
    tool("upload_file", {**PROFILE, "local_path": field("string"), "remote_dir": field(["string", "null"], None)}, ("local_path",)),
    tool("prepare_job", {**PROFILE, **CASE_FIELDS, "cases": field(["array", "null"], None), "new_submission": field("boolean", False)}),
    tool("submit_job", {"draft_id": field("string"), "confirmation_token": field("string"),
                        "confirmed": field("boolean", False), "confirmation_ref": field(["string", "null"], None)}, ("draft_id", "confirmation_token")),
    tool("resume_submission", {"submission_id": field("string"), "confirmed": field("boolean", False),
                               "confirmation_ref": field(["string", "null"], None)}, ("submission_id",)),
    tool("submission_result", {"submission_id": field("string")}, ("submission_id",)),
    tool("list_jobs", {"limit": field("integer", 20)}),
    tool("user_jobs", PROFILE.copy()),
    tool("job_status", {**PROFILE, "job_id": field("string")}, ("job_id",)),
    tool("control_job", {**PROFILE, "job_id": field("string"), "action": field("string"),
                         "confirmed": field("boolean", False), "confirmation_token": field(["string", "null"], None),
                         "confirmation_ref": field(["string", "null"], None)}, ("job_id", "action")),
    tool("job_log", {"submission_id": field("string"), "item_id": field("string", "job_001"),
                     "relative_path": field("string", "stdout.log"), "lines": field("integer", 100)}, ("submission_id",)),
    tool("download_result", {"submission_id": field("string"), "item_id": field("string", "job_001"),
        "relative_path": field("string"), "local_path": field("string"), "confirmed": field("boolean", False)},
        ("submission_id", "relative_path", "local_path")),
]
TOOL_MAP = {t["name"]: t for t in TOOLS}


def validate(arguments, properties, required=()):
    if not isinstance(arguments, dict) or set(arguments) - set(properties) or set(required) - set(arguments):
        raise RequestError("INVALID_ARGUMENTS", "Unknown/missing arguments; identity and credentials cannot be overridden")
    result = {}
    for key, definition in properties.items():
        if key not in arguments and "default" not in definition:
            continue
        value = arguments.get(key, definition.get("default"))
        kind = "null" if value is None else {str: "string", bool: "boolean", int: "integer", dict: "object", list: "array"}.get(type(value))
        kinds = definition["type"] if isinstance(definition["type"], list) else [definition["type"]]
        if kind not in kinds or (kind == "string" and (not value.strip() or "\x00" in value)):
            raise RequestError("INVALID_ARGUMENTS", "Invalid type/value for " + key)
        result[key] = copy.deepcopy(value)
    return result


def envelope(operation, success, status, data=None, error=None, warnings=None, next_action=None):
    return {"schema_version": SCHEMA_VERSION, "tool_version": __version__, "operation": operation,
            "success": success, "status": status, "data": data or {}, "warnings": warnings or [],
            "error": error, "next_action": next_action}
