"""One-command Plan A follow-me switcher for CAEToolkit + TeamX local agents.

Builds or updates the single unified local environment (%LOCALAPPDATA%/CAEToolkit/current),
discovers local HyperMesh/Abaqus while preserving verified local HPCBridge config,
prepends current/venv/Scripts to the Windows user PATH, and switches a TeamX squad
or list of agents onto THIS machine's online TeamX Runtime with unified MCP & Skills.
"""
from __future__ import annotations

import argparse
import ctypes
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import Any


def _load_bootstrap():
    boot_path = Path(__file__).resolve().with_name("bootstrap.py")
    spec = importlib.util.spec_from_file_location("cae_bootstrap_lib", boot_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load bootstrap module: {boot_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BOOT = _load_bootstrap()
MCP_NAME = BOOT.MCP_NAME


def validate_agent_for_switch(agent: dict[str, Any]) -> None:
    name = agent.get("name") or agent.get("id") or "<unknown>"
    if agent.get("archived_at"):
        raise RuntimeError(f"Target agent is archived: {name}")
    if agent.get("mcp_config_redacted"):
        raise RuntimeError(
            f"Agent MCP configuration is redacted for {name}; refusing to overwrite unknown entries. "
            "Run switch-here.ps1 from the agent owner's local PowerShell."
        )
    if agent.get("status") == "working":
        raise RuntimeError(
            f"Agent {name} is currently working; wait for its active run to finish or cancel it before switching."
        )


def merge_unified_mcp(existing_config: dict[str, Any] | str | None,
                      new_entry: dict[str, Any], *,
                      replace_stale_cae: bool = True) -> tuple[dict[str, Any], list[str]]:
    if isinstance(existing_config, str):
        parsed = json.loads(existing_config) if existing_config.strip() else {}
    elif isinstance(existing_config, dict):
        parsed = dict(existing_config)
    else:
        parsed = {}
    raw_servers = parsed.get("mcpServers")
    if raw_servers is None:
        raw_servers = {}
    if not isinstance(raw_servers, dict):
        raise RuntimeError("Invalid Agent MCP configuration (mcpServers is not an object); refusing to overwrite")
    servers: dict[str, Any] = {}
    removed: list[str] = []
    for key, value in raw_servers.items():
        is_cae = key == MCP_NAME or key.startswith(MCP_NAME + "-")
        if replace_stale_cae and is_cae:
            if key != MCP_NAME:
                removed.append(key)
            continue
        servers[key] = value
    servers[MCP_NAME] = dict(new_entry)
    merged = {**parsed, "mcpServers": servers}
    return merged, sorted(removed)


def select_local_runtime(runtimes: list[dict[str, Any]], *,
                         hostname: str,
                         runtime_id: str | None = None,
                         provider: str | None = None,
                         preferred_runtime_ids: set[str] | None = None,
                         allow_offline: bool = False) -> dict[str, Any]:
    if runtime_id:
        for rt in runtimes:
            if rt.get("id") == runtime_id:
                if not allow_offline and rt.get("status") != "online":
                    raise RuntimeError(
                        f"Selected runtime is not online: {rt.get('name')} ({runtime_id}). "
                        "Start TeamX / run 'multica daemon start', or pass --allow-offline-runtime."
                    )
                return rt
        raise RuntimeError(f"Runtime ID not found in workspace: {runtime_id}")

    host_low = hostname.casefold()
    local_all = [
        rt for rt in runtimes
        if rt.get("runtime_mode", "local") == "local"
        and "feishu coordinator" not in (rt.get("name") or "").casefold()
        and (host_low in (rt.get("device_info") or "").casefold() or host_low in (rt.get("name") or "").casefold())
    ]
    if provider:
        prov_low = provider.casefold()
        local_all = [rt for rt in local_all if (rt.get("provider") or "").casefold() == prov_low]

    candidates = local_all if allow_offline else [rt for rt in local_all if rt.get("status") == "online"]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        if local_all and not allow_offline:
            names = ", ".join(f"{rt.get('name')} [{rt.get('status')}]" for rt in local_all)
            raise RuntimeError(
                f"Local TeamX runtime(s) found for '{hostname}' but currently offline: {names}. "
                "Start the TeamX client or run 'multica daemon start', or pass --allow-offline-runtime."
            )
        raise RuntimeError(
            f"No online TeamX local runtime found for host '{hostname}'"
            + (f" with provider '{provider}'" if provider else "")
            + ". Ensure TeamX daemon is running on this computer."
        )
    if preferred_runtime_ids:
        matched_pref = [rt for rt in candidates if rt.get("id") in preferred_runtime_ids]
        if len(matched_pref) == 1:
            return matched_pref[0]
    choices = ", ".join(f"{rt.get('name')} [provider={rt.get('provider')}, status={rt.get('status')}, id={rt.get('id')}]" for rt in candidates)
    raise RuntimeError(
        f"Multiple TeamX runtimes found on '{hostname}'; pass --provider or --runtime-id explicitly: {choices}"
    )


def compatible_model(current_model: str | None, target_provider: str | None,
                     explicit_model: str | None = None) -> str | None:
    if explicit_model is not None and explicit_model.strip():
        return explicit_model.strip()
    prov = (target_provider or "").casefold()
    model = (current_model or "").strip()
    if prov == "stepcode":
        if not model or model == "stepfun/step-5":
            return "stepcode-chat/step-5"
        return model
    if prov == "opencode":
        if model == "stepcode-chat/step-5":
            return "stepfun/step-5"
        return model or None
    return model or None


def discover_existing_local_hpc_config(agents: list[dict[str, Any]], install_root: Path) -> Path | None:
    """Find an existing local hpcbridge.toml on this PC to preserve verified profiles/state."""
    for agent in agents:
        cfg = agent.get("mcp_config") or {}
        if isinstance(cfg, str):
            try:
                cfg = json.loads(cfg)
            except ValueError:
                cfg = {}
        for srv in (cfg.get("mcpServers") or {}).values() if isinstance(cfg, dict) else []:
            if not isinstance(srv, dict):
                continue
            raw = (srv.get("env") or {}).get("HPCBRIDGE_CONFIG")
            if isinstance(raw, str) and raw.strip():
                candidate = Path(raw).expanduser()
                if candidate.is_file():
                    return candidate.resolve()
    direct = install_root / "config" / "hpcbridge.toml"
    if direct.is_file():
        return direct.resolve()
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "CAEToolkit" / "deployments"
    if base.is_dir():
        found = sorted(
            (p for p in base.rglob("hpcbridge.toml") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if found:
            return found[0].resolve()
    return None


def update_user_path(scripts_dir: Path) -> dict[str, Any]:
    """Prepend unified venv Scripts directory to Windows HKCU\\Environment Path."""
    target = str(scripts_dir.resolve())
    if os.name != "nt":
        return {"updated": False, "reason": "non_windows", "scripts_dir": target}
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            current_raw, reg_type = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            current_raw, reg_type = "", winreg.REG_EXPAND_SZ
        entries = [part for part in str(current_raw).split(";") if part.strip()]
        filtered = [part for part in entries if os.path.normcase(os.path.normpath(part)) != os.path.normcase(os.path.normpath(target))]
        new_entries = [target, *filtered]
        new_raw = ";".join(new_entries)
        changed = new_raw != str(current_raw)
        if changed:
            winreg.SetValueEx(key, "Path", 0, reg_type if reg_type in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) else winreg.REG_EXPAND_SZ, new_raw)
            try:
                ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 2000, None)
            except Exception:
                pass
    return {"updated": changed, "scripts_dir": target}


def _multica(multica: str, args: list[str], *, workspace_id: str | None = None, input_text: str | None = None) -> Any:
    full_args = (["--workspace-id", workspace_id] if workspace_id else []) + args
    return BOOT.multica_json(multica, full_args, input_text=input_text)


def _resolve_target_agents(multica: str, *, workspace_id: str | None,
                           squad_ref: str | None, agent_ids: list[str], agent_names: list[str]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    resolved_ids: list[str] = list(agent_ids)
    squad_info: dict[str, Any] | None = None

    if squad_ref:
        squads = _multica(multica, ["squad", "list"], workspace_id=workspace_id)
        if isinstance(squads, dict) and "squads" in squads:
            squads = squads["squads"]
        matches = [
            sq for sq in (squads or [])
            if not sq.get("archived_at") and (sq.get("id") == squad_ref or sq.get("name") == squad_ref)
        ]
        if len(matches) != 1:
            raise RuntimeError(f"Squad did not resolve uniquely: {squad_ref}")
        squad_info = matches[0]
        members = _multica(multica, ["squad", "member", "list", squad_info["id"]], workspace_id=workspace_id)
        for m in members or []:
            if m.get("member_type") == "agent" and m.get("member_id"):
                resolved_ids.append(m["member_id"])

    if agent_names:
        all_agents = _multica(multica, ["agent", "list"], workspace_id=workspace_id)
        for name in agent_names:
            found = [a for a in (all_agents or []) if not a.get("archived_at") and a.get("name") == name]
            if len(found) != 1:
                raise RuntimeError(f"Agent name did not resolve uniquely: {name}")
            resolved_ids.append(found[0]["id"])

    unique_ids = list(dict.fromkeys(resolved_ids))
    if not unique_ids:
        raise RuntimeError("Specify --squad, --agent-id, or --agent-name")
    agents = [_multica(multica, ["agent", "get", aid], workspace_id=workspace_id) for aid in unique_ids]
    return squad_info, agents


def _sync_agent_skills(multica: str, *, workspace_id: str | None, agent_id: str,
                       available_zips: dict[str, Path], imported_cache: dict[str, str]) -> dict[str, Any]:
    assigned = _multica(multica, ["agent", "skills", "list", agent_id], workspace_id=workspace_id)
    if not isinstance(assigned, list) or not assigned:
        return {"status": "unchanged", "changes": [], "skill_ids": []}
    if any(not row.get("enabled", True) for row in assigned):
        raise RuntimeError(f"Agent {agent_id} has disabled Skill assignments that cannot be safely preserved")

    new_ids: list[str] = []
    changes: list[dict[str, str]] = []
    for row in assigned:
        detail = _multica(multica, ["skill", "get", row["id"], "--with-content"], workspace_id=workspace_id)
        source_id = BOOT.skill_manifest(detail).get("id") or row.get("name")
        if source_id not in available_zips:
            new_ids.append(row["id"])
            continue
        zip_path = available_zips[source_id]
        if BOOT.skill_matches(detail, zip_path):
            new_ids.append(row["id"])
            continue
        if row.get("source") == "agent":
            raise RuntimeError(f"Private Skill conflict for {source_id} on agent {agent_id}; resolve non-destructively first")
        if source_id not in imported_cache:
            imported = _multica(multica, ["skill", "import", "--file", str(zip_path), "--on-conflict", "rename"], workspace_id=workspace_id)
            imp_id = (imported.get("skill") or {}).get("id") or imported.get("id")
            if not imp_id:
                raise RuntimeError(f"TeamX did not return a Skill ID for {source_id}")
            imp_detail = _multica(multica, ["skill", "get", imp_id, "--with-content"], workspace_id=workspace_id)
            if not BOOT.skill_matches(imp_detail, zip_path):
                raise RuntimeError(f"Imported Skill differs from built archive: {source_id}")
            imported_cache[source_id] = imp_id
        imp_id = imported_cache[source_id]
        new_ids.append(imp_id)
        changes.append({"skill_id": source_id, "old_id": row["id"], "new_id": imp_id})

    if not changes:
        return {"status": "up_to_date", "changes": [], "skill_ids": sorted(new_ids)}

    private_ids = {row["id"] for row in assigned if row.get("source") == "agent"}
    workspace_ids = sorted(set(new_ids) - private_ids)
    if not workspace_ids:
        raise RuntimeError(f"Refusing to clear all Skill assignments for {agent_id}")
    _multica(multica, ["agent", "skills", "set", agent_id, "--skill-ids", ",".join(workspace_ids)], workspace_id=workspace_id)
    verified = _multica(multica, ["agent", "skills", "list", agent_id], workspace_id=workspace_id)
    if {r["id"] for r in verified} != set(new_ids) or not all(r.get("enabled", True) for r in verified):
        raise RuntimeError(f"Skill assignment read-back verification failed for {agent_id}")
    return {"status": "updated", "changes": changes, "skill_ids": sorted(new_ids)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-url")
    parser.add_argument("--ref")
    parser.add_argument("--source-root")
    parser.add_argument("--install-root", type=Path, help="Defaults to %LOCALAPPDATA%/CAEToolkit/current")
    parser.add_argument("--build-root", type=Path)
    parser.add_argument("--python")
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--no-deps", action="store_true")
    parser.add_argument("--profile", choices=["full", "hpc"], default="full")
    parser.add_argument("--hmbatch-path", type=Path)
    parser.add_argument("--template-path", type=Path)
    parser.add_argument("--abaqus-path", type=Path)
    parser.add_argument("--hpcbridge-config", type=Path)
    parser.add_argument("--threebar-config", type=Path)
    parser.add_argument("--stiffness-post-config", type=Path)
    parser.add_argument("--squad", help="Squad name or ID to switch to this computer")
    parser.add_argument("--agent-id", action="append", default=[])
    parser.add_argument("--agent-name", action="append", default=[])
    parser.add_argument("--workspace-id")
    parser.add_argument("--runtime-id", help="Explicit target TeamX runtime ID on this computer")
    parser.add_argument("--provider", help="Preferred local runtime provider on this computer (e.g. stepcode, opencode, claude)")
    parser.add_argument("--model", help="Explicit model override for switched agents")
    parser.add_argument("--multica", default=str(Path.home() / ".teamx/runtime/bin/multica.exe"))
    parser.add_argument("--skip-user-path", action="store_true")
    parser.add_argument("--skip-skills", action="store_true")
    parser.add_argument("--keep-stale-cae-mcp", action="store_true")
    parser.add_argument("--allow-offline-runtime", action="store_true",
                        help="Allow binding to a currently offline local runtime on this host")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--what-if", action="store_true")
    args = parser.parse_args(argv)

    if not args.what_if and not args.yes:
        raise RuntimeError("Switching local runtime and TeamX agents requires --yes (or use --what-if)")
    if not Path(args.multica).is_file():
        raise RuntimeError(f"multica CLI was not found: {args.multica}")

    hostname = socket.gethostname()
    install_root = BOOT.persistent_path(
        args.install_root or BOOT.default_install_root([], None, args.profile, unified=True),
        "InstallRoot",
    )

    squad_info, agents = _resolve_target_agents(
        args.multica,
        workspace_id=args.workspace_id,
        squad_ref=args.squad,
        agent_ids=args.agent_id,
        agent_names=args.agent_name,
    )
    for agent in agents:
        validate_agent_for_switch(agent)

    runtimes = _multica(args.multica, ["runtime", "list"], workspace_id=args.workspace_id)
    preferred_rt_ids = {a.get("runtime_id") for a in agents if a.get("runtime_id")}
    target_runtime = select_local_runtime(
        runtimes,
        hostname=hostname,
        runtime_id=args.runtime_id,
        provider=args.provider,
        preferred_runtime_ids=preferred_rt_ids,
        allow_offline=bool(args.allow_offline_runtime),
    )

    hpc_config = args.hpcbridge_config
    if hpc_config is None and args.profile == "full":
        hpc_config = discover_existing_local_hpc_config(agents, install_root)

    base_python = Path(BOOT.find_python(args.python)).expanduser().absolute()
    boot_argv: list[str] = [
        str(base_python), "-I", str(Path(__file__).resolve().with_name("bootstrap.py")),
        "--python", str(base_python),
        "--unified",
        "--install-root", str(install_root),
        "--profile", args.profile,
        "--non-interactive", "--yes",
    ]
    if args.source_root:
        boot_argv += ["--source-root", args.source_root]
    elif args.repo_url:
        boot_argv += ["--repo-url", args.repo_url]
        if args.ref:
            boot_argv += ["--ref", args.ref]
    else:
        boot_argv += ["--source-root", str(Path(__file__).resolve().parents[1])]
    if args.build_root:
        boot_argv += ["--build-root", str(args.build_root)]
    if args.wheelhouse:
        boot_argv += ["--wheelhouse", str(args.wheelhouse)]
    if args.no_deps:
        boot_argv.append("--no-deps")
    if args.hmbatch_path:
        boot_argv += ["--hmbatch-path", str(args.hmbatch_path)]
    if args.template_path:
        boot_argv += ["--template-path", str(args.template_path)]
    if args.abaqus_path:
        boot_argv += ["--abaqus-path", str(args.abaqus_path)]
    if hpc_config:
        boot_argv += ["--hpcbridge-config", str(hpc_config)]
    if args.threebar_config:
        boot_argv += ["--threebar-config", str(args.threebar_config)]
    if args.stiffness_post_config:
        boot_argv += ["--stiffness-post-config", str(args.stiffness_post_config)]

    plan = {
        "hostname": hostname,
        "install_root": str(install_root),
        "profile": args.profile,
        "target_runtime": {
            "id": target_runtime["id"],
            "name": target_runtime.get("name"),
            "provider": target_runtime.get("provider"),
        },
        "preserved_hpcbridge_config": str(hpc_config) if hpc_config else None,
        "squad": {"id": squad_info["id"], "name": squad_info.get("name")} if squad_info else None,
        "agents": [
            {
                "id": a["id"],
                "name": a.get("name"),
                "from_runtime_id": a.get("runtime_id"),
                "to_runtime_id": target_runtime["id"],
                "from_model": a.get("model"),
                "to_model": compatible_model(a.get("model"), target_runtime.get("provider"), args.model),
            }
            for a in agents
        ],
        "update_user_path": not args.skip_user_path,
        "sync_skills": not args.skip_skills,
        "replace_stale_cae_mcp": not args.keep_stale_cae_mcp,
    }
    if args.what_if:
        print(json.dumps({"what_if": True, "plan": plan}, ensure_ascii=False, indent=2))
        return 0

    proc = subprocess.run(boot_argv, text=True, capture_output=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Unified bootstrap failed ({proc.returncode}):\n{detail}")

    boot_receipt = json.loads((install_root / "bootstrap-receipt.json").read_text(encoding="utf-8"))
    mcp_payload = json.loads(Path(boot_receipt["mcp_config"]).read_text(encoding="utf-8"))
    unified_mcp_entry = mcp_payload["mcpServers"][MCP_NAME]
    skill_zips = {k: Path(v) for k, v in (boot_receipt.get("skill_zips") or {}).items()}

    path_result = (
        update_user_path(Path(boot_receipt["python"]).resolve().parent)
        if not args.skip_user_path
        else {"updated": False, "skipped": True}
    )

    imported_cache: dict[str, str] = {}
    agent_results: list[dict[str, Any]] = []
    for agent in agents:
        aid = agent["id"]
        fresh = _multica(args.multica, ["agent", "get", aid], workspace_id=args.workspace_id)
        validate_agent_for_switch(fresh)
        merged_mcp, removed_keys = merge_unified_mcp(
            fresh.get("mcp_config"),
            unified_mcp_entry,
            replace_stale_cae=not args.keep_stale_cae_mcp,
        )
        new_model = compatible_model(fresh.get("model"), target_runtime.get("provider"), args.model)
        update_args = ["agent", "update", aid, "--runtime-id", target_runtime["id"], "--mcp-config-stdin"]
        if new_model and new_model != fresh.get("model"):
            update_args += ["--model", new_model]
        _multica(
            args.multica,
            update_args,
            workspace_id=args.workspace_id,
            input_text=json.dumps(merged_mcp, ensure_ascii=False),
        )

        skill_sync = (
            _sync_agent_skills(
                args.multica,
                workspace_id=args.workspace_id,
                agent_id=aid,
                available_zips=skill_zips,
                imported_cache=imported_cache,
            )
            if not args.skip_skills
            else {"status": "skipped", "changes": []}
        )

        # Read-back verification
        verified = _multica(args.multica, ["agent", "get", aid], workspace_id=args.workspace_id)
        v_cfg = verified.get("mcp_config") or {}
        if isinstance(v_cfg, str):
            v_cfg = json.loads(v_cfg)
        if verified.get("runtime_id") != target_runtime["id"]:
            raise RuntimeError(f"Runtime read-back verification failed for {aid}")
        if v_cfg != merged_mcp:
            raise RuntimeError(f"MCP read-back verification failed for {aid}")
        if new_model and verified.get("model") != new_model:
            raise RuntimeError(f"Model read-back verification failed for {aid}: expected {new_model}, got {verified.get('model')}")

        agent_results.append({
            "id": aid,
            "name": verified.get("name"),
            "runtime_id": verified.get("runtime_id"),
            "model": verified.get("model"),
            "mcp_servers": sorted((v_cfg.get("mcpServers") or {}).keys()),
            "removed_stale_cae_mcp": removed_keys,
            "skills": skill_sync,
            "verified": True,
        })

    switch_receipt = {
        "schema_version": 1,
        "switched_at": time.time(),
        "hostname": hostname,
        "install_root": str(install_root),
        "repo_commit": boot_receipt.get("repo_commit"),
        "target_runtime": plan["target_runtime"],
        "local_hypermesh": boot_receipt.get("local_hypermesh"),
        "local_abaqus": boot_receipt.get("local_abaqus"),
        "hpcbridge_config": boot_receipt.get("hpcbridge_config"),
        "threebar_config": boot_receipt.get("threebar_config"),
        "stiffness_post_config": boot_receipt.get("stiffness_post_config"),
        "machine_env": boot_receipt.get("machine_env"),
        "user_path": path_result,
        "runtime_info": (boot_receipt.get("verification") or {}).get("runtime_info"),
        "mcp_verification": (boot_receipt.get("verification") or {}).get("mcp"),
        "agents": agent_results,
        "status": "switched",
    }
    BOOT.write_receipt(install_root / "switch-receipt.json", switch_receipt)
    print(json.dumps(switch_receipt, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
