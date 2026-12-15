"""STEP metadata scanning without loading the whole file into a Python string."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from geom_clean.services import step_context


class StepContextTests(unittest.TestCase):
    def _scan(self, content: bytes) -> dict:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "part.stp"
            path.write_bytes(content)
            return step_context(path)

    def test_detects_shapes_names_and_millimetres(self):
        result = self._scan(
            b"SI_UNIT(.MILLI.,.METRE.);"
            b"MANIFOLD_SOLID_BREP('Bracket',#1);"
            b"SHELL_BASED_SURFACE_MODEL('Cover',#2);"
        )
        self.assertEqual(result["step_intent"], "unknown")
        self.assertEqual(result["shape_count"], 2)
        self.assertEqual(result["part_intents"], {"Bracket": "solid", "Cover": "sheet"})
        self.assertEqual(result["file_length_unit"], "mm")

    def test_comments_do_not_create_false_shapes_or_units(self):
        result = self._scan(
            b"/* MANIFOLD_SOLID_BREP('Fake',#1); SI_UNIT(.MILLI.,.METRE.); */"
            b"SHELL_BASED_SURFACE_MODEL('Real',#2);"
        )
        self.assertEqual(result["step_intent"], "sheet")
        self.assertEqual(result["shape_count"], 1)
        self.assertEqual(result["part_intents"], {"Real": "sheet"})
        self.assertEqual(result["file_length_unit"], "unknown")

    def test_conflicting_intent_for_one_name_is_unknown(self):
        result = self._scan(
            b"MANIFOLD_SOLID_BREP('Same',#1);"
            b"SHELL_BASED_SURFACE_MODEL('Same',#2);"
        )
        self.assertEqual(result["part_intents"], {"Same": "unknown"})

    def test_large_comment_before_shape_is_skipped(self):
        result = self._scan(b"/*" + b"x" * (1024 * 1024) + b"*/MANIFOLD_SOLID_BREP('Large',#1);")
        self.assertEqual(result["step_intent"], "solid")
        self.assertEqual(result["shape_count"], 1)
        self.assertEqual(result["part_intents"], {"Large": "solid"})


if __name__ == "__main__":
    unittest.main()
