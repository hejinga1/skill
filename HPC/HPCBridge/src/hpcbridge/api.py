"""Standard, caller-scoped API. Networking occurs only in explicit operations."""
from __future__ import annotations

from contextlib import contextmanager
import copy
import json
from pathlib import Path
import re
import shutil
import time
import uuid

from .config import Config, Context, RequestError
from .contracts import TOOLS, TOOL_MAP, CASE_FIELDS, envelope, validate
from . import drafts, onboarding, policy, software, store
from .kernel import executor, slurm, control, upload
from .transport import OpenSSHTransport
from .submission import SubmissionMethods
from .jobs import JobMethods


ONBOARDING_TOOLS = {"hpc_onboarding_status", "hpc_discover_environment",
                    "hpc_configure_profile", "hpc_verify_connection"}


class API(SubmissionMethods, JobMethods):
    def __init__(self, config_path=None, *, context=None, transport_factory=None, approval_verifier=None,
                 job_authorizer=None, profile_store=None, discovery_provider=None):
        self.config = Config(config_path)
        self.context = context or Context.local()
        self.transport_factory = transport_factory
        self.approval_verifier = approval_verifier
        self.job_authorizer = job_authorizer
        self.profile_store = profile_store
        self.discovery_provider = discovery_provider

    def tools(self):
        return copy.deepcopy(TOOLS)

    def _profile(self, name):
        return self.config.profile(name, self.context)

    def _transport(self, profile):
        if (self.config.mode == "shared" or self.context.provider != "local") and self.transport_factory is None:
            raise RequestError("IDENTITY_PROVIDER_REQUIRED", "Shared mode needs an authenticated credential/transport adapter")
        return (self.transport_factory or OpenSSHTransport)(profile)

    @contextmanager
    def _connected(self, profile):
        transport = self._transport(profile)
        try:
            with executor.bind_transport(transport):
                who = executor.run_ssh(profile.ssh_alias, "whoami", profile.timeout("ssh", 120))
                if who.returncode:
                    detail = (who.stderr or who.stdout or "").lower()
                    if any(key in detail for key in ("host key verification failed", "remote host identification has changed",
                                                     "no matching host key")):
                        raise RequestError("HOST_KEY_UNTRUSTED", "Verify the host-key fingerprint with the HPC operator, then trust it in your own known_hosts")
                    if "permission denied" in detail:
                        raise RequestError("NEEDS_CREDENTIALS", "Set up key-based SSH login once in your own terminal; passwords are never accepted here")
                    raise RequestError("CONNECTION_FAILED", "SSH connection failed; check the login address, port, account and network")
                if who.stdout.strip() != profile.linux_user:
                    raise RequestError("IDENTITY_MISMATCH", "SSH account does not match the authorized profile")
                yield transport
        finally:
            transport.close()

    def _binding(self, profile):
        transport = self._transport(profile)
        try:
            return self.config.digest({"profile": profile.binding(), "connection": transport.binding()})
        finally:
            transport.close()

    def _capabilities(self):
        return {
            "profile_store": "host-adapter" if self.profile_store is not None else "local-database",
            "discovery": "host-adapter" if self.discovery_provider is not None else "local-ssh",
            "transport": "host-adapter" if self.transport_factory is not None else "openssh",
            "password_input": "local terminal only; never a tool argument",
        }

    def _profile_store(self):
        if (self.config.mode == "shared" or self.context.provider != "local") and self.profile_store is None:
            raise RequestError("IDENTITY_PROVIDER_REQUIRED", "Shared onboarding requires a trusted profile_store adapter")
        return self.profile_store

    def _onboarding_error(self, operation, exc):
        next_action = None
        if exc.code in {"NEEDS_REGISTRATION", "NEEDS_CREDENTIALS"}:
            next_action = {"type": "provide_fields", "tool": "hpc_configure_profile",
                           "fields": [{"name": "login_host"}, {"name": "account"}, {"name": "workspace_root"}],
                           "instruction": "提供登录地址和账号；密码只在你自己的终端输入"}
        elif exc.code == "HOST_KEY_UNTRUSTED":
            next_action = {"type": "trust_host_key",
                           "instruction": "向 HPC 运营方核对主机指纹后，在你自己的 known_hosts 中信任它；不自动接受未知主机"}
        elif exc.code == "IDENTITY_MISMATCH":
            next_action = {"type": "fix_account", "tool": "hpc_configure_profile",
                           "instruction": "SSH 实际账号与配置不一致，请核对集群账号"}
        elif exc.code == "CONNECTION_FAILED":
            next_action = {"type": "check_network",
                           "instruction": "检查登录地址、端口、VPN/堡垒机和网络后重试"}
        elif exc.code == "IDENTITY_PROVIDER_REQUIRED":
            next_action = {"type": "contact_host_operator",
                           "instruction": "共享宿主必须提供可信身份/凭据/profile 适配器"}
        elif exc.code == "PRIVATE_STATE_REQUIRED":
            next_action = {"type": "configure_state_directory",
                           "instruction": "本机禁止写默认状态目录：在私有配置的 [storage] state_directory 指定可写且私有的目录后重试",
                           "example": "[storage]\nstate_directory = \"D:\\\\private\\\\hpcbridge-state\""}
        elif exc.code == "NEEDS_ABSOLUTE_EXECUTABLE":
            next_action = {"type": "resolve_absolute_executable", "tool": "hpc_check_environment",
                           "instruction": "先调用 hpc_check_environment，使用返回的 resolved_paths 绝对路径；裸命令不会被提交"}
        elif exc.code == "SCRIPT_EXECUTABLE_MISMATCH":
            next_action = {"type": "fix_script",
                           "instruction": "脚本文本必须包含声明的绝对可执行路径，例如 /usr/abaqus2022/SIMULIA/Commands/abaqus"}
        elif exc.code == "ENVIRONMENT_CHECK_REQUIRED":
            next_action = {"type": "check_environment_and_repeat_preflight", "tool": "hpc_check_environment",
                           "instruction": "用绝对可执行路径重新检查环境，再重新预检"}
        return envelope(operation, False, exc.code.lower(), error={"code": exc.code, "message": str(exc)},
                        next_action=next_action)

    def _discover(self, args):
        profile = None
        try:
            profile = self._profile(args["profile"])
        except RequestError as exc:
            if args["profile"] != "default" or exc.code not in {"NEEDS_REGISTRATION"}:
                return self._onboarding_error("discover_environment", exc)
        if self.discovery_provider is not None:
            value = self.discovery_provider.discover(self.context, profile, args["executables"])
            return envelope("discover_environment", True, "discovered", {"discovery": value})
        if profile is None:
            value = onboarding.local_discovery()
            return envelope("discover_environment", True, "partial", {"discovery": value},
                warnings=["Only local SSH candidates were available; remote probes require a configured profile"],
                next_action={"type": "provide_fields", "tool": "hpc_configure_profile",
                             "fields": [{"name": "login_host"}, {"name": "account"}, {"name": "workspace_root"}]})
        with self._connected(profile):
            value = onboarding.remote_discovery(profile,
                lambda command, timeout=30: executor.run_ssh(profile.ssh_alias, command, timeout),
                args["executables"])
        binding = self._binding(profile)
        onboarding.save_discovery(self.config, binding, value)
        return envelope("discover_environment", True, "discovered", {"discovery": value})

    def _verify(self, args):
        name = args["profile"]
        try:
            profile = self._profile(name)
        except RequestError as exc:
            return self._onboarding_error("verify_connection", exc)
        try:
            with self._connected(profile) as transport:
                checks = onboarding.verify_checks(profile,
                    lambda command: executor.run_ssh(profile.ssh_alias, command, profile.timeout("ssh", 120)))
                identity_files = getattr(transport, "identity_files", None)
                if callable(identity_files):
                    try:
                        values = identity_files()
                        checks["credentials"] = {"identity_files": values,
                            "existing": [item["path"] for item in values
                                         if isinstance(item, dict) and item.get("exists")],
                            "note": "仅返回本机 SSH 候选密钥路径及是否存在，不读取私钥内容；existing 为实际可用密钥"}
                    except Exception:
                        checks["credentials"] = {"identity_files": [], "existing": [], "note": "无法枚举 SSH 密钥路径"}
        except RequestError as exc:
            return self._onboarding_error("verify_connection", exc)
        if checks["verified"]:
            store.mark_profile_verified(self.context.principal_id, name, self.config.digest(profile.binding()))
        return envelope("verify_connection", checks["verified"], "verified" if checks["verified"] else "unverified",
            {"profile": name, "checks": checks, "native_verified": checks["verified"],
             "connection": {"login_host": profile.login_host or None, "port": profile.port, "account": profile.linux_user},
             "workspace": {"local": str(profile.workspace), "local_posix": profile.workspace.as_posix(),
                           "remote": profile.remote_root}},
            next_action=None if checks["verified"] else
            {"type": "check_environment", "tool": "hpc_check_environment",
             "instruction": "接入已通，但账号/工作区校验未通过；按 checks 中的原因修复后重试"})

    def call(self, name, arguments=None):
        profile = None
        try:
            if name not in TOOL_MAP:
                raise RequestError("INVALID_ARGUMENTS", "Unknown operation")
            if self.config.mode == "shared" and self.context.provider == "local" and name not in {
                    "hpc_runtime_info", "hpc_list_software", "hpc_onboarding_status"}:
                raise RequestError("IDENTITY_PROVIDER_REQUIRED", "A trusted channel identity is required for shared operations")
            schema = TOOL_MAP[name]["inputSchema"]
            args = validate({} if arguments is None else arguments, schema["properties"], schema["required"])
            with store.bind_database(self.config.state / "jobs.sqlite3"):
                if "profile" in args and name not in ONBOARDING_TOOLS:
                    profile = self._profile(args["profile"])
                if name not in {"hpc_runtime_info", "hpc_onboarding_status", "hpc_list_software", "hpc_inspect_input"}:
                    self.config.ensure_state()
                result = self._dispatch(name.removeprefix("hpc_"), args, profile)
            result["operation"] = name
            result["request_id"] = uuid.uuid4().hex
            return policy.redact(result, profile)
        except Exception as exc:
            code = getattr(exc, "code", "REQUEST_FAILED")
            message = str(exc) if isinstance(exc, RequestError) else "Operation failed; consult the private diagnostic reference"
            diagnostic = None
            if self.config.path.is_file() and not (self.config.mode == "shared" and self.context.provider == "local"):
                try:
                    self.config.ensure_state()
                    directory = self.config.state / "errors"
                    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
                    diagnostic = uuid.uuid4().hex
                    (directory / (diagnostic + ".json")).write_text(json.dumps({"principal": self.context.principal_id,
                        "operation": name, "type": type(exc).__name__, "error": policy.redact(str(exc), profile)}, ensure_ascii=False), encoding="utf-8")
                except (OSError, RequestError):
                    diagnostic = None
            next_action = None
            if code in {"NEEDS_REGISTRATION", "NEEDS_CREDENTIALS", "IDENTITY_PROVIDER_REQUIRED"}:
                next_action = {"type": "configure_identity", "portal_url": self.config.portal_url or None,
                    "instruction": "Register at the official HPC Portal; configure SSH credentials/host trust outside chat"}
            if code == "NEEDS_SOFTWARE_CONFIGURATION":
                next_action = {"type": "generate_submission_draft", "instruction": "Verify software/environment, then provide script_text; no arbitrary SSH execution"}
            elif code == "NEEDS_ABSOLUTE_EXECUTABLE":
                next_action = {"type": "resolve_absolute_executable", "tool": "hpc_check_environment",
                               "instruction": "先调用 hpc_check_environment，使用返回的 resolved_paths 绝对路径；裸命令不会被提交"}
            elif code == "SCRIPT_EXECUTABLE_MISMATCH":
                next_action = {"type": "fix_script",
                               "instruction": "脚本文本必须包含声明的绝对可执行路径，例如 /usr/abaqus2022/SIMULIA/Commands/abaqus"}
            elif code == "ENVIRONMENT_CHECK_REQUIRED":
                next_action = {"type": "check_environment_and_repeat_preflight", "tool": "hpc_check_environment",
                               "instruction": "用绝对可执行路径重新检查环境，再重新预检"}
            elif code == "PRIVATE_STATE_REQUIRED":
                next_action = {"type": "configure_state_directory",
                               "instruction": "本机禁止写默认状态目录：在私有配置的 [storage] state_directory 指定可写且私有的目录后重试"}
            return envelope(name, False, code.lower(), error={"code": code, "message": policy.redact(message, profile),
                                                             "diagnostic_ref": diagnostic}, next_action=next_action)

    def _dispatch(self, operation, args, profile):
        if operation == "runtime_info":
            names = []
            if not (self.config.mode == "shared" and self.context.provider == "local"):
                names = sorted(self.config.profiles_for(self.context))
            states = []
            for profile_name in names:
                try:
                    self._profile(profile_name)
                    states.append({"name": profile_name, "status": "configured_not_connection_verified"})
                except RequestError as exc:
                    states.append({"name": profile_name, "status": exc.code.lower()})
            configured = any(value["status"] == "configured_not_connection_verified" for value in states)
            status = "identity_provider_required" if self.config.mode == "shared" and self.context.provider == "local" else "configured" if configured else "needs_registration"
            next_action = ({"type": "onboarding_status", "tool": "hpc_onboarding_status",
                            "instruction": "首次接入请先调用 hpc_onboarding_status，按 next_action 逐步完成"}
                           if not configured else
                           {"type": "check_environment", "tool": "hpc_check_environment"})
            return envelope(operation, True, status,
                {"principal_ref": self.context.principal_id, "mode": self.config.mode, "profiles": states,
                 "capabilities": self._capabilities(),
                 "native_verified": False, "credential_storage": "operator SSH configuration, not chat or repository"},
                next_action=next_action)
        if operation == "onboarding_status":
            value = onboarding.status(self.config, self.context, self._capabilities())
            return envelope(operation, True, value["stage"], value["data"], next_action=value["next_action"])
        if operation == "configure_profile":
            value = onboarding.configure(self.config, self.context, self._profile_store(), args)
            warnings = value.pop("warnings", [])
            return envelope(operation, True, "configured", value, warnings=warnings,
                next_action={"type": "verify_connection", "tool": "hpc_verify_connection",
                             "instruction": "运行只读校验：主机信任、账号匹配、远程工作区"})
        if operation == "discover_environment":
            return self._discover(args)
        if operation == "verify_connection":
            return self._verify(args)
        if operation == "monitor_status":
            from .supervisor import status
            return envelope(operation, True, "queried", status(self.config) if self.context.provider == "local" else {"active": None, "host_managed": True})
        if operation == "notification_status":
            entries = []
            for path in (self.config.state / "outbox").glob("*.json"):
                event = json.loads(path.read_text(encoding="utf-8"))
                if event["principal"] == self.context.principal_id:
                    entries.append({key: event[key] for key in ("event_id", "submission_id", "delivered", "attempts")})
            return envelope(operation, True, "queried", {"events": entries, "default_channel": "local outbox; remote delivery requires a trusted sink"})
        if operation == "list_software":
            return envelope(operation, True, "ok", {"software": [{"name": name, "version": value.get("version", "unknown")}
                for name, value in self.config.data.get("software", {}).items()]})
        if operation == "inspect_input":
            path = policy.input_file(args["local_path"], profile, self.config.state)
            return envelope(operation, True, "requires_selection", {**software.inspect_header(path),
                "local_path": str(path), "local_path_posix": path.as_posix()})
        if operation == "check_environment":
            return self._check_environment(profile, args)
        if operation == "upload_file":
            path = policy.input_file(args["local_path"], profile, self.config.state)
            remote = args["remote_dir"] or profile.remote_root.rstrip("/") + "/uploads/Upload_" + uuid.uuid4().hex
            expected = policy.digest(path)
            with self._connected(profile):
                result = upload.upload_file(profile.ssh_alias, path, profile, remote)
                checksum = executor.run_ssh(profile.ssh_alias, "sha256sum -- " + executor._quote(result["remote_path"]))
                if checksum.returncode or not checksum.stdout.split() or checksum.stdout.split()[0] != expected or policy.digest(path) != expected:
                    raise RequestError("UPLOAD_UNCERTAIN", "Upload bytes could not be confirmed; do not blindly repeat")
            return envelope(operation, True, "uploaded", {"file_name": path.name,
                "local_path": str(path), "local_path_posix": path.as_posix(),
                "size_bytes": result["size_bytes"], "remote_path": result["remote_path"],
                "submitted": False, "sha256": expected, "notification_registered": False})
        if operation == "prepare_job":
            return self._prepare(args, profile)
        if operation == "submit_job":
            return self._submit(args)
        if operation == "resume_submission":
            record = self._record(args["submission_id"])
            if args["confirmed"] is not True:
                return envelope(operation, True, "requires_confirmation", {"submission_id": record["id"], "scope": "restore the same approved batch only"})
            self._approve(json.loads(record["inputs"]), args["confirmation_ref"], "resume")
            return self._run(record)
        if operation == "submission_result":
            result = self._result(self._record(args["submission_id"]))
            result["success"] = True  # A successful query is not proof the calculation succeeded.
            return result
        if operation == "list_jobs":
            if not 1 <= args["limit"] <= 200:
                raise RequestError("INVALID_ARGUMENTS", "limit must be in 1..200")
            with store.connect() as conn:
                ids = [row[0] for row in conn.execute("SELECT id FROM submissions WHERE owner=? ORDER BY created DESC LIMIT ?", (self.context.principal_id, args["limit"]))]
            return envelope(operation, True, "ok", {"submissions": [self._result(self._record(sid))["data"] for sid in ids]})
        if operation == "user_jobs":
            return self._user_jobs(profile)
        if operation == "job_status":
            self._check_job_access(profile, args["job_id"], "query")
            with self._connected(profile):
                result = self._query_owned(profile, args["job_id"])
            return envelope(operation, True, "queried", {**result, "solver_status": "unknown"})
        if operation == "control_job":
            control.validate_request(args["job_id"], args["action"], args["confirmed"])
            self._check_job_access(profile, args["job_id"], args["action"])
            fingerprint = self.config.digest({"binding": self._binding(profile), "job_id": args["job_id"], "action": args["action"]})
            if args["action"] in {"cancel", "delete"}:
                if not args["confirmed"]:
                    with self._connected(profile):
                        result = control.control_job(profile.ssh_alias, args["job_id"], args["action"], profile.linux_user,
                            confirmed=False, timeout=profile.timeout("ssh", 120))
                    if result.get("requires_confirmation"):
                        result.update(store.issue_control_approval(self.context.principal_id, self.context.session_id, fingerprint))
                    result["approval_fingerprint"] = fingerprint
                    return envelope(operation, result["success"], result["status"], result)
                if not store.consume_control_approval(args.get("confirmation_token"), self.context.principal_id,
                                                       self.context.session_id, fingerprint):
                    raise RequestError("CONFIRMATION_REQUIRED", "Run cancel/delete preflight and wait for this batch's human confirmation")
                self._approve({"fingerprint": fingerprint}, args["confirmation_ref"], "control")
            with self._connected(profile):
                result = control.control_job(profile.ssh_alias, args["job_id"], args["action"], profile.linux_user,
                    confirmed=args["confirmed"], timeout=profile.timeout("ssh", 120))
            result["approval_fingerprint"] = fingerprint
            return envelope(operation, result["success"], result["status"], result)
        if operation in {"job_log", "download_result"}:
            return self._artifact(operation, args)
        raise RequestError("INVALID_ARGUMENTS", "Unknown operation")
