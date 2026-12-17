# PCB.tcl → portable PCBMesh coverage

The source baseline is `PluginResourcePack/mesh/PCB.tcl`. `scripts/audit-upstream.py --source <PCB.tcl>` reports its SHA-256 and procedure inventory; no machine-specific source path is used at runtime.

| Original feature / procedures | Portable flow |
| --- | --- |
| SelectPCB, SelectChips, AddChipComps, inline row editing | inspect + explicit chip-row JSON and plan parameters |
| ChipNameSep, ChipBaseName, ChipFilmName | Exact R/I naming, derived solder/film/set names |
| ClosedLineShapeType and pad filtering procedures | Geometry-based rect/circle selection, overlap/perimeter filtering |
| SelectSolderLinesInBox | PCB collector plus explicit additional pad_component_names, scoped XY/Z filtering |
| MeshChipSolder | chips/all; optional reuse_chip_mesh validates existing solder |
| MeshChip, existing-mesh Find Faces branch | New body/film generation or validated body reuse + missing film extraction |
| PreparePCBMeshWork | split or automatic board preparation in a named CAD copy |
| MeshPCBFace, MeshPCBVolume, ContinuePCBMesh | surface/volume or board/all, with independent reload |
| ReplacePCBElements, FinalizePCBMesh | replace_pcb_mesh; retain PCB/film collector IDs and update named COAT/MO IDs |
| DeleteChipMesh(es) | Body/film and all <base>-SOLDER-R-* cells; related COAT/F0-HIS/MO sets and contact surfaces; retain collectors, properties and geometry |
| DeleteSelectedLines / silk selection | Explicit line_ids, restricted to free curves so unrelated CAD is retained |
| Savehm, GUI message/selection widgets | New explicit output HM, persistent job progress/logs, portable transports |

The original GUI remains a HyperMesh UI. SKILL/MCP/plugin callers use the same portable API instead of relying on Tk callbacks or global Tcl commands. The kernel is an adaptation, not a byte-identical copy: circular pads have a quality-gated O-grid and all output models pass a second-process reload gate.

Reuse and replacement are separate planned operations. Reused cells/film are checked against quality, placement and body-node membership. Named set updates are scoped to the requested chip/PCB names; other references must remain live and unchanged. Source HM and existing output files are never overwritten.
