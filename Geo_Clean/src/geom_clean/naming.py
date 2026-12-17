from __future__ import annotations

import re
from collections import defaultdict

from .config import DEFAULT_RULES


def organize_plan(components: list[dict], rules: list[dict] | None = None,
                  require_assembly: bool = True) -> list[dict]:
    """Evaluate name families, optionally gated by native Assembly membership.

    With ``require_assembly`` (default), only names sharing the same complete
    Assembly scope may merge. With it disabled, names alone decide the group;
    actual Assembly memberships are still reported for the merged plan.
    ``prefix`` rules group by the captured family base before suffix rules and
    preserve that base exactly, including trailing separators. ``alpha_suffix``
    rules group names that share the same leading letter base and differ only
    in trailing numeric segments.
    """
    by_name = {}
    for component in components:
        name = component["name"]
        if name in by_name:
            raise ValueError(f"Ambiguous component name: {name}")
        by_name[name] = component
    remaining = set(by_name)
    occupied = set(by_name)
    target_owner = {}
    plans = []
    scopes = {name: tuple(sorted(row.get("assembly_ids", []))) for name, row in by_name.items()}

    def scope_of(name: str) -> tuple:
        return scopes[name] if require_assembly else ()

    for priority, rule in enumerate(rules or DEFAULT_RULES, 1):
        regex = re.compile(rule["pattern"])
        candidates = defaultdict(list)
        parsed = {}
        for name in sorted(remaining):
            match = regex.fullmatch(name)
            if match:
                fields = match.groupdict()
                key = fields.get("base") or fields.get("prefix")
                candidates[(key, scope_of(name))].append(name)
                parsed[name] = fields
        for key, scope in sorted(candidates, key=lambda item: (-len(item[0]), item[0], item[1])):
            members = [name for name in candidates[(key, scope)] if name in remaining]
            numeric = rule["rule"] == "trailing_number"
            target = (key.rstrip("_- ") or key) if numeric else key
            if not numeric and target in remaining and target not in members and scope_of(target) == scope:
                members.append(target)
            if len(members) < 2:
                continue
            if numeric and len({parsed[name]["suffix"] for name in members}) < 2:
                continue
            owner = (priority, key, scope)
            target_id = None
            if target in by_name and target not in target_owner and scope_of(target) == scope and (target in remaining or target in members):
                target_id = by_name[target]["id"]
                if target not in members:
                    members.append(target)
            elif target in occupied:
                base = target
                number = 1
                while target in occupied:
                    target = f"{base}__merged_{number}"
                    number += 1
            occupied.add(target)
            target_owner[target] = owner
            source_rows = sorted((by_name[name] for name in members), key=lambda row: row["id"])
            assembly_ids = sorted({aid for name in members for aid in by_name[name].get("assembly_ids", [])})
            plans.append({"rule": rule["rule"], "priority": priority, "base": key,
                          "assembly_ids": assembly_ids, "assembly_paths": source_rows[0].get("assembly_paths", []),
                          "target_name": target, "target_id": target_id,
                          "source_ids": [row["id"] for row in source_rows],
                          "source_names": [row["name"] for row in source_rows],
                          "captures": {name: parsed.get(name, {"base_component": "true"}) for name in members}})
            remaining.difference_update(members)
    return plans
