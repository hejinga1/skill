# Included software and resources

- `vendor/threebar-assistant`: copied from `D:/skill/CreateModel/ThreeBar`, version 0.3.14, with local machine configuration and runtime state excluded. Its MIT LICENSE and original documentation are preserved. It contains the staged Python backend and archived HyperMesh Tcl/material resources. The 0.3.14 vendor refresh has not been validated on the target cloud desktop by this bridge project.
- `mcp` (optional Python dependency): not vendored in the source distribution. Install it and its transitive dependencies using their upstream package licenses. Generate a Windows/Python-specific offline wheelhouse if required.
- HyperMesh, SimLab, Python and Abaqus templates/licenses are NOT included. The operator supplies legally installed software and verifies its permissions, version and capabilities on the target machine.

No Multica/TeamX source or credential has been copied into this standalone project. The TeamX registration is a user-managed MCP configuration, not an installed platform plugin.
