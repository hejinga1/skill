from __future__ import annotations

import fnmatch
import hashlib
import json
import math
from collections import defaultdict

from .config import Config


CHECK_NAMES = (
    "native_line_topology", "native_surface_area", "native_surface_boundary_loops",
    "native_solid_closed_bounds", "native_solid_volume", "native_surface_identity",
    "native_connected_object_intersections", "part_purpose_and_free_boundaries",
)


def connected_groups(ids: set[int], adjacency: dict[int, set[int]]) -> list[list[int]]:
    remaining = set(ids)
    groups = []
    while remaining:
        root = min(remaining)
        pending = [root]
        group = set()
        while pending:
            item = pending.pop()
            if item in group or item not in remaining:
                continue
            group.add(item)
            pending.extend(adjacency.get(item, set()))
        remaining.difference_update(group)
        groups.append(sorted(group))
    return groups


def boundary_rings(ids: list[int], lines: dict[int, dict], epsilon: float) -> tuple[list[list[int]], list[int]]:
    """Require complete cyclic boundary graphs; never spline arbitrary marks together."""
    endpoints = {}
    edges_at_vertex = defaultdict(list)
    bad = []
    for line_id in ids:
        points = lines[line_id].get("endpoints", [])
        if len(points) != 2 or any(len(p) != 3 or any(v is None or not math.isfinite(v) for v in p) for p in points):
            bad.append(line_id)
            continue
        vertices = [tuple(round(value / epsilon) for value in point) for point in points]
        endpoints[line_id] = vertices
        for vertex in vertices:
            edges_at_vertex[vertex].append(line_id)
    adjacency = {line: set() for line in endpoints}
    for attached in edges_at_vertex.values():
        for line in attached:
            adjacency[line].update(attached)
    rings = []
    for group in connected_groups(set(endpoints), adjacency):
        vertices = {v for line in group for v in endpoints[line]}
        if all(len(edges_at_vertex[v]) == 2 for v in vertices):
            rings.append(group)
        else:
            bad.extend(group)
    return rings, sorted(set(bad))


def gap_location(ids: list[int], lines: dict[int, dict]) -> dict:
    boxes = [lines[i].get("bbox") for i in ids]
    if any(not isinstance(box, list) or len(box) != 6 or any(v is None or not math.isfinite(v) for v in box) for box in boxes):
        return {"bbox": None, "position": None, "dimensions": None, "location_method": "unavailable"}
    box = [min(b[i] for b in boxes) for i in range(3)] + [max(b[i+3] for b in boxes) for i in range(3)]
    return {"bbox": box, "position": [(box[i]+box[i+3])/2 for i in range(3)],
            "dimensions": [box[i+3]-box[i] for i in range(3)], "location_method": "native_line_bounding_boxes"}


def surface_identity(surface: dict, lines: dict[int, dict], epsilon: float):
    """Bind source intent across saves by geometry, never by stale entity IDs.

    This key is only for provenance. Deletion requires the native full-shape
    identity test, and ambiguous source provenance is retained.
    """
    box = surface.get("bbox")
    area = surface.get("area")
    if not isinstance(box, list) or len(box) != 6 or not area or any(v is None or not math.isfinite(v) for v in box):
        return None
    edges = []
    for line_id in surface.get("edges", []):
        samples = lines.get(line_id, {}).get("samples", [])
        if not samples or any(len(p) != 3 or any(v is None or not math.isfinite(v) for v in p) for p in samples):
            return None
        points = tuple(tuple(round(v / epsilon) for v in p) for p in samples)
        edges.append(min(points, tuple(reversed(points))))
    if not edges:
        return None
    return hashlib.sha256(json.dumps([tuple(round(v/epsilon) for v in box),
            round(area/epsilon), sorted(edges)], separators=(",", ":")).encode()).hexdigest()


def configured_intent(name: str, config: Config) -> str:
    if any(fnmatch.fnmatchcase(name, pattern) for pattern in config.sheet_component_patterns):
        return "sheet"
    if any(fnmatch.fnmatchcase(name, pattern) for pattern in config.solid_component_patterns):
        return "solid"
    return config.part_intent


def analyze_snapshot(snapshot: dict, config: Config, context: dict | None = None) -> dict:
    context = context or {}
    components = {row["id"]: row for row in snapshot["summary"]["components"]}
    surfaces = {row["id"]: row for row in snapshot["surfaces"]}
    lines = {row["id"]: row for row in snapshot["lines"]}
    epsilon = config.geometry_precision
    errors = [{"type": "native_query", "message": message} for message in snapshot.get("errors", [])]
    capability_checks = {
        "native_line_topology": ["hm_getlinetype", "hm_linelength"],
        "native_surface_area": ["hm_getareaofsurface"],
        "native_surface_boundary_loops": ["hm_getsurfaceedges"],
        "native_solid_closed_bounds": ["hm_getsolidboundsforsurfaces"],
        "native_solid_volume": ["hm_getvolumeofsolid"],
        "native_surface_identity": ["*surfacemark_duplicate_check"],
        "native_connected_object_intersections": ["hm_collisioninit", "hm_collisionentitycreate", "hm_collisioncheck", "hm_collisionend"],
    }
    capabilities = snapshot["summary"].get("capabilities", {})
    # There is no volume predicate to evaluate before a solid exists. The
    # post-creation scan makes it required as soon as a solid is present.
    applicable = {name: True for name in CHECK_NAMES}
    applicable["native_solid_volume"] = bool(snapshot["solids"])
    applicable["native_surface_identity"] = any(sum(s["component_id"] == cid for s in surfaces.values()) > 1 for cid in components)
    unsupported = {name: [command for command in commands if capabilities.get(command) is False]
                   for name, commands in capability_checks.items()}
    unsupported = {name: commands for name, commands in unsupported.items() if commands and applicable[name]}
    errors.extend({"type": "unsupported_check", "check": name, "commands": commands,
                   "message": "Required native check capability is unavailable"} for name, commands in unsupported.items())
    free = set(snapshot["freeEdgeIds"])
    origins = context.get("origins")
    identities = {sid: surface_identity(row, lines, epsilon) for sid, row in surfaces.items()}
    if origins is None:
        origins = []
        for sid, surface in surfaces.items():
            name = components[surface["component_id"]]["name"]
            intent = configured_intent(name, config)
            if intent == "auto":
                intent = context.get("part_intents", {}).get(name, "unknown")
                if intent == "unknown" and len(components) == 1 and context.get("shape_count") == 1:
                    intent = context.get("step_intent", "unknown")
            component = components[surface["component_id"]]
            origins.append({"key": identities[sid], "intent": intent, "source_component": name,
                            "assembly_ids": component.get("assembly_ids", []), "assembly_paths": component.get("assembly_paths", [])})
    origin_map = defaultdict(list)
    for record in origins:
        if record.get("key"):
            origin_map[record["key"]].append(record)
    def source_intents(rows):
        return {r["intent"] for row in rows for r in origin_map.get(identities[row["id"]], [])}
    def source_names(rows):
        return {r["source_component"] for row in rows for r in origin_map.get(identities[row["id"]], [])}
    for solid in snapshot["solids"]:
        if not solid.get("closed") or not solid.get("volume") or solid["volume"] <= 0:
            errors.append({"type": "invalid_solid", "solid_id": solid["id"], "component_id": solid["component_id"], "message": "Solid does not have valid native closed bounds and positive volume"})
    if snapshot.get("nonmanifold_line_ids"):
        errors.append({"type": "nonmanifold", "line_ids": snapshot["nonmanifold_line_ids"], "message": "Native topology reports non-manifold surface edges"})
    for surface in surfaces.values():
        if surface.get("area") is None or surface["area"] <= 0:
            errors.append({"type": "invalid_surface", "surface_id": surface["id"], "message": "Surface has no measurable positive native area"})
    if not surfaces:
        errors.append({"type": "no_geometry", "message": "The input contains no CAD surfaces to validate"})

    # Native shape equality, original part provenance, and ownership are all
    # required. Bbox/area/sample equality alone never authorizes deletion.
    duplicate_ids = []
    duplicate_adjacency = defaultdict(set)
    for a, b in snapshot.get("duplicate_surface_pairs", []):
        duplicate_adjacency[a].add(b); duplicate_adjacency[b].add(a)
    for group in connected_groups(set(duplicate_adjacency), duplicate_adjacency):
        matched = [surfaces[sid] for sid in group]
        owned = [r for r in matched if r["solid_ids"]]
        unowned = sorted((r for r in matched if not r["solid_ids"]), key=lambda r: r["id"])
        if not unowned:
            continue  # Distinct real bodies may have coincident contact faces.
        if len(source_names(matched)) != 1 or any(not identities[r["id"]] for r in matched):
            errors.append({"type": "indeterminate_duplicate", "surface_ids": group,
                           "message": "Native identical faces have ambiguous/different original part provenance"})
            continue
        valid_owner = any(s["id"] in row["solid_ids"] and s.get("closed") and (s.get("volume") or 0) > 0
                          for row in owned for s in snapshot["solids"])
        if not valid_owner and source_intents(matched) not in ({"solid"}, {"sheet"}):
            errors.append({"type": "indeterminate_duplicate", "surface_ids": group,
                           "message": "Identical unowned faces lack a confirmed part purpose or valid solid representative"})
            continue
        duplicate_ids.extend(r["id"] for r in (unowned if owned else unowned[1:]))

    excluded = set(duplicate_ids)
    adjacency = {surface: set() for surface in surfaces if surface not in excluded}
    for line in lines.values():
        owners = set(line["surface_ids"]) - excluded
        for surface in owners:
            if surface in adjacency:
                adjacency[surface].update(owners)
    groups = connected_groups(set(adjacency), adjacency)
    volumetric_components = {s["component_id"] for s in snapshot["solids"] if s.get("closed") and (s.get("volume") or 0) > 0}
    native_closed = {frozenset(group) for group in snapshot.get("closed_surface_groups", [])}
    for group in native_closed:
        volumetric_components.update(surfaces[s]["component_id"] for s in group)
    for group in snapshot.get("intersection_surface_groups", []):
        relevant = sorted(set(group) - excluded)
        if relevant:
            errors.append({"type": "native_surface_intersection", "surface_ids": relevant,
                           "message": "Native collision check found intersections within one connected surface object"})
    gaps = []
    isolated_ids = []
    classifications = []
    solid_candidates = []
    classified_lines = set()
    parts = []
    for group in groups:
        rows = [surfaces[s] for s in group]
        comp_ids = {row["component_id"] for row in rows}
        group_edges = {line for row in rows for line in row["edges"]}
        boundary = sorted(free & group_edges)
        component = min(comp_ids)
        name = components[component]["name"]
        explicit = configured_intent(name, config)
        is_owned = any(row["solid_ids"] for row in rows)
        hints = source_intents(rows)
        hint = next(iter(hints)) if len(hints) == 1 else "unknown"
        intent = explicit if explicit != "auto" else "solid" if is_owned else hint
        if intent == "unknown" and frozenset(group) in native_closed:
            intent = "solid"
        parts.append({"component_id": component, "surface_ids": group, "intent": intent,
                      "assembly_ids": components[component].get("assembly_ids", []),
                      "assembly_paths": components[component].get("assembly_paths", []),
                      "source_components": sorted(source_names(rows)),
                      "evidence": "native solid ownership/closed bounds" if is_owned or frozenset(group) in native_closed
                      else "source CAD declaration/project policy" if intent != "unknown" else "insufficient part-purpose evidence"})
        # An explicit solid policy (e.g. solid_component_patterns) authorizes
        # removing standalone residue even before the part is merged into one
        # component; inferred intent still needs an already closed body.
        isolated = (not is_owned and len(group) == 1 and bool(boundary)
                    and intent == "solid" and len(source_names(rows)) == 1
                    and (component in volumetric_components or explicit == "solid"))
        if isolated:
            isolated_ids.extend(group)
            evidence = ("Unowned standalone residue in an explicitly solid part" if explicit == "solid"
                        else "Unowned standalone residue in a declared solid part with an already closed body")
            classifications.append({"classification": "isolated_surface_boundary", "line_ids": boundary,
                "surface_ids": group, "component_id": component, "evidence": evidence})
            classified_lines.update(boundary)
            continue
        if boundary:
            classified_lines.update(boundary)
            if intent == "sheet":
                classifications.append({"classification": "normal_open_boundary", "line_ids": boundary,
                    "surface_ids": group, "component_id": component, "evidence": "Open sheet/planar face intent"})
            elif intent == "solid" and not is_owned:
                rings, bad = boundary_rings(boundary, lines, epsilon)
                for ring in rings:
                    if len(comp_ids) != 1:
                        bad.extend(ring)
                        continue
                    gap = {"component_id": component, "surface_ids": group, "line_ids": ring,
                            "boundary_surface_ids": sorted({sid for lid in ring for sid in lines[lid]["surface_ids"]}),
                            "boundary_rings": [ring], "assembly_ids": components[component].get("assembly_ids", []),
                            "assembly_paths": components[component].get("assembly_paths", []), **gap_location(ring, lines),
                            "evidence": "Cyclic free boundary on a source-declared solid surface group"}
                    gaps.append(gap)
                    classifications.append({**gap, "classification": "gap_boundary"})
                if bad:
                    errors.append({"type": "incomplete_boundary", "component_id": component, "line_ids": sorted(set(bad)), "message": "Gap boundary is not a complete isolated cycle in one component"})
            else:
                classifications.append({"classification": "indeterminate", "line_ids": boundary,
                    "surface_ids": group, "component_id": component,
                    "evidence": "Purpose unknown, mixed sheet/solid intent, or free boundary belongs to a solid"})
                errors.append({"type": "indeterminate_boundary", "component_id": component,
                               "surface_ids": group, "line_ids": boundary,
                               "message": "Cannot establish whether the boundary is a gap, debris or a normal sheet outline"})
        elif not is_owned and frozenset(group) in native_closed and intent == "solid":
            if len(comp_ids) == 1:
                solid_candidates.append({"component_id": component, "surface_ids": group})
            else:
                errors.append({"type": "cross_component_shell", "surface_ids": group, "message": "Closed surface shell spans differently named components"})
        elif intent == "solid" and not is_owned:
            errors.append({"type": "invalid_closed_shell", "surface_ids": group, "message": "Surface group has no free edges but native closed-bounds validation failed"})
        elif intent == "unknown":
            errors.append({"type": "indeterminate_part", "surface_ids": group, "message": "Unowned surface group has no reliable purpose or native closed-shell evidence"})
        if intent == "wire":
            errors.append({"type": "unsupported_part_intent", "surface_ids": group,
                           "message": "Surface geometry cannot be validated as a standalone wire/point part"})
    unclassified = free - classified_lines
    duplicate_edges = {line for surface in duplicate_ids for line in surfaces[surface]["edges"]}
    unclassified.difference_update(duplicate_edges)
    if unclassified:
        errors.append({"type": "unclassified_free_edge", "line_ids": sorted(unclassified), "message": "Free edge could not be assigned to a classified surface group"})
    defects = [*errors, *({"type": "gap", **g} for g in gaps)]
    defects += [{"type": "surplus_surface", "surface_id": sid} for sid in isolated_ids + duplicate_ids]
    for defect in defects:
        sids = defect.get("surface_ids", [defect["surface_id"]] if "surface_id" in defect else [])
        lids = defect.get("line_ids", [])
        evidence = [sorted(identities.get(sid) or str(sid) for sid in sids),
                    sorted(str(lines.get(lid, {}).get("samples", lid)) for lid in lids)]
        defect["defect_id"] = hashlib.sha256(json.dumps([defect["type"], defect.get("check"), evidence, defect.get("solid_id"), defect.get("surface_id"),
                     defect.get("message")], sort_keys=True).encode()).hexdigest()[:16]
        defect["severity"] = "error" if defect["type"] in {"invalid_solid", "invalid_surface", "nonmanifold", "native_surface_intersection", "native_query", "invalid_closed_shell", "cross_component_shell", "incomplete_boundary", "unclassified_free_edge", "unsupported_check"} else "defect" if defect["type"] in {"gap", "surplus_surface"} else "unresolved"
    failures = {
        "native_line_topology": {"native_query", "nonmanifold", "unclassified_free_edge"},
        "native_surface_area": {"invalid_surface", "no_geometry"},
        "native_surface_boundary_loops": {"native_query", "incomplete_boundary"},
        "native_solid_closed_bounds": {"native_query", "invalid_solid", "invalid_closed_shell", "cross_component_shell"},
        "native_solid_volume": {"invalid_solid"},
        "native_surface_identity": {"native_query", "indeterminate_duplicate", "surplus_surface"},
        "native_connected_object_intersections": {"native_query", "native_surface_intersection"},
        "part_purpose_and_free_boundaries": {"indeterminate_boundary", "indeterminate_part", "unsupported_part_intent", "gap", "surplus_surface"},
    }
    return {"success": True, "geometry_valid": not (errors or gaps or isolated_ids or duplicate_ids),
            "summary": snapshot["summary"], "freeEdgeIds": snapshot["freeEdgeIds"],
            "freeEdgeCount": snapshot["freeEdgeCount"], "hasFreeEdge": snapshot["hasFreeEdge"],
            "selection_method": snapshot["selection_method"], "classifications": classifications,
            "gap_groups": gaps, "isolated_surface_ids": sorted(set(isolated_ids)),
            "duplicate_surface_ids": sorted(set(duplicate_ids)), "solid_candidates": solid_candidates,
            "parts": parts, "line_owners": snapshot["lines"], "surface_owners": snapshot["surfaces"],
            "solids": snapshot["solids"], "defects": defects,
            "model_context": {**context, "origins": origins},
            "repair_decision": "repair" if (isolated_ids and config.repair_policy.delete_isolated_surfaces) or (duplicate_ids and config.repair_policy.delete_duplicate_surfaces) or (gaps and config.repair_policy.patch_gap_line_groups) else "indeterminate" if defects else "skip",
            "errors": errors, "validation_scope": list(CHECK_NAMES),
            "checks": [{"name": name, "status": "not_checked" if not applicable[name] else "unsupported" if name in unsupported or any(d["type"] == "unsupported_part_intent" and name == "part_purpose_and_free_boundaries" for d in defects) else "indeterminate" if any(d["type"].startswith("indeterminate") and d["type"] in failures[name] for d in defects)
                        else "defect_found" if any(d["type"] in failures[name] for d in defects) else "passed",
                        "required": applicable[name], "applicable": applicable[name],
                        "reason": "No existing solids; verify volume after creation" if name == "native_solid_volume" and not applicable[name]
                        else "No same-component face pairs to compare" if not applicable[name] else "Native/topology check applies to current geometry"} for name in CHECK_NAMES]}
