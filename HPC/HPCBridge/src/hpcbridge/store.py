"""Durable submission ledger and notification outbox."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3
import socket
import time
import uuid


class SubmissionBusy(ValueError):
    pass


_DATABASE = ContextVar("hpcbridge_database", default=None)


@contextmanager
def bind_database(path):
    token = _DATABASE.set(Path(path))
    try:
        yield
    finally:
        _DATABASE.reset(token)


def database_path() -> Path:
    path = _DATABASE.get()
    if path is None:
        raise RuntimeError("A caller-scoped database must be bound")
    return path


@contextmanager
def connect():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS submissions (
            id TEXT PRIMARY KEY, request_key TEXT NOT NULL UNIQUE,
            model TEXT NOT NULL, owner TEXT NOT NULL, session_id TEXT NOT NULL,
            host TEXT NOT NULL, remote_root TEXT NOT NULL, inputs TEXT NOT NULL,
            created REAL NOT NULL, lease_until REAL NOT NULL DEFAULT 0,
            lease_owner TEXT NOT NULL DEFAULT '',
            notified INTEGER NOT NULL DEFAULT 0, notification_error TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS submission_approvals (
            token_hash TEXT PRIMARY KEY, owner TEXT NOT NULL, session_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL, request_key TEXT NOT NULL, expires REAL NOT NULL,
            new_submission INTEGER NOT NULL DEFAULT 0, submission_id TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS control_approvals (
            token_hash TEXT PRIMARY KEY, owner TEXT NOT NULL, session_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL, expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS jobs (
            submission_id TEXT NOT NULL, item_id TEXT NOT NULL,
            job_name TEXT NOT NULL, job_id TEXT NOT NULL DEFAULT '',
            remote_path TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
            final TEXT NOT NULL DEFAULT '',
            submission_state TEXT NOT NULL DEFAULT 'unknown',
            PRIMARY KEY(submission_id, item_id)
        );
        CREATE TABLE IF NOT EXISTS profiles (
            owner TEXT NOT NULL, name TEXT NOT NULL,
            login_host TEXT NOT NULL DEFAULT '', port INTEGER NOT NULL DEFAULT 22,
            account TEXT NOT NULL DEFAULT '', ssh_alias TEXT NOT NULL DEFAULT '',
            workspace_root TEXT NOT NULL DEFAULT '', remote_workshop TEXT NOT NULL DEFAULT '~/workshop',
            proxy_jump TEXT NOT NULL DEFAULT '', credential_ref TEXT NOT NULL DEFAULT '',
            verified_binding TEXT NOT NULL DEFAULT '', verified_at REAL NOT NULL DEFAULT 0,
            created REAL NOT NULL, updated REAL NOT NULL,
            PRIMARY KEY(owner, name)
        );
    """)
    if "lease_owner" not in {row[1] for row in conn.execute("PRAGMA table_info(submissions)")}:
        conn.execute("ALTER TABLE submissions ADD COLUMN lease_owner TEXT NOT NULL DEFAULT ''")
    if "submission_state" not in {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}:
        conn.execute("ALTER TABLE jobs ADD COLUMN submission_state TEXT NOT NULL DEFAULT 'unknown'")
    conn.execute("UPDATE jobs SET submission_state='accepted' WHERE job_id<>'' AND submission_state<>'accepted'")
    conn.commit()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _get_or_create(conn, request_key, model, owner, session_id, host, remote_base, inputs):
    row = conn.execute("SELECT * FROM submissions WHERE request_key=?", (request_key,)).fetchone()
    if row:
        return dict(row)
    sid = uuid.uuid4().hex
    prefix = "Job"
    remote = f"{remote_base.rstrip('/')}/{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{sid[:8]}"
    conn.execute("INSERT INTO submissions(id,request_key,model,owner,session_id,host,remote_root,inputs,created) VALUES(?,?,?,?,?,?,?,?,?)",
                 (sid, request_key, model, owner, session_id, host, remote, json.dumps(inputs), time.time()))
    return dict(conn.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone())


def get_or_create(request_key, model, owner, session_id, host, remote_base, inputs):
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        return _get_or_create(conn, request_key, model, owner, session_id, host, remote_base, inputs)


def issue_submission_approval(owner, session_id, fingerprint, new_submission=False, ttl=900):
    import hashlib
    import secrets
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    request_key = fingerprint + (":" + token_hash if new_submission else "")
    expires = time.time() + ttl
    with connect() as conn:
        conn.execute("INSERT INTO submission_approvals(token_hash,owner,session_id,fingerprint,request_key,expires,new_submission) VALUES(?,?,?,?,?,?,?)",
                     (token_hash, owner, session_id, fingerprint, request_key, expires, int(new_submission)))
    return {"confirmation_token": token, "confirmation_expires_at": expires, "confirmation_expires_in": ttl}


def issue_control_approval(owner, session_id, fingerprint, ttl=900):
    import hashlib
    import secrets
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with connect() as conn:
        conn.execute("INSERT INTO control_approvals(token_hash,owner,session_id,fingerprint,expires) VALUES(?,?,?,?,?)",
                     (token_hash, owner, session_id, fingerprint, time.time() + ttl))
    return {"confirmation_token": token, "confirmation_expires_in": ttl}


def consume_control_approval(token, owner, session_id, fingerprint):
    import hashlib
    if not isinstance(token, str) or not token:
        return False
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM control_approvals WHERE token_hash=?", (token_hash,)).fetchone()
        if (row is None or row["owner"] != owner or row["session_id"] != session_id
                or row["fingerprint"] != fingerprint or row["used"] or row["expires"] < time.time()):
            return False
        conn.execute("UPDATE control_approvals SET used=1 WHERE token_hash=?", (token_hash,))
        return True


def approved_submission(token, owner, session_id, fingerprint, model, host, remote_base, inputs, new_submission=False):
    import hashlib
    if not isinstance(token, str) or not token:
        raise ValueError("新增提交模式必须先预检，确认后传 confirmation_token")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        approval = conn.execute("SELECT * FROM submission_approvals WHERE token_hash=?", (token_hash,)).fetchone()
        if (approval is None or approval["owner"] != owner or approval["session_id"] != session_id
                or approval["fingerprint"] != fingerprint or bool(approval["new_submission"]) != new_submission):
            raise ValueError("预检票据的用户、会话、文件内容、配置或重新计算选项不一致")
        if approval["submission_id"]:
            row = conn.execute("SELECT * FROM submissions WHERE id=?", (approval["submission_id"],)).fetchone()
            if row is None:
                raise ValueError("已批准的提交记录不存在，未创建重复批次")
            return dict(row)
        if approval["expires"] < time.time():
            raise ValueError("预检票据已过期，请重新预检并确认")
        record = _get_or_create(conn, approval["request_key"], model, owner, session_id, host, remote_base,
                                {**inputs, "approved": True})
        conn.execute("UPDATE submission_approvals SET submission_id=? WHERE token_hash=?", (record["id"], token_hash))
        return record



@contextmanager
def claim(sid, ttl=10800):
    import psutil
    process = psutil.Process()
    owner = json.dumps([socket.gethostname(), process.pid, process.create_time(), uuid.uuid4().hex])
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT lease_until,lease_owner FROM submissions WHERE id=?", (sid,)).fetchone()
        if row is None:
            raise ValueError("提交批次不存在")
        live = row["lease_until"] > time.time()
        if row["lease_owner"]:
            host, pid, started, _ = json.loads(row["lease_owner"])
            if host == socket.gethostname():
                # An upload may outlive its estimated TTL. On this machine,
                # process identity remains authoritative until release/crash.
                try:
                    live = abs(psutil.Process(pid).create_time() - started) < 0.01
                except psutil.NoSuchProcess:
                    live = False
        claimed = not live
        if claimed:
            conn.execute("UPDATE submissions SET lease_until=?,lease_owner=? WHERE id=?", (time.time() + ttl, owner, sid))
    if not claimed:
        raise SubmissionBusy("同一批作业正在提交，请稍后查询，避免并发重复提交")
    try:
        yield
    finally:
        with connect() as conn:
            conn.execute("UPDATE submissions SET lease_until=0,lease_owner='' WHERE id=? AND lease_owner=?", (sid, owner))


def save_job(sid, item_id, name, job_id="", remote_path="", error="", submission_state=None):
    state = "accepted" if job_id else (submission_state or "unknown")
    if state not in {"prepared", "uploading", "not_submitted", "submitting", "unknown", "accepted"}:
        raise ValueError("非法提交状态")
    with connect() as conn:
        conn.execute("""INSERT INTO jobs(submission_id,item_id,job_name,job_id,remote_path,error,submission_state)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(submission_id,item_id) DO UPDATE SET
            job_name=excluded.job_name,
            job_id=CASE WHEN excluded.job_id<>'' THEN excluded.job_id ELSE jobs.job_id END,
            remote_path=CASE WHEN jobs.job_id<>'' AND excluded.job_id='' THEN jobs.remote_path ELSE excluded.remote_path END,
            error=excluded.error,
            final=CASE WHEN excluded.job_id<>'' AND jobs.job_id<>'' AND excluded.job_id<>jobs.job_id THEN '' ELSE jobs.final END,
            submission_state=CASE WHEN excluded.job_id<>'' OR jobs.job_id<>'' THEN 'accepted' ELSE excluded.submission_state END""",
            (sid, item_id, name, job_id, remote_path, error, state))
        if job_id or state in {"submitting", "unknown"}:
            conn.execute("UPDATE submissions SET notified=0 WHERE id=?", (sid,))


def update_inputs(sid, inputs):
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT inputs FROM submissions WHERE id=?", (sid,)).fetchone()
        if row is None:
            raise ValueError("提交批次不存在")
        old = json.loads(row["inputs"])
        if old.get("fingerprint") != inputs.get("fingerprint"):
            raise ValueError("不能改变已批准输入的指纹")
        if old.get("linux_user") and old["linux_user"] != inputs.get("linux_user"):
            raise ValueError("不能改变已批准批次账户")
        conn.execute("UPDATE submissions SET inputs=? WHERE id=?", (json.dumps(inputs), sid))


def find_request(request_key):
    with connect() as conn:
        row = conn.execute("SELECT * FROM submissions WHERE request_key=?", (request_key,)).fetchone()
        return dict(row) if row else None


PROFILE_FIELDS = ("name", "login_host", "port", "account", "ssh_alias", "workspace_root",
                  "remote_workshop", "proxy_jump", "credential_ref")


def _profile_item(row):
    return {key: row[key] for key in PROFILE_FIELDS if key in row}


def get_profile(owner, name):
    with connect() as conn:
        row = conn.execute("SELECT * FROM profiles WHERE owner=? AND name=?", (owner, name)).fetchone()
        return _profile_item(dict(row)) if row else None


def list_profiles(owner):
    with connect() as conn:
        return {row["name"]: _profile_item(dict(row))
                for row in conn.execute("SELECT * FROM profiles WHERE owner=? ORDER BY name", (owner,))}


def put_profile(owner, name, fields):
    if not isinstance(owner, str) or not owner or not isinstance(name, str) or not name:
        raise ValueError("Profile owner/name must be nonempty")
    if set(fields) - set(PROFILE_FIELDS):
        raise ValueError("Unknown profile field")
    if "name" in fields and fields["name"] != name:
        raise ValueError("Profile name cannot change on update")
    for key, value in fields.items():
        if key == "port":
            continue
        if not isinstance(value, str) or "\x00" in value:
            raise ValueError("Profile fields must be single-line strings")
    now = time.time()
    values = {key: fields.get(key, "") for key in PROFILE_FIELDS if key != "name"}
    values["port"] = int(fields.get("port", 22))
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT created FROM profiles WHERE owner=? AND name=?", (owner, name)).fetchone()
        created = existing["created"] if existing else now
        conn.execute("""INSERT INTO profiles(owner,name,login_host,port,account,ssh_alias,workspace_root,
            remote_workshop,proxy_jump,credential_ref,verified_binding,verified_at,created,updated)
            VALUES(?,?,?,?,?,?,?,?,?,?,'',0,?,?)
            ON CONFLICT(owner,name) DO UPDATE SET
            login_host=excluded.login_host, port=excluded.port, account=excluded.account,
            ssh_alias=excluded.ssh_alias, workspace_root=excluded.workspace_root,
            remote_workshop=excluded.remote_workshop, proxy_jump=excluded.proxy_jump,
            credential_ref=excluded.credential_ref, verified_binding='', verified_at=0,
            updated=excluded.updated""",
            (owner, name, values["login_host"], values["port"], values["account"], values["ssh_alias"],
             values["workspace_root"], values["remote_workshop"], values["proxy_jump"],
             values["credential_ref"], created, now))
    return get_profile(owner, name)


def mark_profile_verified(owner, name, binding):
    with connect() as conn:
        conn.execute("UPDATE profiles SET verified_binding=?,verified_at=? WHERE owner=? AND name=?",
                     (str(binding), time.time(), owner, name))


def profile_verified(owner, name, binding):
    with connect() as conn:
        row = conn.execute("SELECT verified_binding,verified_at FROM profiles WHERE owner=? AND name=?",
                           (owner, name)).fetchone()
    return bool(row and row["verified_binding"] and row["verified_binding"] == str(binding) and row["verified_at"] > 0)


def used_approval(token, owner, session_id, new_submission=False):
    import hashlib
    if not isinstance(token, str) or not token:
        return None
    with connect() as conn:
        row = conn.execute("SELECT * FROM submission_approvals WHERE token_hash=?",
                           (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        if row is None:
            return None
        if row["owner"] != owner or row["session_id"] != session_id or bool(row["new_submission"]) != new_submission:
            raise ValueError("预检票据的用户、会话或重算选项不一致")
        return row["submission_id"] or None



def jobs_for(sid):
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM jobs WHERE submission_id=? ORDER BY item_id DESC", (sid,))]


def submission(sid):
    with connect() as conn:
        row = conn.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone()
        if row is None:
            raise ValueError("提交批次不存在")
        return dict(row)


def pending_notifications():
    with connect() as conn:
        return [dict(r) for r in conn.execute("""SELECT * FROM submissions s WHERE owner<>'' AND
            (notified=0 OR EXISTS(SELECT 1 FROM jobs j WHERE j.submission_id=s.id AND j.job_id=''
             AND j.submission_state IN ('submitting','unknown','uploading')))""")]


def save_final(sid, item_id, result):
    states = {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL", "BOOT_FAIL", "DEADLINE", "PREEMPTED", "REVOKED"}
    raw = result.get("state") if isinstance(result, dict) else None
    if not isinstance(raw, str) or not raw.split() or raw.split()[0].rstrip("+") not in states:
        raise ValueError("final 必须是已知 Slurm 终态")
    with connect() as conn:
        conn.execute("UPDATE jobs SET final=? WHERE submission_id=? AND item_id=?", (json.dumps(result), sid, item_id))


def mark_notified(sid):
    with connect() as conn:
        conn.execute("UPDATE submissions SET notified=1,notification_error='' WHERE id=?", (sid,))


def notification_error(sid, error):
    with connect() as conn:
        conn.execute("UPDATE submissions SET notification_error=? WHERE id=?", (str(error), sid))


def managed_ids():
    # The dedicated worker owns these jobs even after notification. Retain the
    # record so a delayed generic daemon cannot deliver the same notification.
    with connect() as conn:
        return [r[0] for r in conn.execute("SELECT jobs.job_id FROM jobs JOIN submissions ON submissions.id=jobs.submission_id WHERE jobs.job_id<>'' AND submissions.owner<>''")]
