"""Optional Hermes-native adapter. Not installed/enabled automatically."""
from __future__ import annotations

import json


def register(ctx):
    from threebar.api import prepare_case, inspect_case, classify_step, execute_case

    def wrapped(handler):
        def call(args, **kwargs):
            try:
                return json.dumps(handler(**args), ensure_ascii=False)
            except Exception as exc:
                return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)
        return call

    schemas = {
        "threebar_prepare_case": (prepare_case, {"input_path": {"type": "string"}, "metal_component": {"type": "string"},
                                                 "plastic_component": {"type": "string"}, "output_dir": {"type": "string"},
                                                 "parameters": {"type": "object"}, "participate": {"type": "array", "items": {"type": "string"}},
                                                 "exclude": {"type": "array", "items": {"type": "string"}},
                                                 "rename_plastic_to": {"type": "string"},
                                                 "staged_hm": {"type": "boolean", "default": False},
                                                 "cohesive_pairs": {
                                                     "type": "array",
                                                     "items": {
                                                         "type": "array",
                                                         "items": {"type": "string"},
                                                         "minItems": 2,
                                                         "maxItems": 2,
                                                     },
                                                 }},
                                 ["input_path", "metal_component", "plastic_component"]),
        "threebar_inspect_case": (inspect_case, {"plan": {"type": "object"}}, ["plan"]),
        "threebar_classify_step": (classify_step, {"plan": {"type": "object"},
                                                   "metal_components": {"type": "array", "items": {"type": "string"}},
                                                   "plastic_components": {"type": "array", "items": {"type": "string"}},
                                                   "confirmed": {"type": "boolean", "default": False}},
                                   ["plan", "metal_components", "plastic_components"]),
        "threebar_execute_case": (execute_case, {"plan": {"type": "object"},
                                                 "confirmed": {"type": "boolean", "default": False}}, ["plan"]),
    }
    for name, (handler, properties, required) in schemas.items():
        ctx.register_tool(name=name, toolset="threebar", handler=wrapped(handler), schema={
            "name": name, "description": "三杆弯受控阶段，网格和材料仅在确认的建模阶段执行",
            "parameters": {"type": "object", "properties": properties, "required": required}})
