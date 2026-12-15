"""Hermes-specific registration only; the core never imports this adapter."""


def register(ctx):
    from .tools import register as register_tools
    register_tools(ctx)
