"""Bounded model transfers and server-owned plans; caller cannot supply commands/paths."""
import base64
import binascii
import json
from pathlib import Path
import re
import uuid
from .safety import (BridgeError, CHUNK_SIZE, MAX_MODEL, canonical, fields,
                     require, safe_path, sha, text, uid)
from .store import Store


class Service:
    def __init__(self, root, backend):
        self.store, self.backend = Store(root), backend

    def upload(self, body):
        fields(body, {"model_id", "name", "size", "sha256"})
        mid, name, size, checksum = uid(body["model_id"]), body["name"], body["size"], body["sha256"]
        require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}\.(hm|stp|step)", name, re.I), "invalid-model-name")
        require(type(size) is int and 0 < size <= MAX_MODEL, "model-size-limit")
        require(isinstance(checksum, str) and re.fullmatch(r"[0-9a-f]{64}", checksum), "invalid-sha256")
        with self.store.db() as db:
            old = db.execute("SELECT * FROM model WHERE id=?", (mid,)).fetchone()
            if old:
                require((old["name"], old["size"], old["sha256"]) == (name, size, checksum), "upload-conflict", 409)
            else:
                require(db.execute("SELECT count(*) FROM model").fetchone()[0] < 1000, "model-limit", 409)
                path = self.store.model_path(mid, name)
                path.parent.mkdir(mode=0o700)
                path.touch(exist_ok=False)
                db.execute("INSERT INTO model(id,name,size,sha256) VALUES (?,?,?,?)", (mid, name, size, checksum))
            row = db.execute("SELECT * FROM model WHERE id=?", (mid,)).fetchone()
            return {"model_id": mid, "offset": row["offset"], "ready": bool(row["ready"])}

    def chunk(self, model_id, body):
        fields(body, {"offset", "data"})
        require(type(body["offset"]) is int and body["offset"] >= 0)
        require(isinstance(body["data"], str) and len(body["data"]) <= CHUNK_SIZE * 2)
        try:
            data = base64.b64decode(body["data"], validate=True)
        except (ValueError, binascii.Error):
            raise BridgeError("invalid-base64") from None
        require(0 < len(data) <= CHUNK_SIZE, "chunk-size-limit")
        with self.store.db() as db:
            row = db.execute("SELECT * FROM model WHERE id=?", (uid(model_id),)).fetchone()
            require(row is not None, "model-not-found", 404)
            path = self.store.model_path(model_id, row["name"])
            offset = body["offset"]
            if offset < row["offset"]:
                with path.open("rb") as stream:
                    stream.seek(offset)
                    require(stream.read(len(data)) == data and offset + len(data) <= row["offset"], "chunk-conflict", 409)
                return {"offset": row["offset"]}
            require(not row["ready"] and offset == row["offset"] and offset + len(data) <= row["size"], "upload-offset-conflict", 409)
            with path.open("r+b") as stream:
                stream.seek(offset)
                stream.write(data)
                stream.truncate(offset + len(data))
            db.execute("UPDATE model SET offset=? WHERE id=?", (offset + len(data), model_id))
            return {"offset": offset + len(data)}

    def finish_upload(self, model_id):
        with self.store.db() as db:
            row = db.execute("SELECT * FROM model WHERE id=?", (uid(model_id),)).fetchone()
            require(row is not None, "model-not-found", 404)
            path = self.store.model_path(model_id, row["name"])
            require(row["offset"] == row["size"] and path.stat().st_size == row["size"] and sha(path) == row["sha256"], "model-checksum-mismatch", 409)
            db.execute("UPDATE model SET ready=1 WHERE id=?", (model_id,))
            return {"model_id": model_id, "ready": True, "sha256": row["sha256"]}

    def prepare(self, body):
        fields(body, {"case_id", "model_id", "metal_component", "plastic_component", "requirement"},
               {"parameters", "participate", "exclude", "rename_plastic_to", "cohesive_pairs"})
        cid, mid = uid(body["case_id"]), uid(body["model_id"])
        text(body["requirement"])
        with self.store.db() as db:
            prior = db.execute("SELECT * FROM case_plan WHERE id=?", (cid,)).fetchone()
            if prior:
                require(prior["input_payload"] == canonical(body), "case-id-used", 409)
                return {"case_id": cid, "model_id": prior["model_id"], "requirement": prior["requirement"],
                        "blocked": bool(prior["blocked"]), "plan": json.loads(prior["plan"])}
            require(db.execute("SELECT count(*) FROM case_plan").fetchone()[0] < 1000, "case-limit", 409)
            model = db.execute("SELECT * FROM model WHERE id=? AND ready=1", (mid,)).fetchone()
            require(model is not None, "upload-model-first", 409)
            plan = self.backend.prepare(str(self.store.model_path(mid, model["name"])),
                metal_component=body["metal_component"], plastic_component=body["plastic_component"],
                output_dir=str(self.store.case_dir(cid)), **{k: body[k] for k in ("parameters", "participate", "exclude", "rename_plastic_to", "cohesive_pairs") if k in body})
            db.execute("INSERT INTO case_plan(id,model_id,requirement,plan,input_payload) VALUES (?,?,?,?,?)", (cid, mid, body["requirement"], canonical(plan), canonical(body)))
        return self.case(cid)

    def case(self, case_id):
        with self.store.db() as db:
            row = db.execute("SELECT * FROM case_plan WHERE id=?", (uid(case_id),)).fetchone()
            require(row is not None, "case-not-found", 404)
            return {"case_id": case_id, "model_id": row["model_id"], "requirement": row["requirement"],
                    "blocked": bool(row["blocked"]), "plan": json.loads(row["plan"])}

    def request(self, case_id, body):
        fields(body, {"action", "request_id"}, {"metal_components", "plastic_components"})
        action = body["action"]
        require(action in ("inspect", "classify", "execute"), "unsupported-action")
        # Resolve retries before current-stage checks: successful requests have moved the plan.
        with self.store.db() as db:
            old = db.execute("SELECT * FROM operation WHERE request_id=?", (uid(body["request_id"]),)).fetchone()
            if old:
                payload = json.loads(old["payload"])
                require(old["case_id"] == case_id and old["action"] == action and payload["selection"] == {k:body[k] for k in ("metal_components", "plastic_components") if k in body}, "request-conflict", 409)
                return self.store.public_operation(old)
        plan = self.case(case_id)["plan"]
        expected = {"inspect": "requires_inspection", "classify": "requires_selection", "execute": "ready_to_confirm"}[action]
        require(plan["status"] == expected, "wrong-case-stage", 409)
        selection = {k: body[k] for k in ("metal_components", "plastic_components") if k in body}
        require(not selection if action != "classify" else set(selection) == {"metal_components", "plastic_components"}, "invalid-selection")
        if action == "classify":
            allowed = {r["name"] for r in plan["inspection"]["components"]}
            for values in selection.values():
                require(isinstance(values, list) and values and all(isinstance(x, str) and x in allowed for x in values), "selection-not-in-inspection")
                require(len(values) == len(set(values)), "duplicate-selection")
            require(not set(selection["metal_components"]) & set(selection["plastic_components"]), "overlapping-selection")
        return self.store.request(case_id, action, {"plan": plan, "selection": selection}, body["request_id"])
