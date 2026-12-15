from __future__ import annotations


def annotate_assemblies(summary: dict) -> dict:
    """Validate the native assembly graph and bind components to complete scopes.

    Native assemblies are a graph: a component or subassembly may have several
    parents. A shared ancestor alone is not proof of identical assembly scope.
    """
    assemblies = {row["id"]: row for row in summary["assemblies"]}
    components = {row["id"]: row for row in summary["components"]}
    if len(assemblies) != len(summary["assemblies"]) or len(components) != len(summary["components"]):
        raise ValueError("Duplicate native assembly/component IDs")
    parents = {aid: [] for aid in assemblies}
    memberships = {cid: [] for cid in components}
    for aid, row in assemblies.items():
        for child in row["child_assembly_ids"]:
            if child not in parents:
                raise ValueError(f"Assembly {aid} references missing subassembly {child}")
            parents[child].append(aid)
        for cid in row["component_ids"]:
            if cid not in memberships:
                raise ValueError(f"Assembly {aid} references missing component {cid}")
            memberships[cid].append(aid)
    paths = {}
    visiting = set()
    def assembly_paths(aid):
        if aid in visiting:
            raise ValueError(f"Cyclic assembly hierarchy at Assembly {aid}")
        if aid not in paths:
            visiting.add(aid)
            paths[aid] = [path + [aid] for parent in sorted(parents[aid]) for path in assembly_paths(parent)] if parents[aid] else [[aid]]
            visiting.remove(aid)
        return paths[aid]
    for aid, row in assemblies.items():
        row["parent_assembly_ids"] = sorted(parents[aid])
        row["paths"] = [{"ids": path, "names": [assemblies[i]["name"] for i in path]} for path in assembly_paths(aid)]
    for cid, row in components.items():
        expected = sorted(memberships[cid])
        if sorted(row["assembly_ids"]) != expected:
            raise ValueError(f"Component {cid} assembly membership disagrees with the native hierarchy")
        row["assembly_paths"] = [path for aid in expected for path in assemblies[aid]["paths"]]
        row["assembly_status"] = "verified" if expected else "verified_top_level"
    return summary


def classification_report(components: list[dict], plan: list[dict], name_candidates: list[dict],
                          require_assembly: bool = True) -> dict:
    by_id = {row["id"]: row for row in components}
    conflicts = []
    separated = set()
    if require_assembly:
        for candidate in name_candidates:
            scopes = {tuple(sorted(by_id[cid]["assembly_ids"])) for cid in candidate["source_ids"]}
            if len(scopes) > 1:
                separated.update(candidate["source_ids"])
                conflicts.append({"rule": candidate["rule"], "base": candidate["base"],
                    "source_ids": candidate["source_ids"], "source_names": candidate["source_names"],
                    "assembly_scopes": [list(scope) for scope in sorted(scopes)],
                    "reason": "Name candidates have different complete Assembly memberships; classify within each verified scope"})
    targets = {cid: row["target_name"] for row in plan for cid in row["source_ids"]}
    return {"status": "passed", "scope_conflicts": conflicts, "components": [
        {"component_id": row["id"], "name": row["name"], "assembly_ids": row["assembly_ids"],
         "assembly_paths": row["assembly_paths"], "assembly_status": row["assembly_status"],
         "action": "merge" if row["id"] in targets else "keep_separate" if row["id"] in separated else "keep",
         "target_name": targets.get(row["id"])} for row in components]}
