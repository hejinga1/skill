import asyncio
import importlib.util
from pathlib import Path

import pytest


def test_stdio_discovery_plan_and_confirmation_refusal(tmp_path):
    pytest.importorskip("mcp")
    path = Path(__file__).parents[1] / "scripts/verify-mcp.py"
    spec = importlib.util.spec_from_file_location("verify_envelopemesh_mcp", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    model = tmp_path / "model.hm"
    model.write_bytes(b"offline placeholder")
    result = asyncio.run(module.verify(tmp_path, model, tmp_path / "out.hm"))
    assert result["initialized"] and result["mcp_tools"] == 10
    assert not (tmp_path / ".runtime").exists()
