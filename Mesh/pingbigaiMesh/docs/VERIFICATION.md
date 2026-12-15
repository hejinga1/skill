# Verification scope

## Executed checks (2026-12-10)

- 28 offline tests passed, including portable contracts/lifecycle, strict selectors, confirmation, retention/retry, publication gating, MCP/plugins and real Tcl Hex8/Wedge6 logic.
- Actual stdio MCP discovery exposed 11 schemas, generated a plan and refused unconfirmed execution.
- Source relocation under isolated Python blocked Agent and sibling-mesh imports successfully.
- Non-editable wheel build and isolated target install passed, including native assets and portable SKILL/config/plugin exports.
- Windows HyperMesh 2020.0.0.71 passed native inspect, FRONT/BACK auto, surface/volume, check, old-solder replacement, actual cancellation and confirmed retry.

The native fixture is a separately generated 4 x 3 x 0.2 thin block; the replacement fixture also has a preexisting independent solder cell. Successful runs were saved and independently reloaded before publication. This is fixture evidence, not universal validation of arbitrary folded/curved covers.

This is a headless adaptation of SolidMixedMesh.tcl: native thin-solid detection, mixed source mesh, one-layer inward offset, qualified BACK plane repair and one-layer solder. Full-model transaction machinery is replaced by the isolated worker model and atomic delivery gate. No original PluginResourcePack files are required at runtime.

Acceptance checks complete Jacobian coverage, supported Tria3/Quad4/Wedge6/Hex8 types, positive volume, degenerate/duplicate nodes/connectivity, exterior topology, per-body connectedness, inward layer paths, solder shared nodes/Z displacement, and old object/reference snapshots before and after independent reload. CAD volume fitting and complete solver card semantics are outside this contract. Source mesh below mesh_min_size fails rather than silently relaxing the requested quality floor.

Owned Module membership, correctly nested removal inventories, live-ID filtering after native deletion, scoped tolerances and preserved retry records were exercised during integration. Failure checkpoints are diagnostic-only. Curved source normals use their CAD association; chord centroids are not treated as CAD-fit failures.

The source-node merge/contraction repair and `allow_surface_pending` / repaired-`volume` recovery path have offline Python/Tcl-stub coverage only. They have not yet been exercised on a real HyperMesh model; manual repair of a pending source HM and subsequent body/solder generation still require native acceptance.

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

The native script writes detailed result/hashes to a new `native-verification.json`; fixture/runtime files are excluded from distribution. Remote CI is configured but not claimed as executed.
