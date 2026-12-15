"""Owner-scoped Slurm control; never deletes files, accounting or local ledgers."""
from __future__ import annotations

import re
import shlex

from .executor import HpcExecutionError, run_ssh

ACTIONS = frozenset({"pause", "resume", "cancel", "delete"})
TERMINAL_STATES = frozenset({"COMPLETED", "CANCELLED", "FAILED", "TIMEOUT", "OUT_OF_MEMORY",
                           "NODE_FAIL", "BOOT_FAIL", "DEADLINE", "PREEMPTED", "REVOKED"})
HELD_REASONS = frozenset({"JobHeldUser", "JobHeldAdmin"})


def validate_request(job_id, action, confirmed=False):
    job_id = str(job_id or "").strip()
    if not re.fullmatch(r"[1-9][0-9]{0,19}", job_id):
        raise HpcExecutionError("job_id 必须是单个正整数作业号；不支持 0、数组、范围或批次 ID")
    if not isinstance(action, str) or action not in ACTIONS:
        raise HpcExecutionError("action 必须是 pause、resume、cancel 或 delete")
    if not isinstance(confirmed, bool):
        raise HpcExecutionError("confirmed 必须是布尔值")
    return job_id, action


def _state(raw):
    return raw.strip().split()[0].rstrip("+") if raw.strip() else ""


def _snapshot(host, job_id, timeout):
    queue = run_ssh(host, f"squeue -h -j {job_id} -o '%i|%100u|%T|%r|%j'", timeout=timeout)
    if queue.returncode != 0:
        raise HpcExecutionError("无法核对活动作业：" + (queue.stderr or queue.stdout).strip())
    lines = queue.stdout.strip().splitlines()
    if lines:
        fields = lines[0].split("|", 4)
        # Do not turn an array/master ID or malformed reply into a bulk operation.
        if len(lines) != 1 or len(fields) != 5 or fields[0].strip() != job_id:
            raise HpcExecutionError("活动作业回执不唯一或不是指定普通作业，不执行控制")
        details = run_ssh(host, f"scontrol -o show job {job_id}", timeout=timeout)
        if details.returncode != 0:
            raise HpcExecutionError("无法核对作业数组属性：" + (details.stderr or details.stdout).strip())
        detail_id = re.search(r"(?:^|\s)JobId=([1-9][0-9]*)(?=\s|$)", details.stdout)
        if detail_id is None or detail_id.group(1) != job_id:
            raise HpcExecutionError("作业详情回执无效，未执行控制")
        detail_owner = re.search(r"(?:^|\s)UserId=([^\s(]+)\([0-9]+\)(?=\s|$)", details.stdout)
        if detail_owner is None or detail_owner.group(1) != fields[1].strip():
            raise HpcExecutionError("作业账户回执不一致，未执行控制")
        if re.search(r"(?:^|\s)(?:ArrayJobId|ArrayTaskId)=", details.stdout):
            raise HpcExecutionError("数组父作业及数组元素不支持单任务控制，未执行控制")
        return {"job_id": job_id, "linux_user": fields[1].strip(), "state": _state(fields[2]),
                "reason": fields[3].strip(), "job_name": fields[4], "active": True}
    history = run_ssh(host,
        f"sacct -X -j {job_id} --format=JobIDRaw%20,User%100,State%40 -P -n", timeout=timeout)
    if history.returncode != 0:
        raise HpcExecutionError("无法核对历史作业：" + (history.stderr or history.stdout).strip())
    records = set()
    for line in history.stdout.strip().splitlines():
        fields = line.split("|")
        if len(fields) >= 3 and fields[0].strip() == job_id:
            records.add((fields[1].strip(), _state(fields[2])))
    if len(records) != 1:
        raise HpcExecutionError(f"作业 {job_id} 不存在、历史未同步或记录不唯一，未执行控制")
    owner, state = records.pop()
    return {"job_id": job_id, "linux_user": owner, "state": state, "reason": "",
            "job_name": "", "active": False}


def _assert_owner(snapshot, user):
    if snapshot["linux_user"] != user or not user:
        raise HpcExecutionError("指定作业不属于当前 SSH 用户，拒绝控制")


def _verified(operation, after):
    if operation == "suspend":
        return after["active"] and after["state"] == "SUSPENDED"
    if operation == "hold":
        return after["active"] and after["state"] == "PENDING" and after["reason"] in HELD_REASONS
    if operation == "resume":
        return after["active"] and after["state"] == "RUNNING"
    if operation == "release":
        return after["active"] and (after["state"] == "RUNNING" or (
            after["state"] == "PENDING" and after["reason"] not in HELD_REASONS))
    return after["state"] == "CANCELLED"


def control_job(host, job_id, action, linux_user="", *, confirmed=False, timeout=60):
    job_id, action = validate_request(job_id, action, confirmed)
    identity = run_ssh(host, "whoami", timeout=timeout)
    user = identity.stdout.strip()
    if identity.returncode != 0 or not user or re.search(r"[\s\x00]", user):
        raise HpcExecutionError("无法确认当前 SSH 用户：" + (identity.stderr or identity.stdout).strip())
    if linux_user and user != linux_user:
        raise HpcExecutionError("SSH 实际账户与当前注册账户不一致，拒绝控制")
    before = _snapshot(host, job_id, timeout)
    _assert_owner(before, user)
    base = {"job_id": job_id, "action": action, "linux_user": user, "job_name": before["job_name"],
            "state_before": before["state"], "reason_before": before["reason"],
            "state_after": before["state"], "reason_after": before["reason"],
            "requires_confirmation": False, "files_deleted": False, "history_deleted": False}

    def unchanged(message):
        return {**base, "success": True, "executed": False, "verified": True,
                "request_accepted": False, "status": "unchanged", "message": message}

    if not before["active"] or before["state"] in TERMINAL_STATES:
        if action in {"cancel", "delete"} and before["state"] in TERMINAL_STATES:
            return unchanged("任务已结束，无活动任务可撤销/删除；计算文件和历史记录保留")
        raise HpcExecutionError("任务不在可控制的活动状态，不能执行该操作；不会重新提交或删除历史")
    if action == "pause":
        if before["state"] == "SUSPENDED":
            return unchanged("任务已经暂停，无需重复操作")
        if before["state"] == "PENDING" and before["reason"] in HELD_REASONS:
            return unchanged("任务已经被挂起，仍在队列中；管理员挂起不能由此工具解除")
        if before["state"] not in {"RUNNING", "PENDING"}:
            raise HpcExecutionError("当前状态不支持暂停，只支持 RUNNING 或 PENDING")
        operation = "suspend" if before["state"] == "RUNNING" else "hold"
        command = f"scontrol {operation} {job_id}"
    elif action == "resume":
        if before["state"] == "PENDING" and before["reason"] == "JobHeldAdmin":
            raise HpcExecutionError("任务由管理员挂起，不能解除；请联系集群管理员")
        if before["state"] == "RUNNING" or (
            before["state"] == "PENDING" and before["reason"] != "JobHeldUser"
        ):
            return unchanged("任务未暂停：运行中的任务保持运行，普通排队任务继续等待资源")
        if before["state"] == "SUSPENDED":
            operation = "resume"
        elif before["state"] == "PENDING" and before["reason"] == "JobHeldUser":
            operation = "release"
        else:
            raise HpcExecutionError("当前状态不支持继续，只支持 SUSPENDED 或用户挂起的 PENDING")
        command = f"scontrol {operation} {job_id}"
    else:
        operation = "cancel"
        command = f"scancel --user {shlex.quote(user)} {job_id}"
        if not confirmed:
            return {**base, "success": True, "executed": False, "verified": False,
                    "request_accepted": False, "requires_confirmation": True,
                    "status": "awaiting_confirmation",
                    "message": "请确认终止此作业；终止后不能直接继续。删除仅移除活动队列任务，不删除文件或历史"}

    try:
        response = run_ssh(host, command, timeout=timeout)
    except Exception as exc:
        return {**base, "success": False, "executed": None, "verified": False,
                "request_accepted": None, "outcome_unknown": True, "status": "unknown",
                "state_after": "", "reason_after": "",
                "command": command, "error": f"控制回执未确认：{exc}；请查询状态，不要自动重试"}
    if response.returncode == 255 or response.returncode < 0:
        return {**base, "success": False, "executed": None, "verified": False,
                "request_accepted": None, "outcome_unknown": True, "status": "unknown",
                "state_after": "", "reason_after": "", "command": command,
                "error": "控制回执未确认：" + ((response.stderr or response.stdout).strip()
                    or "SSH 断链或未返回退出状态") + "；请查询状态，不要自动重试"}
    if response.returncode != 0:
        return {**base, "success": False, "executed": False, "verified": False,
                "request_accepted": False, "status": "rejected", "command": command,
                "state_after": "", "reason_after": "",
                "error": (response.stderr or response.stdout).strip() or "Slurm 拒绝了控制请求"}
    out = {**base, "success": True, "executed": True, "verified": False,
           "request_accepted": True, "command": command, "status": "accepted",
           "state_after": "", "reason_after": "",
           "message": "控制请求已接受，实际状态待确认；不删除计算文件或历史记录"}
    try:
        after = _snapshot(host, job_id, timeout)
        _assert_owner(after, user)
        out.update(state_after=after["state"], reason_after=after["reason"],
                   verified=_verified(operation, after))
        if out["verified"]:
            out.update(status="verified", message="已核对操作后的状态；计算文件和历史记录保留")
    except Exception as exc:
        out["verification_error"] = str(exc)
    return out
