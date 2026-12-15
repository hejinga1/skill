"""Installed-package resource and data-root regressions; no CAE launches."""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from geom_clean.config import Config
from geom_clean.mcp_client import McpServices


class PackagingTests(unittest.TestCase):
    def test_installed_default_root_is_not_package_installation(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {}, clear=True), \
                 patch('geom_clean.config.PROJECT_ROOT', Path(folder)/'site'), \
                 patch('geom_clean.config.Path.home', return_value=Path(folder)/'user'):
                cfg = Config.load()
            self.assertEqual(cfg.project_root, Path(folder)/'user'/'.geom-clean')
            self.assertEqual(cfg.timeout_seconds, 180)
            self.assertFalse(cfg.project_root.exists())

    def test_explicit_private_config_resolves_relative_software_and_staging(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root/'batch.exe').write_bytes(b'fixture')
            path = root/'private.yaml'
            path.write_text('hmbatch_path: batch.exe\nstaging_dir: staging\n', encoding='utf-8')
            with patch.dict(os.environ, {}, clear=True):
                cfg = Config.load(path)
            self.assertEqual(cfg.executable(), root/'batch.exe')
            self.assertEqual(cfg.scratch_root(), root/'staging')

    def test_manifest_is_packaged_not_required_in_private_root(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cfg = Config(project_root=root, staging_dir=str(root/'runtime'))
            async def check():
                with patch('geom_clean.mcp_client.stdio_client', side_effect=RuntimeError('transport fixture')) as spawn:
                    with self.assertRaisesRegex(RuntimeError, 'transport fixture'):
                        async with McpServices(cfg, workspace_root=root/'workspace'):
                            pass
                    self.assertEqual(spawn.call_count, 1)
                    self.assertEqual(spawn.call_args.args[0].args[1], 'geom_clean.mcp.cad_io_server')
            asyncio.run(check())
            self.assertFalse((root/'config/mcp_servers.json').exists())
