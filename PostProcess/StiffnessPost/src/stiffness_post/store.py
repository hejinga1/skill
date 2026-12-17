"""Transactional persistent jobs; cancellation and claiming use guarded writes."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

TERMINAL = {"completed", "partial", "failed", "cancelled", "interrupted"}
STARTUP_LEASE_SECONDS = 300


def now():
    return datetime.now(timezone.utc).isoformat()


def startup_expired(job):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(job["created"])).total_seconds() >= STARTUP_LEASE_SECONDS


def terminal_receipt(job):
    try:
        value = json.loads((Path(job['request']['directory'])/'result.json').read_text(encoding='utf-8'))
        if isinstance(value, dict) and value.get('job_id') == job['id'] and value.get('status') in TERMINAL:
            return value
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


class Store:
    def __init__(self, directory):
        self.root = Path(directory)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "jobs.sqlite3"
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, operation TEXT NOT NULL, status TEXT NOT NULL,
                created TEXT NOT NULL, updated TEXT NOT NULL, cancel INTEGER NOT NULL DEFAULT 0,
                owner_pid INTEGER NOT NULL DEFAULT 0, owner_identity TEXT,
                request TEXT NOT NULL, config TEXT NOT NULL, result TEXT, retry_of TEXT)""")

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create(self, job_id, operation, request, config, retry_of=None):
        stamp = now()
        with self.connection() as conn:
            conn.execute("INSERT INTO jobs(id,operation,status,created,updated,request,config,retry_of) VALUES(?,?,?,?,?,?,?,?)",
                         (job_id, operation, "queued", stamp, stamp, json.dumps(request, allow_nan=False), json.dumps(config), retry_of))

    def get(self, job_id):
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown job_id")
        value = dict(row)
        for key in ("request", "config", "result"):
            value[key] = json.loads(value[key]) if value[key] else None
        return value

    def list(self, limit=20):
        with self.connection() as conn:
            ids = [row[0] for row in conn.execute("SELECT id FROM jobs ORDER BY created DESC LIMIT ?", (limit,))]
        return [self.get(job_id) for job_id in ids]

    def all(self):
        with self.connection() as conn:
            ids = [row[0] for row in conn.execute("SELECT id FROM jobs")]
        return [self.get(job_id) for job_id in ids]

    def claim(self, job_id, pid, identity):
        with self.connection() as conn:
            return bool(conn.execute("UPDATE jobs SET status='running',owner_pid=?,owner_identity=?,updated=? WHERE id=? AND status='queued' AND cancel=0",
                                     (pid, identity, now(), job_id)).rowcount)

    def set_owner(self, job_id, pid, identity):
        with self.connection() as conn:
            conn.execute("UPDATE jobs SET owner_pid=?,owner_identity=?,updated=? WHERE id=? AND status='queued' AND owner_pid=0",
                         (pid, identity, now(), job_id))

    def save_result(self, job_id, result):
        """Persist recovery data without declaring completion before cleanup."""
        with self.connection() as conn:
            conn.execute("UPDATE jobs SET result=?,updated=? WHERE id=?",
                         (json.dumps(result, allow_nan=False), now(), job_id))

    def finish(self, job_id, result):
        if result["status"] not in TERMINAL:
            raise ValueError("Not a terminal result")
        with self.connection() as conn:
            conn.execute("UPDATE jobs SET status=?,result=?,updated=? WHERE id=?",
                         (result["status"], json.dumps(result, allow_nan=False), now(), job_id))

    def cancel(self, job_id):
        with self.connection() as conn:
            receipt = json.dumps({"status": "cancelled", "success": False, "error_code": "CANCELLED", "job_id": job_id})
            if conn.execute("UPDATE jobs SET status='cancelled',cancel=1,result=?,updated=? WHERE id=? AND status='queued'",
                            (receipt, now(), job_id)).rowcount:
                return True
            return bool(conn.execute("UPDATE jobs SET cancel=1,updated=? WHERE id=? AND status='running'", (now(), job_id)).rowcount)
