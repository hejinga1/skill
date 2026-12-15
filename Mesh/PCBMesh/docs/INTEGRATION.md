# Portable integration

## Install on another machine / Agent

1. Copy this project or install its wheel using Python >=3.11: `python -m pip install pcbmesh-bridge[mcp]` (or a local wheel).
2. Supply a machine-local `config.toml`; set `[software] hypermesh_path` to the licensed Windows HyperMesh 2020 hmbatch.exe. Native paths are never guessed from the original plugin pack.
3. Place `SKILL.md` and this docs folder in the Agent's skill location. `scripts/install-plugin.py --target <new-folder>` can export a skill/plugin bundle.
4. Configure standard MCP `command=<installed Python>`, `args=["-m","pcbmesh.mcp_server","--home",<data>,"--transport","stdio"]`. The same module works in any stdio MCP consumer; no Agent library is imported by the core.

Use `scripts/export-mcp.py --python <installed-python> --home <data> --output <connection.json>` to generate a descriptor with current-machine paths. Installation does not edit any Agent global configuration.

## Python / CLI / plugin

```python
from pcbmesh.api import API
api = API(home="/your/data", config_path="/your/config.toml")
tools = api.tools()
result = api.call("pcbmesh_plan", {
    "input_path": "C:/models/board.hm", "output_path": "C:/models/new-board.hm",
    "pcb_component_name": "PCB-R-PCB343",
    "chips": [{"component_name": "U1-R-CHIP", "direction": "TOP",
               "solder_height": 0.2, "solder_layers": 4}],
})
```

All tool arguments/results use JSON objects. Generic CLI: `pcbmesh call <tool> --json-file request.json --wait`. Typed CLI commands are documented in README. Invalid requests return a JSON error and do not start native processes.

`pcbmesh.plugin.register(ctx, home=..., config_path=...)` expects `ctx.register_tool(name, toolset, handler, schema)`. `schema.parameters` is the same inputSchema exposed by MCP; handler returns JSON. Adapt this small registration surface to other plugin frameworks, or directly use `API.tools()` / `API.call()`. Hermes's optional adapter uses the same registration function and requires the package installed in the Agent Python.

## Tool contract (11)

runtime_info, inspect, check, plan, run, job_status, job_result, job_log, cancel_job, retry_job, list_jobs; prefix `pcbmesh_`.

plan stage: all/chips/board/split/surface/volume/continue/cleanup_work/delete_chip_mesh/delete_silkscreen. A chips row has component_name, direction TOP/BOTTOM, positive solder_height, integer solder_layers, optional package. delete_silkscreen instead accepts explicit line_ids and can omit chips. No arbitrary Tcl or shell is accepted.

Version 0.2 adds three planned options: reuse_chip_mesh (all/chips), replace_pcb_mesh (all/board/volume), pad_component_names (all/chips). Reuse validates original body/solder/film cells and can extract missing chip film. Replacement builds/validates candidates, then replaces PCB/film cells and updates only the requested named COAT/MO sets, retaining their IDs. Non-target references must remain live. Chip cleanup retains collectors and clears all solder-material variants matching the exact chip base prefix. `native.operations` reports created/reused/replaced actions. These options are in the same API/CLI/MCP/plugin schema.

Recovery contract: `allow_face_pending=true` is valid only for `surface`. If face quality fails after shell elements exist, the published result is `status=partial`, `meshing_status=face_pending`, `validation_status=not_passed`, `resume_stage=continue`, `solver_ready=false`; quality is not reported as passed. Repair that HM, then create a new `continue` plan with the same board/chip rows to consume the saved `__PCBMesh_WORK_<PCB>` Quad4 mesh. `cleanup_work` removes historical work collectors without touching ordinary collectors. Partial results cannot be retried.

The upstream source contract and feature map are shipped as `PCB-TCL-COVERAGE.md`; the optional audit script reads an explicitly supplied PCB.tcl and reports its hash/procedures. No upstream directory is accessed at runtime.

`--home`/PCBMESH_HOME, `--config`/PCBMESH_CONFIG, PCBMESH_RUNTIME control data/config/storage. Software precedence: per-call hypermesh_path > PCBMESH_HYPERMESH_PATH > software.hypermesh_path. Config-relative storage paths remain relocatable.

Jobs pin input/code/config, share SQLite/OS locking, and survive client exit. A queued reply is not mesh acceptance. job_result outer success means the query succeeded; inspect/check never publish a model. Run delivery requires its nested completed result with independent validation passed and output_path. Logs/results are retained; retries rerun the original input after confirmation. Existing output paths and modified inputs/code require a new plan.

Input is HM; physical dimensions retain model units. PCB/chip faces follow global Z, pads are closed circles/rectangles on the PCB collector. Board/film names are derived from exact R/I names. A stage output may intentionally hold the PCB work component; final volume cleans that component only. Existing node/element-level connections are not automatically remapped to generated meshes.
