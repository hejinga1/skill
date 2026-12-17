"""Agent-side transport with HTTPS, no redirects, bounded transfers and checksums."""
import base64
import os
from pathlib import Path
import ssl
import urllib.error
import urllib.request
import uuid
from .config import endpoint, local_path
from .safety import BridgeError, CHUNK_SIZE, MAX_MODEL, canonical, decode, read_key, require, safe_path, sha


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


class Client:
    def __init__(self, config):
        self.config, self.url = config, endpoint(config)
        self.key = read_key(local_path(config, "agent_key_file"))
        self.opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context()))

    def call(self, method, path, body=None):
        request = urllib.request.Request(self.url + path, method=method,
            data=canonical(body).encode() if body is not None else None,
            headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=30) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
                require(len(raw) <= 4 * 1024 * 1024, "response-size-limit")
                return decode(raw)
        except urllib.error.HTTPError as error:
            raise BridgeError("remote-http-" + str(error.code), error.code) from None
        except (urllib.error.URLError, TimeoutError):
            raise BridgeError("cloud-connection-failed", 503) from None

    def upload(self, local_file, model_id=None):
        root = local_path(self.config, "upload_root")
        path = safe_path(root, Path(local_file).expanduser())
        require(path.is_file() and 0 < path.stat().st_size <= MAX_MODEL and path.suffix.lower() in (".hm", ".step", ".stp"), "invalid-local-model")
        from .safety import uid
        mid = uid(model_id or str(uuid.uuid4()))
        # Remote filenames are generated; model paths/filenames are never supplied by the model.
        name = "model" + path.suffix.lower()
        size, checksum = path.stat().st_size, sha(path)
        info = self.call("POST", "/v1/models", {"model_id": mid, "name": name, "size": size, "sha256": checksum})
        require(type(info.get("offset")) is int and 0 <= info["offset"] <= size, "invalid-upload-receipt")
        with path.open("rb") as stream:
            stream.seek(info["offset"])
            offset = info["offset"]
            while offset < size:
                chunk = stream.read(min(CHUNK_SIZE, size - offset))
                receipt = self.call("POST", f"/v1/models/{mid}/chunk", {"offset": offset, "data": base64.b64encode(chunk).decode()})
                require(receipt.get("offset") == offset + len(chunk), "invalid-upload-offset")
                offset = receipt["offset"]
        require(sha(path) == checksum, "local-model-changed", 409)
        return self.call("POST", f"/v1/models/{mid}/finish", {})

    def download(self, case_id, artifact_name):
        from .safety import uid
        uid(case_id)
        manifest = self.call("GET", f"/v1/cases/{case_id}/artifacts")
        selected = [x for x in manifest["artifacts"] if x["name"] == artifact_name]
        require(len(selected) == 1, "artifact-not-in-manifest")
        entry = selected[0]
        root = local_path(self.config, "download_root")
        target = safe_path(root, root / case_id / artifact_name)
        require(not target.exists(), "download-target-exists", 409)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(type(entry["size"]) is int and 0 < entry["size"] <= 2 * 1024**3, "artifact-size-limit")
        partial = target.with_name(target.name + ".partial")
        created = False
        try:
            with partial.open("xb") as stream:
                created = True
                offset = 0
                while offset < entry["size"]:
                    row = self.call("POST", "/v1/artifact-chunk", {"case_id": case_id, "name": artifact_name, "offset": offset})
                    chunk = base64.b64decode(row["data"], validate=True)
                    require(0 < len(chunk) <= CHUNK_SIZE and offset + len(chunk) <= entry["size"] and row["size"] == entry["size"], "invalid-artifact-chunk")
                    stream.write(chunk)
                    offset += len(chunk)
            require(sha(partial) == entry["sha256"], "artifact-checksum-mismatch", 409)
            # Hard-link creation cannot overwrite a target created during the transfer.
            os.link(partial, target)
        finally:
            # Only remove the partial created by this invocation. A pre-existing
            # partial belongs to another transfer and must remain untouched.
            if created:
                partial.unlink(missing_ok=True)
        return {"local_file": str(target), **entry}
