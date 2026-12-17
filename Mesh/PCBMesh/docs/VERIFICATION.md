# Verification scope

## Current-code native acceptance gate

`native_end_to_end_verified=true` records the historical 0.2.0 HyperMesh run below; it is not a claim about the current source. `runtime_info.native_verified` is true only when that flag is true **and** `provenance.verified_code_sha256` exactly equals the current `runtime.code_digest()`.

`verified_code_sha256` is currently `null`: the current source has not been re-verified on a real HyperMesh, so `runtime_info.native_verified` is `false`. After a successful native run of the exact current code, record the digest printed before that run in `src/pcbmesh/native/provenance.json`; any subsequent Python/Tcl/JSON code change invalidates the match automatically. Do not populate this field from offline tests.

## Executed checks (2026-12-10)

- 223 offline tests passed: contracts, strict parameters, confirmation/fingerprints, result retention/retry, publication gating, MCP, plugins and real Tcl acceptance logic, including PCB.tcl parity extensions and face_pending/continue/cleanup_plan gates.
- Actual stdio MCP discovery exposed 11 canonical schemas; plan succeeded and unconfirmed run was refused.
- Relocated source probe under isolated Python blocked imports of Agent libraries and sibling mesh packages successfully.
- Non-editable wheel built successfully; isolated target installation verified all native assets, SKILL/config/docs and plugin exports, with no harness/sibling dependency.
- Windows HyperMesh 2020.0.0.71 native verification passed inspect, all, check, chips, board-from-chips, BOTTOM chips, split, surface, volume, chip cleanup and explicit free-line cleanup.
- 0.2.0 additionally passed existing chip/solder/film reuse, existing PCB/film replacement with named-set IDs retained, missing chip-film extraction, all-solder-material cleanup with retained collectors, regeneration and extra pad collectors. A PCB replacement with an unhandled foreign element reference was correctly refused and no output published.

The native fixture is a generated 4 x 3 x 0.3 PCB, 2 x 1 x 0.6 TOP/BOTTOM chip geometry and six radius-0.12 circular pads per side. Full and staged runs were independently reloaded, with original object/reference, exact set, positive volume, connectedness and Jacobian checks. This does not establish applicability to every PCB geometry.

The audited upstream PCB.tcl contains 92 procedures and has SHA-256 `1d4895e8a2b86188207c855f8c139b0b72adeab6a2086c40398949e7b5c7c1ca`; feature mapping is in `PCB-TCL-COVERAGE.md`.

The kernel is a headless adaptation of PCB.tcl, not a byte-identical GUI distribution. It copies pad curves, confines work to owned collectors, rejects existing output objects, and validates saved state in a second process. Snapshot coverage is IDs, geometry bounds, connectivity, ownership and referenced entity sets; this is not an audit of all solver card values.

Native acceptance covers complete Jacobian queries, supported shell/solid types, positive volumes, duplicate/degenerate connectivity, exterior topology, body connectedness, exact output set membership, PCB volume ratio, TOP/BOTTOM placement and original model references. split/surface/cleanup have stage-specific scopes. Solver readiness and spatial connectivity between independently generated PCB/chip/solder meshes are not claimed.

Native integration fixes include flat native ELSET lists, owned contact-surface/Module membership, work-surface topology ownership, scoped node/cleanup tolerances, ghost-node filtering and positive-Z solder source ordering for BOTTOM. Failed run checkpoints are temporary execution artifacts and are removed at terminal cleanup; no diagnostic HM is published.

The new `allow_face_pending` / `continue` / `cleanup_work` paths have offline Python/Tcl-stub coverage only. They have not yet been exercised on a real HyperMesh model; in particular, a caller-supplied repaired HM containing the required `__PCBMesh_WORK_<board>` surface mesh, continuation from that saved work component, and cleanup of multiple historical work collectors still require native acceptance. The tool does not return the pending HM.

## Reproduce

```powershell
$env:PYTHONPATH = 'src'
python -m pytest tests -q -p no:cacheprovider
python scripts/verify-mcp.py
python scripts/verify-portability.py
python scripts/build-wheel.py --output dist
python scripts/verify-wheel.py
python scripts/verify-native.py --hypermesh-path C:/YOUR_HYPERMESH/hmbatch.exe --workspace C:/YOUR_EXISTING_VERIFICATION_PARENT
```

Native scripts write `native-verification.json` with per-job results and hashes into a newly named verification folder. Runtime histories, fixtures and logs are not source distribution assets. Remote CI is configured but not asserted to have run.
