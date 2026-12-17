# Verification scope

## Current source-aligned build (2026-12-17)

- Python AST/compile checks cover the package; the complete offline suite currently passes 216 tests.
- The offline suite covers STP/STEP fixed-name output, HM in-place atomic publication, cancellation/failure preservation, source-contract fingerprints, original Tcl entrypoints, trusted-snapshot recovery, publication ownership, MCP schemas and terminal runtime cleanup.
- Actual stdio MCP discovery exposes 11 schemas, generates an STP/HM plan and refuses unconfirmed execution without creating runtime files.
- Mesh cross-package delivery/ownership regression: 17 tests passed.
- The designated source identifiers `PluginResourcePack/Mesh/SolidMixedMesh.tcl` and `PluginResourcePack/Mesh/model_transaction.tcl` are relative provenance labels, not runtime paths; actual source locations come from user/deployment configuration. Both files are vendored byte-for-byte. Their SHA-256 values (`57b6e5740fe066cbb1b10730aa187d8462fb93a7f3ab09e556f0239e98111c0e` and `a838c53be9b022c232ffaae251371fbd6139e2e899177626566142c6fe6733c0`), 47/10 procedure counts and procedure fingerprints match `src/pingbigaimesh/native/source_contract.json`.
- Headless Tcl loading proves `NoGui=1`, no Tk commands, and direct use of the original `Generate` / `GenerateCore` entrypoints.

## 当前原生验收记录（2026-12-17，仅绑定已验证代码哈希）

以下记录保留 2026-12-17 对当前源对齐版本的真实 HyperMesh 2020.0.0.71 隔离薄块验收；它不是任意复杂模型或后续代码改版的验收，也不代表其它未列路径已通过。已验证代码哈希为 `4fb429500bba5df442bf45e456b4bc47d36eeeb01e03ef6add5b29d691ac3fb2`。`native_end_to_end_verified=true` 仅绑定 `verified_code_sha256`；任何代码/原生资产变化都会使 `runtime_info.native_verified=false`，直到新的原生运行通过。历史验收记录不得替代当前代码的独立验收。

The native run exercised:

- STP import and single `<stem>-mesh.hm` delivery;
- HM in-place atomic delivery with before/after SHA-256;
- FRONT and BACK `auto`;
- `surface` followed by `volume` on the same HM path;
- old-solder replacement;
- cancellation preserving the original HM and confirmed retry completing;
- independent reload/quality/preservation validation for every mesh stage;
- no GUI launch and no runtime files remaining after terminal cleanup.

`native_end_to_end_verified=true` is bound to `verified_code_sha256`; any code/native asset change makes `runtime_info.native_verified=false` until a new native run passes.

## 验收范围与证据边界

The original algorithm provides native thin-solid detection, mixed source mesh, one-layer inward offset, qualified BACK plane correction, native solder extraction/replacement and `ModelTransaction` rollback. The portable layer adds isolated input freezing, STP import, independent reload validation, atomic single-HM publication and terminal cleanup; it does not rewrite the original mesh procedures.

Acceptance checks complete Jacobian coverage, supported Tria3/Quad4/Wedge6/Hex8 types, positive volume, degenerate/duplicate nodes/connectivity, exterior topology, per-body connectedness, inward layer paths, solder shared nodes/direction/height/actual path length, and old object/reference snapshots before and after independent reload. CAD volume fitting and complete solver card semantics are outside this contract. Source mesh below mesh_min_size fails rather than silently relaxing the requested quality floor.

The source-node merge/contraction path was exercised by the native thin-block run. The `allow_surface_pending` source-quality failure and caller-repaired `volume` continuation path has offline Python/Tcl-stub coverage only and still requires native acceptance. The tool does not return the pending HM. Offline tests, MCP discovery and prior-run records do not establish acceptance of arbitrary curved parts or later code revisions.

## Reproduce

```powershell
$env:PYTHONPATH = 'src'
python -m pytest tests -q -p no:cacheprovider
python scripts/verify-mcp.py
python scripts/verify-portability.py
python scripts/build-wheel.py --output dist
python scripts/verify-wheel.py
python scripts/verify-native.py --hypermesh-path <执行机上的 hmbatch.exe> --workspace <执行机上的既有验证父目录>
```

The native script prints the detailed result/hashes as JSON and removes its disposable fixture/runtime directory on exit. Remote CI is configured but not claimed as executed.
