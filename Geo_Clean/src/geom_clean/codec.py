from __future__ import annotations

import math
from pathlib import Path
from typing import Any


def tcl_word(value: str) -> str:
    if "\0" in value:
        raise ValueError("NUL is not supported")
    for source, target in (("\\", "\\\\"), ('"', '\\"'), ("$", "\\$"), ("[", "\\["), ("]", "\\]"), ("\n", "\\n"), ("\r", "\\r"), ("\t", "\\t")):
        value = value.replace(source, target)
    return '"' + value + '"'


def tcl_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError("Non-finite input")
        return str(value)
    if isinstance(value, dict):
        return " ".join(tcl_word(tcl_value(item)) for pair in value.items() for item in pair)
    if isinstance(value, (list, tuple)):
        return " ".join(tcl_word(tcl_value(item)) for item in value)
    return str(value)


def write_request(path: Path, values: dict[str, Any]) -> None:
    path.write_text("".join(f"{key}={tcl_value(value).encode('utf-8').hex()}\n" for key, value in values.items()), encoding="ascii")


def hex_literal(value: str | Path) -> str:
    return "[encoding convertfrom utf-8 [binary format H* " + str(value).encode("utf-8").hex() + "]]"
