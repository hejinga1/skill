"""Shared service API for CLI, stdio MCP and optional native plugin."""
from __future__ import annotations

from pathlib import Path
import os

from .workflow import ThreeBar


def _service(config_path=None):
    from .runtime import load_config
    if config_path is None and not os.environ.get("THREEBAR_CONFIG") and not (Path(__file__).resolve().parents[2] / "config/local.toml").is_file():
        # Preparation/inspection planning needs no installed runtime; native inspection
        # and execution still validate the local machine before any subprocess runs.
        return ThreeBar(config={})
    return ThreeBar(config=load_config(config_path))


def prepare_case(input_path: str, metal_component: str, plastic_component: str,
                 output_dir: str | None = None, parameters: dict | None = None,
                 participate: list[str] | None = None, exclude: list[str] | None = None,
                 rename_plastic_to: str | None = None, staged_hm: bool = False,
                 cohesive_pairs: list[list[str]] | None = None) -> dict:
    return _service().prepare(input_path, metal_component=metal_component, plastic_component=plastic_component,
                              output_dir=output_dir, parameters=parameters, participate=participate,
                              exclude=exclude, rename_plastic_to=rename_plastic_to, staged_hm=staged_hm,
                              cohesive_pairs=cohesive_pairs)


def inspect_case(plan: dict) -> dict:
    return _service().inspect(plan)


def classify_step(plan: dict, metal_components: list[str], plastic_components: list[str], confirmed: bool = False) -> dict:
    return _service().classify_step(plan, metal_components=metal_components,
                                    plastic_components=plastic_components, confirmed=confirmed)


def execute_case(plan: dict, confirmed: bool = False) -> dict:
    return _service().execute(plan, confirmed=confirmed)
