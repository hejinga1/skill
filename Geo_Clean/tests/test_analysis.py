"""Geometry analysis helpers: topology rings, gap location, identity and intent."""
from __future__ import annotations

import unittest

from geom_clean.analysis import (
    boundary_rings,
    configured_intent,
    connected_groups,
    gap_location,
    surface_identity,
)
from geom_clean.config import Config


def line(line_id: int, points: list[tuple[float, float, float]], surface_ids: list[int]) -> dict:
    return {"id": line_id, "endpoints": [list(p) for p in points], "surface_ids": surface_ids,
            "bbox": [min(p[0] for p in points), min(p[1] for p in points), min(p[2] for p in points),
                     max(p[0] for p in points), max(p[1] for p in points), max(p[2] for p in points)]}


class ConnectedGroupsTests(unittest.TestCase):
    def test_groups_share_adjacency_and_stay_deterministic(self):
        groups = connected_groups({1, 2, 3, 4}, {1: {2}, 2: {1}, 3: {4}, 4: {3}})
        self.assertEqual(groups, [[1, 2], [3, 4]])

    def test_isolated_nodes_form_singletons(self):
        self.assertEqual(connected_groups({7}, {}), [[7]])


class BoundaryRingsTests(unittest.TestCase):
    def test_complete_cycle_is_a_ring(self):
        lines = {
            1: line(1, [(0, 0, 0), (1, 0, 0)], [10]),
            2: line(2, [(1, 0, 0), (1, 1, 0)], [10]),
            3: line(3, [(1, 1, 0), (0, 1, 0)], [10]),
            4: line(4, [(0, 1, 0), (0, 0, 0)], [10]),
        }
        rings, bad = boundary_rings([1, 2, 3, 4], lines, 1e-6)
        self.assertEqual(rings, [[1, 2, 3, 4]])
        self.assertEqual(bad, [])

    def test_open_chain_is_rejected_not_splined(self):
        lines = {
            1: line(1, [(0, 0, 0), (1, 0, 0)], [10]),
            2: line(2, [(1, 0, 0), (2, 0, 0)], [10]),
            3: line(3, [(2, 0, 0), (3, 0, 0)], [10]),
        }
        rings, bad = boundary_rings([1, 2, 3], lines, 1e-6)
        self.assertEqual(rings, [])
        self.assertEqual(bad, [1, 2, 3])

    def test_malformed_endpoints_are_reported(self):
        lines = {1: {"id": 1, "endpoints": [(0, 0, 0)], "surface_ids": [10]}}
        rings, bad = boundary_rings([1], lines, 1e-6)
        self.assertEqual(rings, [])
        self.assertEqual(bad, [1])


class GapLocationTests(unittest.TestCase):
    def test_returns_bbox_center_and_dimensions(self):
        lines = {i: line(i, [(float(i), 0, 0), (float(i) + 2, 4, 6)], [10]) for i in (1, 2)}
        location = gap_location([1, 2], lines)
        self.assertEqual(location["bbox"], [1, 0, 0, 4, 4, 6])
        self.assertEqual(location["position"], [2.5, 2, 3])
        self.assertEqual(location["dimensions"], [3, 4, 6])

    def test_missing_boxes_report_unavailable(self):
        lines = {1: {"id": 1, "bbox": None}}
        location = gap_location([1], lines)
        self.assertEqual(location["location_method"], "unavailable")


class SurfaceIdentityTests(unittest.TestCase):
    def test_identity_is_geometry_bound_and_stable(self):
        lines = {1: line(1, [(0, 0, 0), (1, 0, 0)], [10])}
        lines[1]["samples"] = [[0, 0, 0], [1, 0, 0]]
        surface = {"bbox": [0, 0, 0, 1, 1, 1], "area": 2.0, "edges": [1]}
        first = surface_identity(surface, lines, 1e-6)
        self.assertIsNotNone(first)
        self.assertEqual(first, surface_identity(dict(surface), lines, 1e-6))

    def test_missing_samples_or_area_yield_no_identity(self):
        lines = {1: {"id": 1, "samples": []}}
        self.assertIsNone(surface_identity({"bbox": [0] * 6, "area": 1.0, "edges": [1]}, lines, 1e-6))
        self.assertIsNone(surface_identity({"bbox": [0] * 6, "area": None, "edges": [1]}, lines, 1e-6))


class ConfiguredIntentTests(unittest.TestCase):
    def test_patterns_win_over_default_intent(self):
        config = Config(sheet_component_patterns=["*_skin"], solid_component_patterns=["bracket*"], part_intent="auto")
        self.assertEqual(configured_intent("body_skin", config), "sheet")
        self.assertEqual(configured_intent("bracket_01", config), "solid")
        self.assertEqual(configured_intent("other", config), "auto")


if __name__ == "__main__":
    unittest.main()
