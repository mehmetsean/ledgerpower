import re
from datetime import date
from typing import Any

COMMON = {"description", "type", "x-ms-summary"}
KEYS = {
    "object": {"additionalProperties", "properties", "required"},
    "array": {"items", "maxItems", "minItems"},
    "string": {"enum", "format", "pattern"},
    "integer": {"enum", "format", "maximum", "minimum"},
}
FORMATS = {"string": {"date"}, "integer": {"int32", "int64"}}
PREFIX = "#/definitions/"
TYPES: dict[str, type] = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
}
INTEGER_RANGES = {"int32": 2**31 - 1, "int64": 2**63 - 1}


def check_schema(spec: dict[str, Any], schema: dict[str, Any]) -> None:
    if "$ref" in schema:
        extra = sorted(set(schema) - {"$ref"})
        if extra:
            raise ValueError(f"keys beside $ref {extra}")
        target = schema["$ref"]
        name = target.removeprefix(PREFIX)
        if not target.startswith(PREFIX) or name not in spec["definitions"]:
            raise ValueError(f"unknown reference {target}")
        return
    kind = schema.get("type")
    if kind not in KEYS:
        raise ValueError(f"unsupported type {kind}")
    unknown = sorted(set(schema) - COMMON - KEYS[kind])
    if unknown:
        raise ValueError(f"unsupported keys {unknown} for {kind}")
    if "format" in schema and schema["format"] not in FORMATS[kind]:
        raise ValueError(f"unsupported format {schema['format']} for {kind}")
    if not isinstance(schema.get("additionalProperties", True), bool):
        raise ValueError("additionalProperties must be true or false")
    if kind == "array" and "items" not in schema:
        raise ValueError("an array needs items")
    for item in schema.get("properties", {}).values():
        check_schema(spec, item)
    if "items" in schema:
        check_schema(spec, schema["items"])


def errors(
    spec: dict[str, Any], schema: dict[str, Any], value: object, where: str = "$"
) -> list[str]:
    check_schema(spec, schema)
    if "$ref" in schema:
        name = schema["$ref"].removeprefix(PREFIX)
        return errors(spec, spec["definitions"][name], value, where)
    kind = schema["type"]
    if not isinstance(value, TYPES[kind]) or isinstance(value, bool):
        return [f"{where}: not {kind}"]
    found: list[str] = []
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{where}: not in the list")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        found += [
            f"{where}: {name} is missing"
            for name in schema.get("required", [])
            if name not in value
        ]
        for name, item in value.items():
            if name in props:
                found += errors(spec, props[name], item, f"{where}.{name}")
            elif schema.get("additionalProperties", True) is False:
                found.append(f"{where}: {name} is not allowed")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            found.append(f"{where}: too few items")
        if len(value) > schema.get("maxItems", len(value)):
            found.append(f"{where}: too many items")
        for number, item in enumerate(value):
            found += errors(spec, schema["items"], item, f"{where}[{number}]")
    if isinstance(value, str):
        pattern = schema.get("pattern")
        if pattern and re.search(pattern.replace("$", r"\Z"), value) is None:
            found.append(f"{where}: pattern")
        if schema.get("format") == "date" and not is_day(value):
            found.append(f"{where}: not a date")
    if isinstance(value, int):
        top = INTEGER_RANGES.get(schema.get("format", ""))
        if top is not None and not -top - 1 <= value <= top:
            found.append(f"{where}: outside the format")
        if value < schema.get("minimum", value):
            found.append(f"{where}: below the minimum")
        if value > schema.get("maximum", value):
            found.append(f"{where}: above the maximum")
    return found


def is_day(text: str) -> bool:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text) is None:
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True
