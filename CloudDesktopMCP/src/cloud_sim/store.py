"""Persistent task state; approval is local-operator-only, never an MCP tool."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid
from .safety import canonical, digest, require, safe_path, sha, uid


class Store:
    def __init__(self, root):
        self.root = Path(root).absolute()
        safe_path(self.root, self.root)
        with self.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS model(id TEXT PRIMARY KEY, name TEXT, size INTEGER,
              sha256 TEXT, offset INTEGER DEFAULT 0, ready INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS case_plan(id TEXT PRIMARY KEY, model_id TEXT,
              requirement TEXT, plan TEXT, input_payload TEXT, blocked INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS operation(id TEXT PRIMARY KEY, request_id TEXT UNIQUE,
              case_id TEXT, action TEXT, payload TEXT, digest TEXT, state TEXT,
              created REAL, result TEXT, error TEXT);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, created REAL,
              operation_id TEXT, event TEXT, digest TEXT);
            CREATE TABLE IF NOT EXISTS safety(id INTEGER PRIMARY KEY, blocked INTEGER);
            INSERT OR IGNORE INTO safety(id,blocked) VALUES (1,0);
            ''')

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.root / "jobs.sqlite3", timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def model_path(self, model_id, name):
        return safe_path(self.root, self.root / "inputs" / uid(model_id) / name)

    def case_dir(self, case_id):
        return safe_path(self.root, self.root / "outputs" / uid(case_id))

    @staticmethod
    def public_operation(row):
        return {k: row[k] for k in ("id", "case_id", "action", "digest", "state", "created", "error")} | {
            "result": json.loads(row["result"]) if row["result"] else None,
            "requires_human_approval": row["state"] == "awaiting_approval"}

    def operation(self, operation_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM operation WHERE id=?", (uid(operation_id),)).fetchone()
            require(row is not None, "operation-not-found", 404)
            return self.public_operation(row)

    def request(self, case_id, action, payload, request_id):
        fingerprint = digest({"case_id": case_id, "action": action, "payload": payload})
        with self.db() as db:
            old = db.execute("SELECT * FROM operation WHERE request_id=?", (uid(request_id),)).fetchone()
            if old:
                require(old["digest"] == fingerprint, "request-conflict", 409)
                return self.public_operation(old)
            plan = db.execute("SELECT * FROM case_plan WHERE id=?", (uid(case_id),)).fetchone()
            require(plan is not None, "case-not-found", 404)
            require(not plan["blocked"], "case-blocked-prepare-new-case", 409)
            require(plan["plan"] == canonical(payload["plan"]), "case-plan-changed", 409)
            live = db.execute("SELECT 1 FROM operation WHERE case_id=? AND state IN ('awaiting_approval','queued','running')", (case_id,)).fetchone()
            require(not live, "case-operation-pending", 409)
            oid = str(uuid.uuid4())
            db.execute("INSERT INTO operation VALUES (?,?,?,?,?,?,?,?,NULL,NULL)",
                       (oid, request_id, case_id, action, canonical(payload), fingerprint, "awaiting_approval", time.time()))
            db.execute("INSERT INTO audit(created,operation_id,event,digest) VALUES (?,?,?,?)",
                       (time.time(), oid, "requested", fingerprint))
            return self.public_operation(db.execute("SELECT * FROM operation WHERE id=?", (oid,)).fetchone())

    def decide(self, operation_id, fingerprint, approve):
        with self.db() as db:
            row = db.execute("SELECT * FROM operation WHERE id=?", (uid(operation_id),)).fetchone()
            require(row is not None, "operation-not-found", 404)
            require(row["digest"] == fingerprint, "approval-digest-mismatch", 409)
            require(row["state"] == "awaiting_approval", "operation-not-awaiting-approval", 409)
            state = "queued" if approve else "rejected"
            db.execute("UPDATE operation SET state=? WHERE id=?", (state, operation_id))
            db.execute("INSERT INTO audit(created,operation_id,event,digest) VALUES (?,?,?,?)",
                       (time.time(), operation_id, state, fingerprint))
        return self.operation(operation_id)

    def claim(self):
        # Serialize the complete safety check + queued -> running transition across
        # processes. The DB transaction alone still allows a second worker to read
        # a running row after this worker has committed but before it exits.
        lock_path = self.root / ".worker.lock"
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            if os.name == "nt":
                import msvcrt
                try:
                    msvcrt.locking(lock_fd, msvcrt.LK_NBLCK, 1)
                except OSError:
                    # Another worker holds the lock; this worker has nothing to
                    # claim without violating the serial-consumption contract.
                    return None
            else:
                import fcntl
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return None
            try:
                return self._claim_locked()
            finally:
                if os.name == "nt":
                    msvcrt.locking(lock_fd, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN)
        finally:
            os.close(lock_fd)

    def _claim_locked(self):
        with self.db() as db:
            require(not db.execute("SELECT blocked FROM safety WHERE id=1").fetchone()[0], "native-cleanup-unconfirmed-operator-required", 409)
            require(not db.execute("SELECT 1 FROM operation WHERE state='running'").fetchone(), "previous-operation-unresolved", 409)
            row = db.execute("SELECT * FROM operation WHERE state='queued' ORDER BY created,id LIMIT 1").fetchone()
            if not row:
                return None
            db.execute("UPDATE operation SET state='running' WHERE id=?", (row["id"],))
            return dict(row)

    def finish(self, operation_id, *, result=None, error=None, updated_plan=None, cleanup_required=False):
        with self.db() as db:
            row = db.execute("SELECT * FROM operation WHERE id=?", (uid(operation_id),)).fetchone()
            require(row is not None and row["state"] == "running", "operation-not-running", 409)
            state = "failed" if error else "succeeded"
            db.execute("UPDATE operation SET state=?,result=?,error=? WHERE id=?",
                       (state, canonical(result) if result is not None else None, error, operation_id))
            if cleanup_required:
                db.execute("UPDATE safety SET blocked=1 WHERE id=1")
            if error or row["action"] == "execute":
                db.execute("UPDATE case_plan SET blocked=1 WHERE id=?", (row["case_id"],))
            if updated_plan is not None and not error:
                db.execute("UPDATE case_plan SET plan=? WHERE id=?", (canonical(updated_plan), row["case_id"]))
            db.execute("INSERT INTO audit(created,operation_id,event,digest) VALUES (?,?,?,?)",
                       (time.time(), operation_id, state, row["digest"]))
        return self.operation(operation_id)

    def pending(self):
        with self.db() as db:
            return [self.public_operation(row) for row in db.execute(
                "SELECT * FROM operation WHERE state IN ('awaiting_approval','queued','running') ORDER BY created")]

    def approval_detail(self, operation_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM operation WHERE id=?", (uid(operation_id),)).fetchone()
            require(row is not None, "operation-not-found", 404)
            case = db.execute("SELECT requirement FROM case_plan WHERE id=?", (row["case_id"],)).fetchone()
            return self.public_operation(row) | {"requirement": case["requirement"], "request": json.loads(row["payload"])}
