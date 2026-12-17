# Portable integration

Install this project or its wheel in Python >=3.11. Core/API/CLI use only the standard library; install `pingbigaimesh-bridge[mcp]` for MCP. Native execution requires Windows HyperMesh 2020 hmbatch.exe; configure it on the execution machine.

Standard MCP descriptor: `command=<installed-python>`, `args=["-m","pingbigaimesh.mcp_server","--home",<data>,"--transport","stdio"]`. `scripts/export-mcp.py` creates a current-machine connection JSON. Copy `SKILL.md` plus docs into the other Agent's skill directory; no core code imports that Agent. Configuration/virtual environments/runtime files are machine-local.

## Input and output contract

```python
from pingbigaimesh.api import API
api = API(home="<执行机上的数据目录>")
planned = api.call("pingbigaimesh_plan", {
    "input_path": "<执行机上的 shield.step>",
    "component_names": ["SHIELD-R-STEEL"], "side": "FRONT", "stage": "auto",
})
# STP/STEP destination: same directory, <input stem>-mesh.hm
# For .hm input, omit output_path; the accepted mesh replaces the input atomically.
```

`output_path` is optional. For HM it must be omitted or equal to the input. For STP/STEP it may only name the fixed `<input stem>-mesh.hm`; an existing destination is refused. Input, parameters, code and software configuration are frozen at submission. Only hmbatch.exe is accepted; no GUI is launched. Unless explicitly requested, the original script defaults are used.

Alternatively use `solid_ids: [101,102]`, not both selectors. Parameters: mesh_size, mesh_min_size, jacobian, solder_height. Body and solder layer counts are fixed at one. replace_solder is an explicit top-level boolean; it is not applicable to surface-only plans.

## Algorithm source

The designated source identifiers are `PluginResourcePack/Mesh/SolidMixedMesh.tcl` and its `PluginResourcePack/Mesh/model_transaction.tcl` dependency (relative provenance labels, not runtime paths; actual locations come from user/deployment configuration). The package vendors both files byte-for-byte. `src/pingbigaimesh/native/source_contract.json` records their SHA-256 values (`57b6e5740fe066cbb1b10730aa187d8462fb93a7f3ab09e556f0239e98111c0e` and `a838c53be9b022c232ffaae251371fbd6139e2e899177626566142c6fe6733c0`), procedure counts and procedure fingerprints. The headless driver sets `::SolidMixedMesh::NoGui=1`, sources the original files and calls the original `Generate` / `GenerateCore` procedures. The adapter only translates portable requests and receipts; it does not rewrite meshing, node merge, volume offset, solder, replacement or rollback algorithms. GUI callbacks are never executed.

## Recovery contract

`allow_surface_pending=true` is valid only for `surface`. If source quality fails after Tria3/Quad4 shells exist, the result is `status=partial`, `meshing_status=surface_pending`, `validation_status=not_passed`, `required_input_state="input HM must contain saved source shell mesh"`, `solver_ready=false`; quality is not reported as passed and no diagnostic HM is published or returned. The result returns only the last trusted HM (or the original input; STP/STEP with no accepted mesh returns zero files) and all intermediate files are deleted. The caller must supply a repaired HM containing the saved source-shell mesh for the selected solids, then create a new `volume` plan with the same selectors. Partial results cannot be retried.

## Tools and transports

Tool registry (11): runtime_info, inspect, check, plan, run, job_status, job_result, job_log, cancel_job, retry_job, list_jobs, prefixed `pingbigaimesh_`. `pingbigaimesh tools` and `API.tools()` expose the canonical schemas. Generic CLI accepts `call <tool> --json-file request.json --wait`.

Optional plugin entrypoint: `pingbigaimesh.plugin.register(ctx, home=..., config_path=...)`. The host maps `ctx.register_tool(name, toolset, handler, schema)` to its tool system; handler returns JSON and schema.parameters is MCP's inputSchema. Hermes adapter is an example. The runtime and API remain transport-neutral, so another plugin system can call the API directly. `scripts/install-plugin.py --target <new-folder>` exports a skill/plugin bundle without changing Agent global config.

Software precedence is per-call hypermesh_path > PINGBIGAIMESH_HYPERMESH_PATH > config. --home/PINGBIGAIMESH_HOME, --config/PINGBIGAIMESH_CONFIG and PINGBIGAIMESH_RUNTIME control locations; relative storage resolves from the config file.

## Job state and cleanup

Active jobs use a temporary SQLite ledger and a cross-process native lock. Cleaned terminal jobs are retained in the current process memory so results can be queried repeatedly and confirmed retries remain available. When every job is terminal and cleaned, the ledger and WAL/SHM are deleted. The shared native.lock inode is retained so deleting it cannot split concurrent waiters onto different lock files. Frozen inputs, Tcl, logs, JSON, temporary HMs and other intermediate files are removed at terminal cleanup; failures return `fallback_path` / `fallback_sha256`. Confirmed retry is a full rerun from unchanged input, with frozen software configuration. Cancellation/timeout/cleanup failures do not publish a new output. Only a nested completed, independently validated run result with output_path is a deliverable. surface-stage delivery is only a source mesh, not a completed body.

Global-Z FRONT/BACK, native basic thickness, native inward offset, BACK planar correction and native exterior-face extraction follow the upstream conventions. Source geometry/old references are protected; solder bottom nodes reuse the completed body. This is not a general curved-CAD reconstruction or solver connection generator. Native deployment status is documented in VERIFICATION.md.
