from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

TERMINAL = {"completed", "partial", "failed", "cancelled", "interrupted"}
# A freshly created record has no owner until its worker claims it; only a
# startup lease expiry means the worker never came up.
STARTUP_LEASE_SECONDS = 300


def startup_lease_expired(job) -> bool:
    stamp = job.get("created") or job.get("updated") or ""
    try:
        created = datetime.fromisoformat(stamp)
    except ValueError:
        return True
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - created >= timedelta(seconds=STARTUP_LEASE_SECONDS)


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, root: str | Path):
        self.root = Path(root)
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
                (job_id, operation, "queued", stamp, stamp, json.dumps(request, ensure_ascii=False), json.dumps(config), retry_of))

    def get(self, job_id):
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise ValueError(f"Unknown job_id: {job_id}")
        result = dict(row)
        for key in ("request", "config", "result"):
            result[key] = json.loads(result[key]) if result[key] else None
        return result

    def list(self, limit=20):
        with self.connection() as conn:
            ids = [row[0] for row in conn.execute("SELECT id FROM jobs ORDER BY created DESC LIMIT ?", (limit,))]
        return [self.get(job_id) for job_id in ids]

    def active(self):
        with self.connection() as conn:
            ids = [row[0] for row in conn.execute("SELECT id FROM jobs WHERE status IN ('queued','running')")]
        return [self.get(job_id) for job_id in ids]

    def set_owner(self, job_id, pid, identity):
        if not identity:
            return
        with self.connection() as conn:
            conn.execute("UPDATE jobs SET owner_pid=?,owner_identity=?,updated=? WHERE id=? AND status IN ('queued','running') AND owner_pid=0",
                (pid, identity, now(), job_id))

    def claim(self, job_id, pid, identity):
        with self.connection() as conn:
            row = conn.execute("SELECT status,cancel FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None or row["status"] != "queued" or row["cancel"]:
                return False
            return bool(conn.execute("UPDATE jobs SET status='running',owner_pid=?,owner_identity=?,updated=? WHERE id=? AND status='queued'",
                (pid, identity, now(), job_id)).rowcount)

    def heartbeat(self, job_id):
        with self.connection() as conn:
            conn.execute("UPDATE jobs SET updated=? WHERE id=? AND status='running'", (now(), job_id))

    def finish(self, job_id, result):
        with self.connection() as conn:
            conn.execute("UPDATE jobs SET status=?,result=?,updated=? WHERE id=?",
                (result["status"], json.dumps(result, ensure_ascii=False, allow_nan=False), now(), job_id))

    def delete(self, job_id):
        with self.connection() as conn:
            conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))

    def cancel(self, job_id):
        with self.connection() as conn:
            row = conn.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise ValueError(f"Unknown job_id: {job_id}")
            if row["status"] in TERMINAL:
                return False
            if row["status"] == "queued":
                # The status guard and the write are one atomic statement: a worker
                # that claims between the read and the update cancels zero rows.
                cancelled = conn.execute("UPDATE jobs SET cancel=1,status='cancelled',result=?,updated=? WHERE id=? AND status='queued'",
                    (json.dumps({"success": False, "status": "cancelled", "job_id": job_id, "error_code": "CANCELLED", "error": "Cancelled before worker claim"}), now(), job_id)).rowcount
                if not cancelled:
                    conn.execute("UPDATE jobs SET cancel=1,updated=? WHERE id=?", (now(), job_id))
            else:
                conn.execute("UPDATE jobs SET cancel=1,updated=? WHERE id=?", (now(), job_id))
            return True
