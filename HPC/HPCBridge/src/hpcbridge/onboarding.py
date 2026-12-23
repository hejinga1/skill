"""Guided first-time onboarding: best-effort discovery, minimal non-secret input.

Users only need a login address and their account; passwords/keys/tokens are
never accepted by these functions. Every probe is optional and may be empty.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import time
from pathlib import Path

from .config import RequestError, normalize_path
from . import store

SECRET_MARKERS = ("PRIVATE KEY-----", "PuTTY-User-Key-File", "BEGIN OPENSSH PRIVATE KEY")
SECRET_FIELDS = ("password", "passwd", "secret", "token", "private_key", "api_key", "access_token")

FIELD_LABELS = {
    "login_host": {"label": "集群登录地址", "example": "hpc.example.edu.cn", "help": "你在浏览器/门户里看到的登录地址，或 SSH 服务器地址"},
    "account": {"label": "你的集群账号", "example": "zhangsan", "help": "门户账号对应的 Linux 用户名，通常是小写"},
    "workspace_root": {"label": "本地计算文件目录", "example": r"D:\work\project", "help": "存放待上传计算文件的本地目录，必须已存在"},
}


def _item(config, context, name):
    return config._stored_profile(name, context) or config._toml_profile(name)


def _missing(item):
    values = []
    if not (item.get("account") or item.get("linux_user")):
        values.append("account")
    if not (item.get("ssh_alias") or item.get("login_host")):
        values.append("login_host")
    if not item.get("workspace_root"):
        values.append("workspace_root")
    return [{"name": key, **FIELD_LABELS[key]} for key in values]


def _action(kind, **values):
    return {"type": kind, **values}


def _provide_action(missing):
    return _action("provide_fields", tool="hpc_configure_profile", fields=missing,
                   instruction="只提供登录地址和账号；密码只在你自己的终端输入，绝不发到聊天、工具参数或配置文件。",
                   secret_policy="password/key/token are never accepted by any hpc_* tool")


def _readiness(config, context, name, item):
    missing = _missing(item)
    base = {"name": name, "ready": False}
    if missing:
        return {**base, "stage": "needs_input", "missing": missing, "next_action": _provide_action(missing)}
    try:
        profile = config.resolve_profile(name, {**item, "owner": item.get("owner") or context.principal_id}, context)
        binding = config.digest(profile.binding())
        try:
            verified = store.profile_verified(context.principal_id, name, binding)
        except (OSError, RuntimeError, ValueError):
            verified = False
    except RequestError as exc:
        stage = "invalid_configuration" if exc.code == "INVALID_CONFIGURATION" else exc.code.lower()
        return {**base, "stage": stage, "code": exc.code, "message": str(exc),
                "next_action": _action("fix_configuration", tool="hpc_configure_profile",
                                       fields=_missing(item), message=str(exc))}
    summary = {"login_host": profile.login_host or None, "account": profile.linux_user,
               "port": profile.port, "remote_workshop": profile.remote_root,
               "workspace": str(profile.workspace), "workspace_posix": profile.workspace.as_posix()}
    ready = _action("prepare_job", tool="hpc_prepare_job",
                    instruction="把求解器的输入文件放进工作区，并说明软件名称/可执行程序/module 与资源；随后预检并等待本次人工确认。",
                    required_inputs=["input_files（工作区内的求解器输入文件）", "software 或 script_text（软件/命令）",
                                     "executables/modules（未配置软件时显式提供）", "resources（CPU/内存/时间）"],
                    hint="不知道软件入口时先调用 hpc_inspect_input 和 hpc_check_environment；不要猜集群路径。")
    return {**base, "ready": verified, "stage": "verified" if verified else "configured",
            "binding": binding, "summary": summary,
            "next_action": ready if verified else
            _action("verify_connection", tool="hpc_verify_connection",
                    instruction="验证主机信任、账号匹配和工作区，再进入可提交状态。")}


def status(config, context, capabilities):
    if config.mode == "shared" and context.provider == "local":
        return {"stage": "identity_provider_required", "data": {
            "mode": config.mode, "capabilities": capabilities,
            "profiles": [], "native_verified": False},
            "next_action": _action("contact_host_operator",
                                   instruction="共享宿主必须由可信接入方提供身份、凭据和 profile 适配器。")}
    items = config.profiles_for(context)
    if not items:
        missing = [{"name": key, **FIELD_LABELS[key]} for key in ("login_host", "account", "workspace_root")]
        return {"stage": "needs_registration", "data": {
            "mode": config.mode, "capabilities": capabilities, "profiles": [],
            "native_verified": False}, "next_action": _provide_action(missing)}
    profiles = [_readiness(config, context, name, item) for name, item in sorted(items.items())]
    chosen = next((value for value in profiles if value["name"] == "default"), profiles[0])
    return {"stage": chosen["stage"], "data": {
        "mode": config.mode, "capabilities": capabilities, "profiles": profiles,
        "native_verified": False, "profile": chosen["name"]},
        "next_action": chosen["next_action"]}


def _ssh_aliases(limit=20):
    path = Path.home() / ".ssh" / "config"
    aliases = []
    if path.is_file():
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            text = ""
        for line in text.splitlines():
            match = re.match(r"\s*Host\s+(.+)", line, re.I)
            if not match:
                continue
            for alias in match.group(1).split():
                if alias.startswith("!") or any(c in alias for c in "*?") or alias in aliases:
                    continue
                aliases.append(alias)
                if len(aliases) >= limit:
                    break
            if len(aliases) >= limit:
                break
    return aliases


def _ssh_g(alias):
    from .transport import _openssh_env, _openssh_executable
    try:
        result = subprocess.run([_openssh_executable("ssh"), "-G", alias], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", env=_openssh_env(), timeout=5)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"alias": alias, "resolved": False, "reason": type(exc).__name__}
    if result.returncode:
        return {"alias": alias, "resolved": False, "reason": "ssh -G failed"}
    values = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition(" ")
        if key in {"hostname", "user", "port"}:
            values.setdefault(key, value)
    try:
        port = int(values.get("port", "22"))
    except ValueError:
        port = 22
    return {"alias": alias, "resolved": bool(values.get("hostname")), "host": values.get("hostname"),
            "account": values.get("user"), "port": port}


def local_discovery():
    aliases = _ssh_aliases()
    entries = [_ssh_g(alias) for alias in aliases]
    return {"scope": "local", "available": bool(entries), "ssh_aliases": entries,
            "reason": None if entries else "no usable Host entries in the current user's SSH config"}


def _probe(run, command, timeout=30):
    try:
        reply = run(command, timeout)
    except Exception as exc:
        return {"available": False, "reason": type(exc).__name__}
    if reply.returncode:
        detail = (reply.stderr or reply.stdout or "").strip()
        return {"available": False, "reason": (detail[:300] or "command failed")}
    return {"available": True, "value": (reply.stdout or "").strip()}


def _lines(value, limit=300):
    return [line.strip() for line in str(value or "").splitlines() if line.strip()][:limit]


def remote_discovery(profile, run, executables=()):
    who = _probe(run, "whoami")
    home = _probe(run, 'printf %s "$HOME"')
    scheduler = _probe(run, "command -v sbatch >/dev/null && command -v squeue >/dev/null && command -v sacct >/dev/null && echo ok")
    version = _probe(run, "sinfo --version 2>/dev/null || sbatch --version 2>/dev/null")
    partitions = _probe(run, "sinfo -h -o '%P|%a|%l|%D' 2>/dev/null | head -n 100")
    modules = _probe(run, "bash -lc 'command -v module >/dev/null 2>&1 && module -t avail 2>&1 | head -n 300'")
    found = []
    for name in executables:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_./+-]+", name):
            found.append({"name": name, "available": False, "reason": "invalid name"})
            continue
        probe = _probe(run, "command -v " + shlex.quote(name) + " >/dev/null && echo ok")
        batch = _probe(run, "env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin bash -c "
                       + shlex.quote("command -v " + name + " >/dev/null") + " && echo ok")
        found.append({"name": name, "available": probe["available"], "reason": probe.get("reason"),
                      "batch_available": batch["available"], "batch_reason": batch.get("reason")})
    parsed_partitions = []
    if partitions["available"]:
        for line in _lines(partitions["value"], 100):
            row = line.split("|")
            if len(row) == 4:
                parsed_partitions.append({"partition": row[0].rstrip("*"), "status": row[1],
                                          "time_limit": row[2], "nodes": row[3]})
    parsed_modules = []
    if modules["available"]:
        for line in _lines(modules["value"], 300):
            if not line.startswith(("/", ":", "-")) and " " not in line:
                parsed_modules.append(line)
    return {
        "scope": "remote", "identity": who, "home": home, "scheduler": scheduler,
        "slurm_version": version, "partitions": parsed_partitions, "modules": parsed_modules,
        "executables": found,
        "notes": ["Discovery is best-effort; an empty list means ask the user or HPC operator",
                  "Partition/module/license availability is not proof a solver run will succeed"],
    }


def save_discovery(config, binding, value):
    directory = config.state / "onboarding"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / (config.digest({"binding": binding}) + ".json")
    path.write_text(json.dumps({"checked_at": time.time(), **value}, ensure_ascii=False), encoding="utf-8")
    return path.name


def load_discovery(config, binding):
    path = config.state / "onboarding" / (config.digest({"binding": binding}) + ".json")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _reject_secrets(fields):
    for key, value in fields.items():
        if any(marker in key.lower() for marker in SECRET_FIELDS):
            raise RequestError("INVALID_ARGUMENTS", "Credentials are never accepted by onboarding tools")
        text = str(value or "")
        if any(marker in text for marker in SECRET_MARKERS):
            raise RequestError("SENSITIVE_CONTENT", "Private key material is not accepted; configure credentials outside chat")
        if any(re.match(r"(?i)^\s*(password|passwd|secret|token)\s*[:=]", line) for line in text.splitlines()):
            raise RequestError("SENSITIVE_CONTENT", "Do not send passwords or tokens to onboarding tools")


def configure(config, context, adapter, args):
    workspace, repaired = normalize_path(str(args.get("workspace_root") or ""), "workspace_root")
    fields = {
        "login_host": str(args.get("login_host") or "").strip(),
        "port": args.get("port", 22),
        "account": str(args.get("account") or "").strip(),
        "ssh_alias": str(args.get("ssh_alias") or "").strip(),
        "workspace_root": workspace,
        "remote_workshop": str(args.get("remote_workshop") or "~/workshop").strip(),
        "proxy_jump": str(args.get("proxy_jump") or "").strip(),
    }
    _reject_secrets(fields)
    name = args.get("profile", "default")
    profile = config.resolve_profile(name, {**fields, "owner": context.principal_id}, context)
    persisted = {**fields, "workspace_root": str(profile.workspace)}
    try:
        if adapter is not None:
            stored = adapter.put_profile(context, name, persisted)
        else:
            stored = store.put_profile(context.principal_id, name, persisted)
    except OSError as exc:
        raise RequestError("PRIVATE_STATE_REQUIRED",
            "Private state directory is not writable in this environment; set [storage] state_directory to a writable private path") from exc
    warnings = []
    if repaired:
        warnings.append("路径中的转义已被还原为反斜杠；以下 workspace 是实际使用路径")
    return {"profile": name, "stage": "configured", "binding": config.digest(profile.binding()),
            "fields": {key: persisted[key] for key in ("login_host", "account", "port", "remote_workshop")},
            "workspace": str(profile.workspace), "workspace_posix": profile.workspace.as_posix(),
            "stored_by": "host-adapter" if adapter is not None else "local-database",
            "native_verified": False, "stored": bool(stored), "warnings": warnings}


def verify_checks(profile, run):
    def check(command):
        try:
            reply = run(command)
        except Exception as exc:
            return None, type(exc).__name__
        if reply.returncode:
            return None, (reply.stderr or reply.stdout or "").strip()[:300] or "command failed"
        return (reply.stdout or "").strip(), None
    who, who_error = check("whoami")
    home, home_error = check('printf %s "$HOME"')
    scheduler, scheduler_error = check("command -v sbatch >/dev/null && command -v squeue >/dev/null && command -v sacct >/dev/null && echo ok")
    remote = profile.remote_root
    if home and remote.startswith("~"):
        remote = home + remote[1:]
    workspace, workspace_error = check(
        "p=" + shlex.quote(remote) + "; if test -e \"$p\"; then "
        "if test -w \"$p\"; then echo writable; else echo not-writable; fi; else echo absent; fi")
    ok = who == profile.linux_user
    return {
        "identity": {"verified": ok, "account": who, "reason": who_error if not ok else None},
        "home": {"path": home, "reason": home_error},
        "scheduler": {"available": scheduler == "ok", "reason": scheduler_error},
        "remote_workshop": {"status": workspace, "reason": workspace_error},
        "verified": bool(ok and home and not home_error),
    }
