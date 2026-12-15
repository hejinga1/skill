"""MCP boundary contract: tool names, input schemas, and per-tool deadlines."""
from __future__ import annotations

import unittest
from datetime import timedelta

from geom_clean.config import Config
from geom_clean.mcp_client import EXPECTED_TOOLS, REQUIRED_ARGUMENTS, tool_timeout, validate_tool_contract
from geom_clean.mcp_client import ToolError


class FakeTool:
    def __init__(self, name: str, required: set[str], properties: set[str] | None = None):
        self.name = name
        self.inputSchema = {"type": "object", "required": sorted(required),
                            "properties": {key: {"type": "string"} for key in (properties if properties is not None else required)}}


class ValidateToolContractTests(unittest.TestCase):
    def test_the_declared_contract_passes_validation(self):
        for service, names in EXPECTED_TOOLS.items():
            tools = [FakeTool(name, REQUIRED_ARGUMENTS[name]) for name in sorted(names)]
            validate_tool_contract(service, tools)

    def test_extra_or_missing_tool_names_fail(self):
        tools = [FakeTool("import_step", REQUIRED_ARGUMENTS["import_step"])]
        with self.assertRaises(ToolError):
            validate_tool_contract("cad_io", tools)

    def test_required_argument_mismatch_fails(self):
        tools = [FakeTool(name, REQUIRED_ARGUMENTS[name]) for name in sorted(EXPECTED_TOOLS["geom_check"])]
        tools[0] = FakeTool(tools[0].name, REQUIRED_ARGUMENTS[tools[0].name] | {"extra"})
        with self.assertRaises(ToolError):
            validate_tool_contract("geom_check", tools)

    def test_missing_property_fails(self):
        name = "scan_geometry"
        tools = [FakeTool(name, REQUIRED_ARGUMENTS[name], properties=set())]
        with self.assertRaises(ToolError):
            validate_tool_contract("geom_check", tools)


class ToolTimeoutTests(unittest.TestCase):
    def test_organize_components_covers_three_native_sessions(self):
        config = Config.load()
        single = tool_timeout(config, "geom_check", "scan_geometry")
        triple = tool_timeout(config, "cad_io", "organize_components")
        base = timedelta(seconds=config.timeout_seconds + config.lock_timeout_seconds + 5)
        buffer = timedelta(seconds=30 * (config.native_retries + 1))
        self.assertEqual(single, base + buffer)
        self.assertEqual(triple, 3 * base + buffer)


if __name__ == "__main__":
    unittest.main()
