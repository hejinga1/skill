"""Approximate component-name hints for review; never authorize model changes."""
from __future__ import annotations


def recommend_components(entries: list[dict]) -> dict:
    groups = {key: [] for key in (
        "metal_candidates", "plastic_candidates", "other_candidates", "mid_candidates",
        "mid_metal_candidates", "mid_plastic_candidates", "ambiguous_candidates",
    )}
    classified = []
    for entry in entries:
        name = entry["name"]
        upper = name.upper()
        mid_matches = [word for word in ("HSG", "MID") if word in upper]
        metal_match = next((word for word in ("METAL", "MET") if word in upper), None)
        plastic_match = next((word for word in ("PLASTIC", "PLA") if word in upper), None)
        keywords = mid_matches + [word for word in (metal_match, plastic_match) if word]
        if metal_match and plastic_match:
            material = "ambiguous"
        elif metal_match:
            material = "metal"
        elif plastic_match:
            material = "plastic"
        else:
            material = "unknown"
        is_midframe = bool(mid_matches)
        classified.append({"name": name, "is_midframe": is_midframe,
                           "material": material, "matched_keywords": keywords})
        if material in ("metal", "plastic"):
            groups[material + "_candidates"].append(name)
            if is_midframe:
                groups["mid_" + material + "_candidates"].append(name)
        else:
            groups["other_candidates"].append(name)
        if is_midframe:
            groups["mid_candidates"].append(name)
        if material == "ambiguous":
            groups["ambiguous_candidates"].append(name)
    return {**groups, "classification": {
        "method": "case_insensitive_name_substring", "requires_confirmation": True,
        "components": classified,
    }}
