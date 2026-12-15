"""MCP boundary: identity is required, tools match the declared contract."""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from geom_clean.caller import Caller
from geom_clean.config import Config
from geom_clean.mcp.server import build_server, caller_from_arguments
from geom_clean.mcp_client import EXPECTED_TOOLS, server_arguments


def arguments(caller_id: str = "", workspace: str = "") -> SimpleNamespace:
    return SimpleNamespace(caller_id=caller_id, workspace_root=workspace)


class CallerFromArgumentsTests(unittest.TestCase):
    def test_requires_both_identity_and_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(SystemExit):
                caller_from_arguments(arguments())
            with self.assertRaises(SystemExit):
                caller_from_arguments(arguments(caller_id="user-a"))
            with self.assertRaises(SystemExit):
                caller_from_arguments(arguments(workspace=folder))
            caller = caller_from_arguments(arguments("user-a", folder))
            self.assertEqual(caller.caller_id, "user-a")

    def test_environment_supplies_the_identity_when_arguments_are_absent(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"GEOM_CLEAN_CALLER_ID": "env-user", "GEOM_CLEAN_WORKSPACE": folder}):
                caller = caller_from_arguments(arguments())
            self.assertEqual(caller.caller_id, "env-user")


class BuildServerTests(unittest.TestCase):
    def test_refuses_to_build_without_a_caller(self):
        with self.assertRaises(ValueError):
            build_server("geom_check", Config.load(), None)

    def test_registers_exactly_the_declared_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            caller = Caller.create("user-a", folder)
            for service, expected in EXPECTED_TOOLS.items():
                server = build_server(service, Config.load(), caller)
                names = {tool.name for tool in asyncio.run(server.list_tools())}
                self.assertEqual(names, expected, service)


class SpawnArgumentsTests(unittest.TestCase):
    def test_spawned_servers_receive_the_injected_identity(self):
        argv = server_arguments("config.json", "user-a", "D:\\ws")
        self.assertIn("--caller-id", argv)
        self.assertIn("user-a", argv)
        self.assertIn("--workspace-root", argv)
        self.assertIn("D:\\ws", argv)


class FailClosedProcessTests(unittest.TestCase):
    def test_server_process_refuses_to_start_without_identity(self):
        root = Path(__file__).resolve().parents[1]
        completed = subprocess.run([sys.executable, "-m", "geom_clean.mcp.geom_check_server"],
                                   cwd=root, capture_output=True, text=True, timeout=60,
                                   env={**os.environ, "PYTHONPATH": str(root / "src"), "GEOM_CLEAN_CALLER_ID": "", "GEOM_CLEAN_WORKSPACE": ""})
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("caller", (completed.stderr + completed.stdout).lower())


if __name__ == "__main__":
    unittest.main()
