"""Component name grouping: Assembly gate on/off."""
from __future__ import annotations

import unittest

from geom_clean.assemblies import classification_report
from geom_clean.config import DEFAULT_RULES
from geom_clean.naming import organize_plan


def component(component_id: int, name: str, assembly_ids: list[int]) -> dict:
    return {"id": component_id, "name": name, "assembly_ids": assembly_ids,
            "assembly_paths": [], "assembly_status": "verified"}


class OrganizePlanTests(unittest.TestCase):
    def rows(self) -> list[dict]:
        return [
            component(1, "LTRB_R37G", [3]),
            component(2, "LTRB_R37G_body1", [4]),
            component(3, "LTRB_R37G_body2", [5]),
        ]

    def test_assembly_gate_rejects_different_scopes(self):
        self.assertEqual(organize_plan(self.rows(), DEFAULT_RULES, require_assembly=True), [])

    def test_name_only_merges_across_assembly_scopes(self):
        plan = organize_plan(self.rows(), DEFAULT_RULES, require_assembly=False)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["target_name"], "LTRB_R37G")
        self.assertEqual(plan[0]["target_id"], 1)
        self.assertEqual(sorted(plan[0]["source_ids"]), [1, 2, 3])
        self.assertEqual(plan[0]["assembly_ids"], [3, 4, 5])

    def test_name_only_creates_a_target_when_the_base_is_absent(self):
        rows = [component(1, "LTRB_R37G_1_body1", [3]), component(2, "LTRB_R37G_2_body2", [4])]
        plan = organize_plan(rows, DEFAULT_RULES, require_assembly=False)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["target_name"], "LTRB_R37G")
        self.assertIsNone(plan[0]["target_id"])

    def test_assembly_conflicts_are_only_reported_when_the_gate_is_on(self):
        rows = self.rows()
        plan = organize_plan(rows, DEFAULT_RULES, require_assembly=True)
        on = classification_report(rows, plan, [{"rule": "body_suffix", "base": "LTRB_R37G",
            "source_ids": [2, 3], "source_names": ["LTRB_R37G_body1", "LTRB_R37G_body2"]}], require_assembly=True)
        off = classification_report(rows, plan, [{"rule": "body_suffix", "base": "LTRB_R37G",
            "source_ids": [2, 3], "source_names": ["LTRB_R37G_body1", "LTRB_R37G_body2"]}], require_assembly=False)
        self.assertEqual(len(on["scope_conflicts"]), 1)
        self.assertEqual(off["scope_conflicts"], [])


if __name__ == "__main__":
    unittest.main()
