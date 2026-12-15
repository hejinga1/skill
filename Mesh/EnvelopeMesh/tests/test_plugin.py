import importlib.util
from pathlib import Path

from envelopemesh.contracts import TOOLS


def test_plugin_registration_uses_shared_schemas_and_handlers():
    path = Path(__file__).parents[1] / "integrations/hermes/adapter/__init__.py"
    spec = importlib.util.spec_from_file_location("envelopemesh_plugin", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    class Context:
        def __init__(self):
            self.registered = []
        def register_tool(self, **kwargs):
            self.registered.append(kwargs)
    context = Context()
    module.register(context)
    assert {r["name"] for r in context.registered} == {t["name"] for t in TOOLS}
    for actual, expected in zip(context.registered, TOOLS):
        assert actual["schema"]["parameters"] == expected["inputSchema"]
        assert callable(actual["handler"])
