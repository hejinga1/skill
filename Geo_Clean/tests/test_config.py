"""Config loading and validation; no HyperMesh process is started."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from geom_clean.config import Config


class ConfigTests(unittest.TestCase):
    def test_loads_the_shipped_example_without_local_overrides(self):
        config = Config.load()
        self.assertEqual(config.backend, "hypermesh")
        self.assertEqual(config.timeout_seconds, 180)
        self.assertTrue(config.component_name_rules)

    def test_merges_example_then_local_from_project_root(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "config").mkdir()
            (root / "config/config.example.yaml").write_text("timeout_seconds: 100\nhmbatch_path: ''\n", encoding="utf-8")
            (root / "config/config.local.yaml").write_text("timeout_seconds: 250\n", encoding="utf-8")
            with patch.dict(os.environ, {"GEOM_CLEAN_ROOT": str(root)}):
                config = Config.load()
        self.assertEqual(config.timeout_seconds, 250)
        self.assertEqual(config.project_root, root.resolve())

    def test_rejects_unknown_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.yaml"
            path.write_text("unknown_field: 1\n", encoding="utf-8")
            with self.assertRaises(Exception):
                Config.load(path)

    def test_rejects_unknown_name_rule(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.yaml"
            path.write_text("component_name_rules:\n  - rule: nope\n    pattern: x\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                Config.load(path)

    def test_rejects_name_rule_missing_required_captures(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.yaml"
            path.write_text("component_name_rules:\n  - rule: trailing_number\n    pattern: '^(?P<prefix>.*)$'\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                Config.load(path)

    def test_rejects_duplicate_name_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.yaml"
            path.write_text(
                "component_name_rules:\n"
                "  - rule: copy_suffix\n    pattern: '^(?P<base>.+)\\.(?P<copy>[0-9]+)$'\n"
                "  - rule: copy_suffix\n    pattern: '^(?P<base>.+)\\.(?P<copy>[0-9]+)$'\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                Config.load(path)

    def test_native_retries_default_to_two(self):
        self.assertEqual(Config().native_retries, 2)

    def test_merge_requires_assembly_defaults_true(self):
        self.assertTrue(Config().merge_requires_assembly)

    def test_repair_policy_defaults_to_ruled_stitch(self):
        config = Config.load()
        self.assertEqual(config.repair_policy.patch_method, "surfacecreateruled_selfstitch")
        self.assertEqual(config.repair_policy.stitch_tolerance, 0.01)

    def test_rejects_unknown_patch_method(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.yaml"
            path.write_text("repair_policy:\n  patch_method: nope\n", encoding="utf-8")
            with self.assertRaises(Exception):
                Config.load(path)

    def test_executable_rejects_missing_binary(self):
        with self.assertRaises(ValueError):
            Config(hmbatch_path="").executable()

    def test_scratch_root_falls_back_to_ascii_temp_for_non_ascii_staging(self):
        config = Config.load()
        with tempfile.TemporaryDirectory() as folder:
            non_ascii = Path(folder) / "模型目录"
            non_ascii.mkdir()
            scratch = config.model_copy(update={"staging_dir": str(non_ascii)}).scratch_root()
            self.assertTrue(str(scratch).isascii())
            self.assertTrue(scratch.is_dir())


if __name__ == "__main__":
    unittest.main()
