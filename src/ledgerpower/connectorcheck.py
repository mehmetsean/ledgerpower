import json
import re
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from ledgerpower.pac import clean
from ledgerpower.solutioncheck import Finding, ReadError, read_bytes

MAX_DEFINITION_BYTES = 1_000_000
METHODS = ("get", "put", "post", "delete", "options", "head", "patch")
HOST_PATTERN = re.compile(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+invalid")
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
HEADER_VALUE = re.compile(r"[ -~]*")
COLOR_PATTERN = re.compile(r"#[0-9a-fA-F]{6}")
UNFILLED = "REPLACE_ME"


class DuplicateKey(ValueError):
    pass


def unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKey(key)
        result[key] = value
    return result


def no_constant(text: str) -> None:
    raise ValueError(text)


def filled(value: object) -> bool:
    return isinstance(value, str) and "\x00" not in value and value.strip() != ""


def mapping(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


class Checker:
    def __init__(self) -> None:
        self.findings: list[Finding] = []
        self.file = ""

    def add(self, rule: str, message: str) -> None:
        self.findings.append(Finding(self.file, rule, message))

    def load(self, path: Path, limit: int | None = None) -> dict[str, Any] | None:
        self.file = clean(path.name)
        try:
            data = read_bytes(path)
        except ReadError as error:
            self.add("connector-file", str(error))
            return None
        if limit is not None and len(data) >= limit:
            self.add("connector-size", f"the file is not under {limit} bytes")
        try:
            value = json.loads(
                data.decode("utf-8-sig"),
                object_pairs_hook=unique_pairs,
                parse_constant=no_constant,
            )
        except DuplicateKey as error:
            self.add("connector-duplicate-key", f"key {clean(str(error))} repeats")
            return None
        except (ValueError, RecursionError):
            self.add("connector-json", "the file is not well formed UTF-8 JSON")
            return None
        if not isinstance(value, dict):
            self.add("connector-shape", "the top level is not an object")
            return None
        return value

    def check_definition(self, doc: dict[str, Any]) -> None:
        if doc.get("swagger") != "2.0":
            self.add("swagger-version", "swagger is not the text 2.0")
        host = doc.get("host")
        if not isinstance(host, str) or HOST_PATTERN.fullmatch(host) is None:
            self.add("host-placeholder", "host is not a name that ends in .invalid")
        self.check_security(doc)
        self.check_operations(doc)
        self.check_parameters(doc)
        self.check_responses(doc)
        self.check_schemas(doc)

    def check_reference(
        self, doc: dict[str, Any], label: str, item: dict[str, Any], section: str
    ) -> None:
        if len(item) > 1:
            self.add("reference", f"{label} has keys beside $ref")
        target = item["$ref"]
        prefix = f"#/{section}/"
        found = None
        if isinstance(target, str) and target.startswith(prefix):
            found = mapping(doc.get(section)).get(target.removeprefix(prefix))
        if not isinstance(found, dict) or "$ref" in found:
            text = clean(str(target))
            self.add("reference", f"{label} points to no entry of {section}: {text}")

    def check_security(self, doc: dict[str, Any]) -> None:
        definitions = mapping(doc.get("securityDefinitions"))
        if len(definitions) != 1:
            self.add(
                "security-definition",
                f"{len(definitions)} security definitions, not exactly one",
            )
            return
        name, item = next(iter(definitions.items()))
        entry = mapping(item)
        if entry.get("type") != "apiKey" or entry.get("in") != "header":
            self.add(
                "security-definition",
                f"security definition {clean(name)} is not an apiKey in a header",
            )
        elif not filled(entry.get("name")):
            self.add(
                "security-definition",
                f"security definition {clean(name)} has no header name",
            )
        else:
            self.check_header(entry["name"], entry)
        if doc.get("security") != [{name: []}]:
            self.add(
                "security-definition",
                f"security does not require exactly {clean(name)}",
            )
        for label, operation in operations(doc):
            if "security" in operation and operation["security"] != [{name: []}]:
                self.add(
                    "security-definition",
                    f"{label} changes the security requirement",
                )

    def check_header(self, name: object, item: dict[str, Any]) -> None:
        if not isinstance(name, str) or HEADER_NAME.fullmatch(name) is None:
            self.add("header-ascii", f"header name {clean(str(name))} is not valid")
        values = [item.get("default")]
        if isinstance(item.get("enum"), list):
            values += item["enum"]
        elif "enum" in item:
            text = clean(str(name))
            self.add("connector-shape", f"header {text} has choices that are no list")
        for value in values:
            if isinstance(value, str) and HEADER_VALUE.fullmatch(value) is None:
                self.add("header-ascii", f"header value {clean(value)} is not ASCII")

    def check_operations(self, doc: dict[str, Any]) -> None:
        paths = doc.get("paths")
        if not isinstance(paths, dict) or all(p.startswith("x-") for p in paths):
            self.add("connector-shape", "paths is missing or empty")
            return
        for path, item in paths.items():
            if not path.startswith("x-"):
                self.check_path(path, item)
        seen: set[str] = set()
        for label, operation in operations(doc):
            operation_id = operation.get("operationId")
            if not filled(operation_id):
                self.add("operation-id", f"{label} has no operationId")
            elif str(operation_id).casefold() in seen:
                self.add(
                    "operation-id",
                    f"{label} repeats operationId {clean(str(operation_id))}",
                )
            else:
                seen.add(str(operation_id).casefold())
            for key in ("summary", "description"):
                if not filled(operation.get(key)):
                    self.add("operation-text", f"{label} has no {key}")

    def check_path(self, path: str, item: object) -> None:
        name = clean(path)
        if not path.startswith("/"):
            self.add("connector-shape", f"path {name} does not start with a slash")
        if not isinstance(item, dict):
            self.add("connector-shape", f"path {name} is not an object")
            return
        for key, value in item.items():
            if key in METHODS:
                if not isinstance(value, dict):
                    self.add("connector-shape", f"{key} of {name} is not an object")
            elif key != "parameters" and not key.startswith("x-"):
                message = f"path {name} has the unknown key {clean(key)}"
                self.add("connector-shape", message)
        if not any(method in item for method in METHODS):
            self.add("connector-shape", f"path {name} has no operation")

    def check_parameters(self, doc: dict[str, Any]) -> None:
        if not isinstance(doc.get("parameters", {}), dict):
            self.add("connector-shape", "shared parameters are not an object")
        for label, parameter in parameters(doc):
            if not isinstance(parameter, dict):
                self.add("connector-shape", f"{label} is not an object")
                continue
            if "$ref" in parameter:
                self.check_reference(doc, label, parameter, "parameters")
                continue
            if not filled(parameter.get("x-ms-summary")):
                name = clean(str(parameter.get("name")))
                self.add("x-ms-summary", f"{label} {name} has no x-ms-summary")
            if parameter.get("in") == "header":
                self.check_header(parameter.get("name"), parameter)

    def check_responses(self, doc: dict[str, Any]) -> None:
        if not isinstance(doc.get("responses", {}), dict):
            self.add("connector-shape", "shared responses are not an object")
        for label, operation in operations(doc):
            found = operation.get("responses")
            if not any(not code.startswith("x-") for code in mapping(found)):
                self.add("connector-shape", f"{label} has no responses object")
        for label, response in responses(doc):
            if not isinstance(response, dict):
                self.add("connector-shape", f"{label} is not an object")
                continue
            if "$ref" in response:
                self.check_reference(doc, label, response, "responses")
                continue
            headers = response.get("headers", {})
            if not isinstance(headers, dict):
                self.add("connector-shape", f"{label} has headers that are no object")
            for name, header in mapping(headers).items():
                if not isinstance(header, dict):
                    self.add("connector-shape", f"{label} has a bad header")
                self.check_header(name, mapping(header))

    def check_schemas(self, doc: dict[str, Any]) -> None:
        definitions = doc.get("definitions", {})
        if not isinstance(definitions, dict):
            self.add("connector-shape", "definitions is not an object")
        stack: list[tuple[str, object]] = [
            (f"definition {clean(name)}", item)
            for name, item in mapping(definitions).items()
        ]
        for label, parameter in parameters(doc):
            if isinstance(parameter, dict) and "schema" in parameter:
                stack.append((label, parameter["schema"]))
        for label, response in responses(doc):
            if "schema" in mapping(response):
                stack.append((label, mapping(response)["schema"]))
        while stack:
            label, schema = stack.pop()
            if not isinstance(schema, dict):
                self.add("connector-shape", f"{label} has a schema that is no object")
                continue
            if "$ref" in schema:
                self.check_reference(doc, label, schema, "definitions")
            properties = schema.get("properties", {})
            if not isinstance(properties, dict):
                self.add(
                    "connector-shape", f"{label} has properties that are no object"
                )
            for name, item in mapping(properties).items():
                where = f"{label} property {clean(name)}"
                if not filled(mapping(item).get("x-ms-summary")):
                    self.add("x-ms-summary", f"{clean(where, 160)} has no x-ms-summary")
                stack.append((clean(where, 160), item))
            if "items" in schema:
                items = schema["items"]
                if isinstance(items, list):
                    self.add("connector-shape", f"{label} has items that are a list")
                    stack.extend((label, item) for item in items)
                else:
                    stack.append((label, items))
            extra = schema.get("additionalProperties", False)
            if isinstance(extra, dict):
                stack.append((label, extra))
            elif not isinstance(extra, bool):
                message = f"{label} has a bad additionalProperties"
                self.add("connector-shape", message)
            parts = schema.get("allOf", [])
            if isinstance(parts, list):
                stack.extend((label, part) for part in parts)
            else:
                self.add("connector-shape", f"{label} has an allOf that is no list")

    def check_properties(self, doc: dict[str, Any]) -> None:
        def bad(message: str) -> None:
            self.add("properties-shape", message)

        root = doc.get("properties")
        if not isinstance(root, dict):
            bad("properties is not an object")
            return
        entries = root.get("connectionParameters")
        if not isinstance(entries, dict) or len(entries) != 1:
            bad("connectionParameters needs exactly one entry")
        else:
            entry = mapping(next(iter(entries.values())))
            if entry.get("type") != "securestring":
                bad("the connection parameter is not a securestring")
            ui = mapping(entry.get("uiDefinition"))
            for key in ("displayName", "description", "tooltip"):
                value = ui.get(key)
                if not filled(value) or UNFILLED in str(value):
                    bad(f"uiDefinition {key} is empty or not filled in")
            constraints = ui.get("constraints", {})
            if not isinstance(constraints, dict):
                bad("constraints is not an object")
            if mapping(constraints).get("clearText", False) is not False:
                bad("clearText is not false")
            required = mapping(constraints).get("required", True)
            if required is not True and required != "true":
                bad("required is not true")
        color = root.get("iconBrandColor")
        if not isinstance(color, str) or COLOR_PATTERN.fullmatch(color) is None:
            bad("iconBrandColor is not a color like #007ee5")
        if not isinstance(root.get("capabilities"), list):
            bad("capabilities is not a list")
        operations_list = root.get("scriptOperations")
        if operations_list is not None and not isinstance(operations_list, list):
            bad("scriptOperations is not null or a list")
        for key in ("publisher", "stackOwner"):
            if not filled(root.get(key)):
                bad(f"{key} is empty or not text")


def path_items(doc: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    for path, item in mapping(doc.get("paths")).items():
        if isinstance(item, dict) and not path.startswith("x-"):
            yield clean(path), item


def operations(doc: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    for path, item in path_items(doc):
        for method in METHODS:
            if isinstance(item.get(method), dict):
                yield f"{method} {path}", item[method]


def listed(label: str, value: object) -> Iterator[tuple[str, object]]:
    if isinstance(value, list):
        for item in value:
            yield f"parameter of {label}", item
    else:
        yield f"parameter list of {label}", None


def parameters(doc: dict[str, Any]) -> Iterator[tuple[str, object]]:
    for name, item in mapping(doc.get("parameters")).items():
        yield f"shared parameter {clean(name)}", item
    for path, entry in path_items(doc):
        if "parameters" in entry:
            yield from listed(path, entry["parameters"])
    for label, operation in operations(doc):
        if "parameters" in operation:
            yield from listed(label, operation["parameters"])


def responses(doc: dict[str, Any]) -> Iterator[tuple[str, object]]:
    for name, item in mapping(doc.get("responses")).items():
        yield f"shared response {clean(name)}", item
    for label, operation in operations(doc):
        for code, item in mapping(operation.get("responses")).items():
            if not code.startswith("x-"):
                yield f"response {clean(code)} of {label}", item


def check_connector(definition: Path, properties: Path) -> list[Finding]:
    checker = Checker()
    doc = checker.load(definition, MAX_DEFINITION_BYTES)
    if doc is not None:
        checker.check_definition(doc)
    doc = checker.load(properties)
    if doc is not None:
        checker.check_properties(doc)
    return checker.findings


def main(argv: Sequence[str]) -> int:
    if len(argv) != 2:
        print(
            "usage: python -m ledgerpower.connectorcheck <definition> <properties file>"
        )
        return 2
    findings = check_connector(Path(argv[0]), Path(argv[1]))
    for item in findings:
        print(f"{item.file}: {item.rule}: {item.message}")
    if findings:
        return 1
    print("connector check ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
