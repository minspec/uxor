"""Strict JSON and finite-number helpers shared by Monthly and release-timing tools.

Python's stdlib ``json`` module accepts and emits non-standard ``NaN``/``Infinity`` constants by
default, and Python treats ``bool`` as a subclass of ``int``. These helpers enforce strict RFC 8259
JSON parsing/serialization and reject non-finite numbers and booleans everywhere report inputs are
validated or artifacts are written.
"""

import json
import math
from pathlib import Path


def _reject_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def loads_strict(text: str):
    """Parse strict RFC 8259 JSON, rejecting NaN, Infinity, and -Infinity."""
    return json.loads(text, parse_constant=_reject_constant)


def load_strict(path: str | Path):
    """Read and parse a UTF-8 JSON file strictly, rejecting NaN and Infinity."""
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh, parse_constant=_reject_constant)


def dumps_strict(value: object, *, indent: int | None = 2) -> str:
    """Serialize strict RFC 8259 JSON, refusing to emit NaN or Infinity."""
    return json.dumps(value, indent=indent, ensure_ascii=False, allow_nan=False)


def is_finite_number(value: object) -> bool:
    """Return True only for finite non-boolean int/float values."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_non_negative_int(value: object) -> bool:
    """Return True only for non-boolean integers >= 0."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0
