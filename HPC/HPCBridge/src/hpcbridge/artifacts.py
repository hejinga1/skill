"""Bounded reads of owned artifacts; never use arbitrary remote paths from a model."""
import base64
import json
from pathlib import PurePosixPath
import re
import shlex

from .config import RequestError
from .kernel import executor
from .policy import SECRET_NAMES


def relative_path(value):
    if not isinstance(value, str) or not value or PurePosixPath(value).is_absolute() or ".." in value.split("/") or any(c in value for c in "\r\n\x00\\"):
        raise RequestError("FORBIDDEN_ARTIFACT", "Use a relative file inside the owned submission directory")
    if any(part.lower() in {".ssh", "credentials"} or part.startswith(".hermes-") for part in value.split("/")) or PurePosixPath(value).name in SECRET_NAMES or PurePosixPath(value).name.startswith(".env"):
        raise RequestError("SENSITIVE_FILE", "Credential/internal receipt paths are not result artifacts")
    return PurePosixPath(value).as_posix()


def read(profile, directory, relative, lines=100, metadata=False):
    relative = relative_path(relative)
    if type(lines) is not int or not 1 <= lines <= 2000:
        raise RequestError("INVALID_ARGUMENTS", "lines must be in 1..2000")
    code = r'''
import hashlib, json, os, pathlib, re, sys
root = pathlib.Path(sys.argv[1]); p = root.joinpath(*sys.argv[2].split('/'))
current = root
if root.is_symlink(): raise RuntimeError('root symlink')
for part in sys.argv[2].split('/'):
    current = current / part
    if current.is_symlink(): raise RuntimeError('artifact symlink')
if not p.is_file() or os.path.commonpath([str(root.resolve()), str(p.resolve())]) != str(root.resolve()): raise RuntimeError('outside owned result directory')
if p.stat().st_uid != os.getuid(): raise RuntimeError('artifact owner differs from SSH user')
with p.open('rb') as stream:
    header = stream.read(8192)
    if b'PRIVATE KEY-----' in header or header.startswith(b'PuTTY-User-Key-File'): raise RuntimeError('sensitive artifact')
    if sys.argv[4] == 'metadata':
        h = hashlib.sha256(); stream.seek(0)
        for chunk in iter(lambda: stream.read(1048576), b''): h.update(chunk)
        print(json.dumps({'sha256':h.hexdigest(), 'size_bytes':p.stat().st_size}))
    else:
        stream.seek(max(0,p.stat().st_size-512000)); text=stream.read().decode('utf-8','replace')
        if 'PRIVATE KEY-----' in text: text='[sensitive content omitted]'
        text=re.sub(r'(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token)\s*[:=]\s*[^\s,;]+',r'\1=[redacted]',text)
        print(json.dumps({'text':'\n'.join(text.splitlines()[-int(sys.argv[3]):]), 'bounded_bytes':512000}))
'''
    command = "python3 -c " + shlex.quote(code) + " " + " ".join(shlex.quote(str(x)) for x in (directory, relative, lines, "metadata" if metadata else "log"))
    result = executor.run_ssh(profile.ssh_alias, command, profile.timeout("ssh", 120))
    if result.returncode:
        raise RequestError("ARTIFACT_UNAVAILABLE", "Cannot verify/read the owned artifact; no unsafe fallback")
    return json.loads(result.stdout)


FAILURE_STATES = {"FAILED", "CANCELLED", "TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL",
                  "BOOT_FAIL", "DEADLINE", "PREEMPTED", "REVOKED"}

FAILURE_RULES = (
    ("environment_command", ("command not found",)),
    ("environment_module", ("modulecmd", "modulefile", "unable to locate a module")),
    ("license", ("license", "licensing", "token checkout")),
    ("mpi", ("mpirun", "mpiexec", "host list", "mpi error")),
    ("resources", ("out of memory", "oom-kill", "oom_kill", "oom kill")),
    ("permission", ("permission denied",)),
    ("input_missing", ("cannot open", "no such file or directory", "unable to open")),
)

FAILURE_ACTIONS = {
    "environment_command": {"type": "resolve_absolute_executable", "tool": "hpc_check_environment",
                            "instruction": "使用 hpc_check_environment 返回的 resolved_paths 绝对路径，重新检查环境并预检"},
    "environment_module": {"type": "configure_environment",
                           "instruction": "Module 不可用；改用绝对路径或确认 module 初始化/名称后重新检查环境"},
    "license": {"type": "contact_hpc_administrator", "instruction": "许可证/token 不足，联系 HPC 管理员确认容量"},
    "mpi": {"type": "verify_mpi_mapping", "instruction": "核对多节点/MPI host list 与 Slurm 分配"},
    "resources": {"type": "increase_resources", "instruction": "提高内存/时间或减少并行规模"},
    "permission": {"type": "check_permissions", "instruction": "检查工作区/文件权限"},
    "input_missing": {"type": "check_input_files", "instruction": "确认输入文件名、路径和上传完整性"},
}


def classify_failure(text, scheduler):
    parts = str((scheduler or {}).get("scheduler_status") or "unknown").split()
    state = parts[0].rstrip("+") if parts else "unknown"
    if state not in FAILURE_STATES:
        return {"categories": [], "evidence": [], "next_action": None}
    lines = str(text or "").splitlines()
    categories, evidence = [], []
    for category, words in FAILURE_RULES:
        matches = [line.strip()[:300] for line in lines
                   if any(word in line.lower() for word in words)]
        if matches:
            categories.append(category)
            evidence.extend(matches[:2])
    unique = list(dict.fromkeys(evidence))[:5]
    action = FAILURE_ACTIONS[categories[0]] if categories else None
    return {"categories": categories, "evidence": unique, "next_action": action}


def diagnose(text, rules, scheduler):
    normalized = text.upper()
    negative = [word for word in rules.get("failure_markers", []) if isinstance(word, str) and word and word.upper() in normalized]
    if negative:
        return {"solver_status": "failed", "certainty": "configured_marker", "evidence": negative,
                "result_validation": "not_run", "failure_evidence": classify_failure(text, scheduler)}
    categories = {"license": ("LICENSE CHECKOUT", "LICENSE ERROR", "LICENSE SERVER"),
                  "input": ("INPUT ERROR", "FILE NOT FOUND", "NO SUCH FILE"),
                  "numerical": ("DIVERGENCE", "NOT CONVERGED", "NEGATIVE VOLUME"),
                  "environment": ("COMMAND NOT FOUND", "MPI ERROR", "MODULE NOT FOUND")}
    hints = [category for category, words in categories.items() if any(word in normalized for word in words)]
    positives = [word for word in rules.get("success_markers", []) if isinstance(word, str) and word and word.upper() in normalized]
    parts = str(scheduler.get("scheduler_status") or "unknown").split()
    state = parts[0].rstrip("+") if parts else "unknown"
    passed = bool(positives) and not hints and state == "COMPLETED" and scheduler.get("exit_code") == "0:0"
    return {"solver_status": "passed" if passed else "unknown", "certainty": "configured_marker" if passed else "unconfirmed",
            "evidence": positives if passed else [], "possible_categories": hints, "result_validation": "not_run",
            "failure_evidence": classify_failure(text, scheduler)}
