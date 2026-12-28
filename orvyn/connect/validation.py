"""Fail closed on unsupported or unbounded MCP input schemas."""

import math

from ..store import require

TYPES = {
    "object": dict,
    "string": str,
    "integer": int,
    "boolean": bool,
    "number": (int, float),
    "array": list,
    "null": type(None),
}


def validate(schema, value, depth=0):
    require(depth <= 8 and isinstance(schema, dict), "Invalid MCP input schema.")
    kind = schema.get("type")
    require(isinstance(kind, str) and kind in TYPES, "Unsupported MCP type.")
    common = {"type", "title", "description", "enum", "default", "$schema"}
    fields = {
        "object": {"properties", "required", "additionalProperties"},
        "array": {"items", "minItems", "maxItems"},
        "string": {"minLength", "maxLength"},
        "integer": {"minimum", "maximum"},
        "number": {"minimum", "maximum"},
    }
    require(
        set(schema) <= common | fields.get(kind, set()),
        "Unsupported schema constraint.",
    )
    require(
        type(value) in ((int, float) if kind == "number" else (TYPES[kind],)),
        "MCP argument type mismatch.",
    )
    if "enum" in schema:
        require(
            isinstance(schema["enum"], list)
            and any(type(x) is type(value) and value == x for x in schema["enum"]),
            "MCP argument outside approved choices.",
        )
    if kind == "object":
        props = schema.get("properties", {})
        required = schema.get("required", [])
        require(
            isinstance(props, dict)
            and isinstance(required, list)
            and all(isinstance(k, str) and k in value for k in required)
            and set(value) <= set(props)
            and type(schema.get("additionalProperties", False)) is bool,
            "Missing or undeclared MCP field.",
        )
        for k, v in value.items():
            validate(props[k], v, depth + 1)
    if kind == "array":
        require(
            schema.get("minItems", 0)
            <= len(value)
            <= min(256, schema.get("maxItems", 256)),
            "Invalid MCP array length.",
        )
        for v in value:
            validate(schema.get("items"), v, depth + 1)
    if kind == "string":
        require(
            schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 16384),
            "Invalid MCP string length.",
        )
    if kind in ("integer", "number"):
        require(
            (type(value) is int or math.isfinite(value))
            and schema.get("minimum", value) <= value <= schema.get("maximum", value),
            "MCP number out of range.",
        )
