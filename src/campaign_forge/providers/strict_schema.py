"""An output contract as a JSON Schema that a provider can enforce while the model writes.

Groq and Gemini accept different parts of JSON Schema (ADR-060). This module writes the part
that both take: objects without extra keys, with every key required; arrays; strings, numbers,
booleans and enums; and ``null`` for a value that may be missing.

The rest of the contract is left out here on purpose: lengths, counts, ranges and patterns.
Google ignores the text lengths, Groq does not document any of them, and a limit that cuts a
text in the middle would be worse than a repair. Pydantic checks all of it on the answer, as
before.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from typing import Any

from pydantic import BaseModel

_PLAIN_TYPES = frozenset({"string", "integer", "number", "boolean"})


class _NotStrictError(Exception):
    """The contract has something that a strict schema cannot say."""


@lru_cache(maxsize=256)
def strict_schema(contract: type[BaseModel]) -> Mapping[str, Any] | None:
    """The strict schema of ``contract``, or ``None`` if it must stay in plain JSON mode.

    That is a contract with free-form keys, with a union of two shapes, with a value of any
    type, or with a reference to itself.
    """
    schema = contract.model_json_schema()
    try:
        return _strict(schema, schema.get("$defs", {}), ())
    except _NotStrictError:
        return None


def _strict(node: Any, defs: Mapping[str, Any], path: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(node, Mapping):
        raise _NotStrictError("any value")
    if ref := node.get("$ref"):
        name = str(ref).rpartition("/")[2]
        if name in path:
            raise _NotStrictError(f"{name} contains itself")
        return _strict(defs[name], defs, (*path, name))
    if options := node.get("anyOf"):
        return _optional(options, defs, path)
    if "enum" in node or "const" in node:
        values = node.get("enum", [node.get("const")])
        if not all(isinstance(value, str) for value in values):
            raise _NotStrictError("an enum of other values than strings")
        return {"type": "string", "enum": list(values)}
    kind = node.get("type")
    if kind == "object" and node.get("properties") and not node.get("additionalProperties"):
        fields = {name: _strict(field, defs, path) for name, field in node["properties"].items()}
        return {
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        }
    if kind == "array" and "items" in node:
        return {"type": "array", "items": _strict(node["items"], defs, path)}
    if kind in _PLAIN_TYPES:
        return {"type": kind}
    raise _NotStrictError(f"type {kind}")


def _optional(
    options: list[Mapping[str, Any]], defs: Mapping[str, Any], path: tuple[str, ...]
) -> dict[str, Any]:
    """``X | None`` as X that may be null. Every other union has no strict form."""
    values = [option for option in options if option.get("type") != "null"]
    if len(values) != 1 or len(options) != 2:
        raise _NotStrictError("a union of two shapes")
    schema = _strict(values[0], defs, path)
    if "enum" in schema:
        return {"type": ["string", "null"], "enum": [*schema["enum"], None]}
    return {**schema, "type": [schema["type"], "null"]}
