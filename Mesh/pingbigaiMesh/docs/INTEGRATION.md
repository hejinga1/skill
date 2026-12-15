# Portable integration

Install this project or its wheel in Python >=3.11. Core/API/CLI use only the standard library; install `pingbigaimesh-bridge[mcp]` for MCP. Native execution requires Windows HyperMesh 2020 hmbatch.exe; configure it on the execution machine.

Standard MCP descriptor: `command=<installed-python>`, `args=["-m","pingbigaimesh.mcp_server","--home",<data>,"--transport","stdio"]`. `scripts/export-mcp.py` creates a current-machine connection JSON. Copy `SKILL.md` plus docs into the other Agent's skill directory; no core code imports that Agent. Configuration/virtual environments/runtime files are machine-local.

```python
from pingbigaimesh.api import API
api = API(home="C:/mesh-data")
planned = api.call("pingbigaimesh_plan", {
    "input_path": "C:/models/shield.hm", "output_path": "C:/models/new-shield.hm",
    "component_names": ["SHIELD-R-STEEL"], "side": "FRONT", "stage": "auto",
})
```

Alternatively use `solid_ids: [101,102]`, not both selectors. Parameters: mesh_size, mesh_min_size, jacobian, solder_height. Body and solder layer counts are fixed at one. replace_solder is an explicit top-level boolean; it is not applicable to surface-only plans.

Recovery contract: `allow_surface_pending=true` is valid only for `surface`. If source quality fails after Tria3/Quad4 shells exist, the result is `status=partial`, `meshing_status=surface_pending`, `validation_status=not_passed`, `resume_stage=volume`, `solver_ready=false`; quality is not reported as passed. Repair the published HM in a CAE session, then create a new `volume` plan with the same selectors. Volume consumes the saved source shells and does not rerun source meshing. Partial results cannot be retried.

Tool registry (11): runtime_info, inspect, check, plan, run, job_status, job_result, job_log, cancel_job, retry_job, list_jobs, prefixed `pingbigaimesh_`. `pingbigaimesh tools` and `API.tools()` expose the canonical schemas. Generic CLI accepts `call <tool> --json-file request.json --wait`.

Optional plugin entrypoint: `pingbigaimesh.plugin.register(ctx, home=..., config_path=...)`. The host maps `ctx.register_tool(name, toolset, handler, schema)` to its tool system; handler returns JSON and schema.parameters is MCP's inputSchema. Hermes adapter is an example. The runtime and API remain transport-neutral, so another plugin system can call the API directly. `scripts/install-plugin.py --target <new-folder>` exports a skill/plugin bundle without changing Agent global config.

Software precedence is per-call hypermesh_path > PINGBIGAIMESH_HYPERMESH_PATH > config. --home/PINGBIGAIMESH_HOME, --config/PINGBIGAIMESH_CONFIG and PINGBIGAIMESH_RUNTIME control locations; relative storage resolves from the config file.

Jobs pin input/code/config; consumers sharing the same runtime share the SQLite job store and OS native lock. Results/logs persist and may be queried repeatedly; confirmed retry is a full rerun from unchanged input, with frozen software configuration. Cancellation/timeout/cleanup failures do not publish output. Only a nested completed, independently validated run result with output_path is a deliverable. surface-stage delivery is only a source mesh, not a completed body.

Global-Z FRONT/BACK, native basic thickness, native inward offset, BACK planar correction and native exterior-face extraction follow the upstream conventions. Source geometry/old references are protected; solder bottom nodes reuse the completed body. This is not a general curved-CAD reconstruction or solver connection generator. Native deployment status is documented in VERIFICATION.md.
