import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tet_mesh_opt.api import API
from tet_mesh_opt.config import Config, ConfigurationError
from tet_mesh_opt.contracts import InputError, native_parameters, validate
from tet_mesh_opt.store import Store
from tet_mesh_opt.util import file_lock, process_identity


class Contracts(unittest.TestCase):
    def test_missing_simlab_reminds_user_without_launch(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
            api = API(folder)
            result = api.call("tet_mesh_runtime_info")
            self.assertEqual(result["status"], "needs_configuration")
            self.assertIn("SimLab", "".join(result["warnings"]))
            self.assertFalse(Path(folder, ".runtime").exists())

    def test_non_object_requests_are_not_silently_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            for value in ([], 0, False, ""):
                result = API(folder).call("tet_mesh_runtime_info", value)
                self.assertFalse(result["success"])
                self.assertEqual(result["error_code"], "INVALID_ARGUMENTS")

    def test_config_environment_and_single_call_precedence(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("configured.bat", "environment.bat", "override.bat"):
                (root / name).touch()
            (root / "config.toml").write_text("[software]\nsimlab_path='configured.bat'\n")
            with patch.dict(os.environ, {"TET_MESH_OPT_SIMLAB_PATH": str(root / "environment.bat")}):
                config = Config.load(root)
                self.assertEqual(config.simlab_path, str(root / "environment.bat"))
                if os.name == "nt":
                    self.assertEqual(config.software("simlab_path", "override.bat"), root / "override.bat")

    def test_no_implicit_developer_installation(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
            config = Config.load(folder)
            with self.assertRaises(ConfigurationError) as error:
                config.software("simlab_path")
            self.assertEqual(error.exception.code, "SIMLAB_PATH_NOT_CONFIGURED")

    def test_strict_ids_and_nonfinite_rejected(self):
        base = {"input_model_path": "model.hm", "component_ids": [1]}
        for invalid in ([True], [1, 1], [0], []):
            with self.assertRaises(InputError):
                validate("tet_mesh_generate", {**base, "component_ids": invalid})
        for value in (float("nan"), float("inf"), True):
            with self.assertRaises(InputError):
                validate("tet_mesh_generate", {**base, "element_size": value})

    def test_stale_hash_contract_and_unknown_arguments(self):
        for values in ({"input_model_path": "x.hm", "expected_model_sha256": "stale"},
            {"input_model_path": "x.hm", "script": "arbitrary Tcl"}):
            with self.assertRaises(InputError):
                validate("tet_mesh_inspect", values)

    def test_scale_sensitive_merge_and_corner_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Config.load(folder)
            small = native_parameters({"element_size": 0.05, "minimum_size": 0.0025}, config)
            self.assertAlmostEqual(small["native_merge_tolerance"], 0.0005)
            for args in ({"native_merge_tolerance": 0.025}, {"minimum_size": 0.125},
                {"refine_corners": True, "corner_ratio": 2}, {"refine_corners": True, "corner_size": 0.05}):
                with self.assertRaises(InputError):
                    native_parameters(args, config)


class Persistence(unittest.TestCase):
    def test_queued_cancel_cannot_be_claimed_after_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder)
            store.create("job", "generate", {}, {})
            store.cancel("job")
            reopened = Store(folder)
            self.assertFalse(reopened.claim("job", os.getpid(), process_identity(os.getpid())))
            self.assertEqual(reopened.get("job")["status"], "cancelled")
            self.assertEqual(reopened.get("job")["result"]["error_code"], "CANCELLED")

    def test_job_claim_is_exclusive(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder)
            store.create("job", "generate", {}, {})
            self.assertTrue(store.claim("job", 1, "a"))
            self.assertFalse(Store(folder).claim("job", 2, "b"))

    def test_os_lock_contention_and_release(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "native.lock"
            with file_lock(path, 1):
                with self.assertRaises(TimeoutError):
                    with file_lock(path, 0.05):
                        self.fail("Concurrent native lock was acquired")
            with file_lock(path, 1):
                pass

    def test_process_identity_survives_handle_width(self):
        identity = process_identity(os.getpid())
        self.assertIsNotNone(identity)
        self.assertEqual(process_identity(os.getpid()), identity)


if __name__ == "__main__":
    unittest.main()
