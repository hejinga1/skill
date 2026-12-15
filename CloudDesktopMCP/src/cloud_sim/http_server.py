"""Authenticated loopback service. No operator-approval route exists on this port."""
import base64
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from .backend import artifact_manifest, artifact_path
from .safety import BridgeError, CHUNK_SIZE, MAX_BODY, canonical, decode, require, safe_path, read_key


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def handle_request(self):
        self.close_connection = True
        try:
            require(not self.headers.get("Origin"), "browser-origin-refused", 403)
            require(hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + self.server.key), "unauthorized", 401)
            require(not self.headers.get("Transfer-Encoding"), "transfer-encoding-refused")
            lengths = self.headers.get_all("Content-Length") or []
            require(len(lengths) <= 1, "invalid-content-length")
            length = lengths[0] if lengths else "0"
            require(length.isdigit() and int(length) <= MAX_BODY, "body-size-limit", 413)
            body = decode(self.rfile.read(int(length))) if int(length) else {}
            require(self.command != "GET" or not body, "get-body-refused")
            result = self.route(body)
            self.reply(200, result)
        except BridgeError as error:
            self.reply(error.status, {"error": error.code})
        except Exception:
            self.reply(500, {"error": "operation-failed-check-cloud-state"})

    def reply(self, status, value):
        raw = canonical(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def route(self, body):
        service = self.server.service
        path = self.path
        if self.command == "GET" and path == "/v1/health":
            return {"status": "ok", "native_execution": "requires-operator-approval-and-worker", "protocol": 1}
        if self.command == "POST" and path == "/v1/models":
            return service.upload(body)
        match = re.fullmatch(r"/v1/models/([a-f0-9-]{36})/(chunk|finish)", path)
        if self.command == "POST" and match:
            return service.chunk(match[1], body) if match[2] == "chunk" else service.finish_upload(match[1])
        if self.command == "POST" and path == "/v1/cases":
            return service.prepare(body)
        match = re.fullmatch(r"/v1/cases/([a-f0-9-]{36})(/operations|/artifacts)?", path)
        if match:
            case_id, tail = match.groups()
            if self.command == "GET" and not tail:
                return service.case(case_id)
            if self.command == "POST" and tail == "/operations":
                return service.request(case_id, body)
            if self.command == "GET" and tail == "/artifacts":
                service.case(case_id)
                return artifact_manifest(service.store, case_id)
        match = re.fullmatch(r"/v1/operations/([a-f0-9-]{36})", path)
        if self.command == "GET" and match:
            return service.store.operation(match[1])
        if self.command == "POST" and path == "/v1/artifact-chunk":
            from .safety import fields, uid
            fields(body, {"case_id", "name", "offset"})
            require(isinstance(body["name"], str) and len(body["name"]) <= 200 and "\\" not in body["name"], "invalid-artifact-name")
            require(type(body["offset"]) is int and body["offset"] >= 0, "invalid-offset")
            service.case(uid(body["case_id"]))
            path = artifact_path(service.store, body["case_id"], body["name"])
            require(path.is_file() and path.suffix.lower() in (".hm", ".inp", ".json", ".txt", ".log"), "artifact-not-found", 404)
            with path.open("rb") as stream:
                stream.seek(body["offset"])
                raw = stream.read(CHUNK_SIZE)
            return {"data": base64.b64encode(raw).decode(), "size": path.stat().st_size}
        raise BridgeError("route-not-found", 404)


def make_server(service, key, port=19484):
    class Server(ThreadingHTTPServer):
        daemon_threads = True
        def get_request(self):
            connection, address = super().get_request()
            connection.settimeout(20)
            return connection, address
    server = Server(("127.0.0.1", port), Handler)
    server.service, server.key = service, key
    return server
