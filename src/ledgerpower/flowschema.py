import json
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft4Validator
from referencing import Registry

from ledgerpower.flowsim import shown
from ledgerpower.pac import OUTPUT_CUT

SCHEMAS = Path(__file__).resolve().parent / "schemas"
MAX_ERRORS = 20
MAX_ENTRIES = 1000
MAX_VALUES = 100_000
ADDED = {
    "actions": ("OpenApiConnection", "OpenApiConnectionWebhook"),
    "triggers": ("OpenApiConnectionWebhook",),
}


def read_json(name: str) -> Any:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


def load_schema() -> Any:
    schema = read_json("workflowdefinition-2016-06-01.json")
    inputs = read_json("openapi-connection.json")
    actions = schema["properties"]["actions"]["additionalProperties"]["allOf"]
    actions[1]["properties"]["type"]["enum"] += ADDED["actions"]
    for section, names in ADDED.items():
        choices = schema["properties"][section]["additionalProperties"]["allOf"][2]
        for name in names:
            choices["oneOf"].append(
                {
                    "type": "object",
                    "required": ["type", "inputs"],
                    "properties": {"type": {"enum": [name]}, "inputs": inputs},
                }
            )
    return schema


@cache
def validator() -> Draft4Validator:
    return Draft4Validator(load_schema(), registry=Registry())


def too_large(definition: object) -> bool:
    if isinstance(definition, dict):
        for section in definition.values():
            if isinstance(section, dict | list) and len(section) > MAX_ENTRIES:
                return True
    stack = [definition]
    count = 0
    while stack and count <= MAX_VALUES:
        item = stack.pop()
        count += 1
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return count > MAX_VALUES


def schema_errors(definition: object) -> list[str]:
    if too_large(definition):
        return ["(root) is too large for the schema check"]
    found: list[str] = []
    name = cache(shown)
    try:
        for error in validator().iter_errors(definition):
            where = "/".join(name(str(part)) for part in error.absolute_path)
            text = where[:OUTPUT_CUT] or "(root)"
            found.append(f"{text} fails {error.validator}")
    except RecursionError:
        return ["(root) nests too deep for the schema check"]
    return sorted(found)[:MAX_ERRORS]
