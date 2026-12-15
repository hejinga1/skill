"""Machine-private TOML configuration; credentials never enter MCP arguments."""
import os
from pathlib import Path
import tomllib
from urllib.parse import urlsplit
from .safety import require, safe_path


def load(path):
    path = Path(path).expanduser().resolve(strict=True)
    data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    data["_config_dir"] = str(path.parent)
    return data


def local_path(config, key):
    value = config.get(key)
    require(isinstance(value, str) and value.strip(), "missing-" + key, 503)
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(config["_config_dir"]) / path
    return path.absolute()


def endpoint(config):
    url = config.get("endpoint", "").rstrip("/")
    parsed = urlsplit(url)
    require(parsed.hostname and not parsed.username and not parsed.password
            and not parsed.query and not parsed.fragment and parsed.path in ("", "/"), "invalid-endpoint")
    loopback = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    require(parsed.scheme == "https" or (parsed.scheme == "http" and loopback), "https-required")
    return url


def server_config(config):
    host = config.get("host", "127.0.0.1")
    port = config.get("port", 19484)
    require(host == "127.0.0.1", "loopback-binding-required")
    require(type(port) is int and 1024 <= port <= 65535, "invalid-port")
    root = local_path(config, "state_dir")
    safe_path(root, root)
    require((root / "jobs.sqlite3").is_file(), "initialize-state-first", 503)
    return root, host, port


def client_config(config):
    endpoint(config)
    for key in ("upload_root", "download_root", "agent_key_file"):
        local_path(config, key)
    return config


def env_config(role):
    value = os.environ.get("CLOUD_SIM_" + role.upper() + "_CONFIG")
    require(bool(value), "set-CLOUD_SIM_" + role.upper() + "_CONFIG", 503)
    return load(value)
