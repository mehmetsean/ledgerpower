import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ledgerpower.connectorcheck import DuplicateKey, mapping, unique_pairs
from ledgerpower.flowschema import schema_errors
from ledgerpower.flowsim import (
    ACTION_KEYS,
    ACTION_TYPES,
    AFTER,
    DEFINITION_KEYS,
    LITERALS,
    MAX_ACTIONS,
    TRIGGER_KEYS,
    TRIGGER_TYPE,
    Call,
    FlowError,
    calls,
    check_expression,
    earlier_actions,
    load_plan,
    nested_items,
    parse,
    shown,
    topological,
)
from ledgerpower.output import run_cli
from ledgerpower.pac import clean
from ledgerpower.solutioncheck import (
    Finding,
    ReadError,
    XmlRefused,
    finder_file,
    list_folder,
    parse_xml,
    read_bytes,
)

SCHEMA_URL = (
    "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/"
    "2016-06-01/workflowdefinition.json#"
)
API_PREFIX = "/providers/Microsoft.PowerApps/apis/"
DATAVERSE = "shared_commondataserviceforapps"
APPROVALS = "shared_approvals"
APPROVAL_OPERATION = "StartAndWaitForAnApproval"
AUTHENTICATION = "@parameters('$authentication')"
CONNECTOR_TYPES = ("OpenApiConnection", "OpenApiConnectionWebhook")
BUILT_IN = {"$connections": "Object", "$authentication": "SecureObject"}
VARIABLE_TYPES = {"String": "100000000", "Float": "100000001"}
DEFAULT_TYPES: dict[str, tuple[type, ...]] = {"String": (str,), "Float": (int, float)}
VARIABLE_NAME = re.compile(r"tzk_[a-z0-9_]+")
DURATION = re.compile(r"P[0-9]{1,3}D|PT[0-9]{1,3}H")
FLOW_NAME = re.compile(
    r"[A-Za-z0-9]+-([0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12})\.json"
)
PLAIN = re.compile(r"[A-Za-z0-9 _.$/()\[\]-]{1,80}")
BIND = "@odata.bind"


@dataclass(frozen=True)
class Operation:
    kind: str
    trigger: bool
    required: tuple[str, ...]
    optional: tuple[str, ...]
    writes: bool


OPERATIONS = {
    (DATAVERSE, "SubscribeWebhookTrigger"): Operation(
        "OpenApiConnectionWebhook",
        True,
        (
            "subscriptionRequest/message",
            "subscriptionRequest/entityname",
            "subscriptionRequest/scope",
        ),
        (),
        False,
    ),
    (DATAVERSE, "UpdateRecord"): Operation(
        "OpenApiConnection", False, ("entityName", "recordId"), (), True
    ),
    (DATAVERSE, "CreateRecord"): Operation(
        "OpenApiConnection", False, ("entityName",), (), True
    ),
    (APPROVALS, APPROVAL_OPERATION): Operation(
        "OpenApiConnectionWebhook",
        False,
        (
            "approvalType",
            "WebhookApprovalCreationInput/title",
            "WebhookApprovalCreationInput/assignedTo",
        ),
        ("WebhookApprovalCreationInput/details",),
        False,
    ),
}


@dataclass(frozen=True)
class Table:
    name: str
    label: str
    entity_set: str
    columns: dict[str, str]


def finite(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(text)
    return value


def whole(text: str) -> int:
    value = int(text)
    if abs(value) > sys.float_info.max:
        raise ValueError(text)
    return value


def no_constant(text: str) -> None:
    raise ValueError(text)


def read_flow(path: Path) -> tuple[str, str] | dict[str, Any]:
    try:
        data = read_bytes(path)
    except ReadError as error:
        return "flow-file", str(error)
    try:
        value = json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=unique_pairs,
            parse_constant=no_constant,
            parse_float=finite,
            parse_int=whole,
        )
    except DuplicateKey as error:
        return "flow-json", f"key {shown(str(error))} repeats"
    except (ValueError, RecursionError):
        return "flow-json", "the file is not well formed UTF-8 JSON"
    if not isinstance(value, dict):
        return "flow-shape", "the top level is not an object"
    return value


def read_xml(path: Path) -> ET.Element | None:
    try:
        return parse_xml(read_bytes(path))
    except (ReadError, XmlRefused):
        return None


def text_of(value: object) -> str:
    return shown(value) if isinstance(value, str) else "(not text)"


def place(where: tuple[str, ...]) -> str:
    parts = (p if PLAIN.fullmatch(p) and shown(p) == p else "(name)" for p in where)
    return " > ".join(parts) or "(top)"


def every_text(value: object) -> Iterator[tuple[tuple[str, ...], bool, str]]:
    stack: list[tuple[tuple[str, ...], object]] = [((), value)]
    while stack:
        where, item = stack.pop()
        if isinstance(item, dict):
            for key, child in item.items():
                yield where, True, key
                stack.append(((*where[:3], key), child))
        elif isinstance(item, list):
            stack.extend(((*where[:3], "[]"), child) for child in item)
        elif isinstance(item, str):
            yield where, False, item


def host_of(step: object) -> dict[str, Any]:
    return mapping(mapping(mapping(step).get("inputs")).get("host"))


def operation_key(step: object) -> tuple[str, str]:
    host = host_of(step)
    api, name = host.get("apiId"), host.get("operationId")
    if not isinstance(api, str) or not isinstance(name, str):
        return "", ""
    return api.removeprefix(API_PREFIX), name


def is_approval(step: object) -> bool:
    return mapping(step).get("type") in CONNECTOR_TYPES and operation_key(step) == (
        APPROVALS,
        APPROVAL_OPERATION,
    )


class FlowChecker:
    def __init__(self, path: Path, root: Path) -> None:
        self.path = path
        self.root = root
        self.findings: list[Finding] = []

    def add(self, rule: str, message: str) -> None:
        self.findings.append(Finding(clean(self.path.name), rule, message))

    def keys(self, label: str, value: object, wanted: set[str]) -> dict[str, Any]:
        found = mapping(value)
        if not isinstance(value, dict) or set(found) != wanted:
            names = ", ".join(sorted(wanted))
            self.add("flow-shape", f"{label} is not an object with the keys {names}")
        return found

    def check(self, doc: dict[str, Any]) -> None:
        self.check_literals(doc)
        self.keys("the file", doc, {"properties", "schemaVersion"})
        if not isinstance(doc.get("schemaVersion"), str):
            self.add("flow-shape", "schemaVersion is not text")
        properties = self.keys(
            "properties", doc.get("properties"), {"connectionReferences", "definition"}
        )
        definition = self.keys(
            "definition", properties.get("definition"), DEFINITION_KEYS
        )
        if definition.get("$schema") != SCHEMA_URL:
            self.add("flow-shape", "$schema is not the 2016-06-01 address")
        for message in schema_errors(properties.get("definition")):
            self.add("flow-schema", message)
        parameters = self.check_parameters(definition.get("parameters"))
        trigger = self.check_trigger(definition.get("triggers"))
        actions = self.check_actions(definition.get("actions"))
        self.check_names("parameter", parameters)
        self.check_names("action", actions)
        after = self.check_graph(actions)
        self.check_approval(actions)
        tables = self.read_tables()
        self.check_operations(trigger, actions)
        self.check_columns(tables, trigger, actions)
        self.check_expressions(definition, parameters, trigger, actions, after, tables)
        self.check_connections(properties.get("connectionReferences"), trigger, actions)
        self.check_environment(parameters)
        self.check_solution()

    def check_literals(self, doc: dict[str, Any]) -> None:
        schema = ("properties", "definition", "$schema")
        for where, is_key, text in every_text(doc):
            if not is_key and where == schema and text == SCHEMA_URL:
                continue
            if is_key:
                text = text.removesuffix(BIND)
            for kind, pattern in LITERALS:
                if pattern.search(text):
                    part = "key" if is_key else "value"
                    message = f"literal {kind} in a {part} at {place(where)}"
                    self.add("flow-literal", message)

    def check_parameters(self, value: object) -> dict[str, Any]:
        if not isinstance(value, dict):
            self.add("flow-shape", "parameters are not an object")
        for name, item in mapping(value).items():
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("type"), str)
                or not set(item) <= {"defaultValue", "type", "metadata"}
            ):
                self.add("flow-shape", f"parameter {shown(name)} has a bad shape")
            if name in BUILT_IN and item != {
                "defaultValue": {},
                "type": BUILT_IN[name],
            }:
                message = f"parameter {name} is not the built in shape"
                self.add("flow-shape", message)
        return mapping(value)

    def check_names(self, kind: str, found: dict[str, Any]) -> None:
        if len({name.casefold() for name in found}) != len(found):
            self.add("flow-shape", f"two {kind} names differ only in case")

    def check_trigger(self, value: object) -> dict[str, Any]:
        if not isinstance(value, dict) or len(value) != 1:
            self.add("flow-shape", "exactly one trigger is needed")
            return {}
        trigger = next(iter(value.values()))
        if not isinstance(trigger, dict) or not set(trigger) <= TRIGGER_KEYS:
            self.add("flow-shape", "the trigger has a bad shape")
        found = mapping(trigger)
        if found.get("type") != TRIGGER_TYPE:
            self.add("flow-shape", "the trigger type is not supported")
        if "conditions" in found:
            conditions = found["conditions"]
            if not isinstance(conditions, list) or not conditions:
                self.add("flow-shape", "conditions are not a list with an entry")
            elif not all(set(mapping(c)) == {"expression"} for c in conditions):
                self.add("flow-shape", "a condition is not one expression")
        return found

    def check_actions(self, value: object) -> dict[str, Any]:
        if not isinstance(value, dict) or not value:
            self.add("flow-shape", "actions are missing")
            return {}
        if len(value) > MAX_ACTIONS:
            self.add("flow-shape", f"more than {MAX_ACTIONS} actions")
            return {}
        for name, item in value.items():
            label = f"action {shown(name)}"
            step = mapping(item)
            if not isinstance(item, dict) or not set(step) <= ACTION_KEYS:
                self.add("flow-shape", f"{label} has a bad shape")
            if step.get("type") not in ACTION_TYPES:
                self.add("flow-shape", f"{label} has an unsupported type")
            if "inputs" not in step:
                self.add("flow-shape", f"{label} has no inputs")
            if not isinstance(step.get("runAfter"), dict):
                self.add("flow-shape", f"{label} has no runAfter object")
            if "limit" in step:
                limit = mapping(step["limit"])
                timeout = limit.get("timeout")
                if (
                    not is_approval(step)
                    or set(limit) != {"timeout"}
                    or not isinstance(timeout, str)
                    or DURATION.fullmatch(timeout) is None
                ):
                    self.add("flow-shape", f"{label} has a bad limit")
        return value

    def check_graph(self, actions: dict[str, Any]) -> dict[str, dict[str, list[str]]]:
        after: dict[str, dict[str, list[str]]] = {}
        for name, step in actions.items():
            after[name] = {}
            label = ""
            for target, statuses in mapping(mapping(step).get("runAfter")).items():
                if not (
                    isinstance(statuses, list)
                    and statuses
                    and all(s in AFTER for s in statuses)
                ):
                    label = label or f"action {shown(name)}"
                    self.add("flow-run-after", f"{label} has a bad status list")
                elif target not in actions:
                    label = label or f"action {shown(name)}"
                    missing = f"{label} runs after the missing {shown(target)}"
                    self.add("flow-run-after", missing)
                else:
                    after[name][target] = statuses
        order = topological(after)
        ordered = set(order)
        stuck = [name for name in actions if name not in ordered]
        if stuck:
            first = shown(stuck[0])
            message = f"a cycle holds back {len(stuck)} actions, first {first}"
            self.add("flow-cycle", message)
        possible: dict[str, set[str]] = {}
        for name in order:
            links = after[name].items()
            runs = all(possible[dep] & set(wanted) for dep, wanted in links)
            skipped = not runs or any(possible[dep] - set(w) for dep, w in links)
            possible[name] = {"Succeeded", "Failed", "TimedOut"} if runs else set()
            if skipped:
                possible[name].add("Skipped")
            if not runs:
                self.add("flow-reachable", f"action {shown(name)} can never run")
        return after

    def check_approval(self, actions: dict[str, Any]) -> None:
        if not actions:
            return
        approvals = [name for name, step in actions.items() if is_approval(step)]
        if not approvals:
            self.add("flow-approval", "there is no approval action")
        for name in approvals:
            handled = False
            for step in actions.values():
                statuses = mapping(mapping(step).get("runAfter")).get(name)
                if isinstance(statuses, list):
                    handled = handled or any(
                        s in ("Failed", "TimedOut") for s in statuses
                    )
            if not handled:
                self.add(
                    "flow-approval",
                    f"approval {shown(name)} has no step that runs after "
                    "Failed or TimedOut",
                )

    def connector_steps(
        self, trigger: dict[str, Any], actions: dict[str, Any]
    ) -> Iterator[tuple[str, bool, dict[str, Any]]]:
        if trigger:
            yield "the trigger", True, trigger
        for name, step in actions.items():
            if mapping(step).get("type") in CONNECTOR_TYPES:
                yield f"action {shown(name)}", False, mapping(step)

    def check_operations(
        self, trigger: dict[str, Any], actions: dict[str, Any]
    ) -> None:
        for label, is_trigger, step in self.connector_steps(trigger, actions):
            inputs = mapping(step.get("inputs"))
            if set(inputs) != {"host", "parameters", "authentication"} or set(
                host_of(step)
            ) != {"connectionName", "operationId", "apiId"}:
                self.add("flow-operation", f"{label} has inputs of a bad shape")
            if inputs.get("authentication") != AUTHENTICATION:
                self.add("flow-operation", f"{label} has other authentication")
            operation = OPERATIONS.get(operation_key(step))
            if operation is None:
                self.add("flow-operation", f"{label} uses an unsupported operation")
                continue
            if operation.trigger != is_trigger or step.get("type") != operation.kind:
                self.add("flow-operation", f"{label} has the wrong type or place")
            given = inputs.get("parameters")
            if not isinstance(given, dict):
                self.add("flow-operation", f"{label} has no parameters object")
                continue
            for key in operation.required:
                if key not in given:
                    self.add("flow-operation", f"{label} lacks {key}")
            columns = 0
            for key in given:
                if operation.writes and key.startswith("item/"):
                    columns += 1
                elif key not in operation.required + operation.optional:
                    message = f"{label} has the extra parameter {shown(key)}"
                    self.add("flow-operation", message)
            if operation.writes and not columns:
                self.add("flow-operation", f"{label} writes no column")

    def read_tables(self) -> list[Table]:
        tables = []
        for entry in list_folder(self.root / "Entities"):
            if entry.is_file(follow_symlinks=False):
                continue
            root = read_xml(self.root / "Entities" / entry.name / "Entity.xml")
            entity = None if root is None else root.find("EntityInfo/entity")
            if root is None or entity is None:
                message = f"cannot read the table file of {shown(entry.name)}"
                self.add("flow-column", message)
                continue
            columns = {
                a.findtext("LogicalName", ""): a.findtext("Type", "")
                for a in entity.findall("attributes/attribute")
            }
            entity_set = entity.findtext("EntitySetName", "")
            logical = entity.get("Name", "")
            tables.append(Table(logical, shown(logical), entity_set, columns))
        return tables

    def trigger_table(
        self, tables: list[Table], trigger: dict[str, Any]
    ) -> Table | None:
        given = mapping(mapping(trigger.get("inputs")).get("parameters"))
        name = given.get("subscriptionRequest/entityname")
        return next((t for t in tables if t.name == name), None)

    def check_columns(
        self, tables: list[Table], trigger: dict[str, Any], actions: dict[str, Any]
    ) -> None:
        if trigger and self.trigger_table(tables, trigger) is None:
            self.add("flow-column", "the trigger names no table of the solution")
        for name, step in actions.items():
            operation = OPERATIONS.get(operation_key(step))
            if operation is None or not operation.writes:
                continue
            given = mapping(mapping(mapping(step).get("inputs")).get("parameters"))
            wanted = given.get("entityName")
            table = next((t for t in tables if t.entity_set == wanted), None)
            if table is None:
                message = f"action {shown(name)} names no table of the solution"
                self.add("flow-column", f"{message}: {text_of(wanted)}")
                continue
            for key in given:
                if not key.startswith("item/"):
                    continue
                column = key.removeprefix("item/").removesuffix(BIND)
                kind = table.columns.get(column)
                if kind is None:
                    message = f"{table.label} has no column {shown(column)}"
                    self.add("flow-column", clean(message, 160))
                elif (kind == "lookup") != key.endswith(BIND):
                    message = f"{shown(column)} needs {BIND} only if it is a lookup"
                    self.add("flow-column", message)

    def check_expressions(
        self,
        definition: dict[str, Any],
        parameters: dict[str, Any],
        trigger: dict[str, Any],
        actions: dict[str, Any],
        after: Mapping[str, Mapping[str, list[str]]],
        tables: list[Table],
    ) -> None:
        sites: list[tuple[str, object, set[str]]] = []
        outside = dict(definition)
        outside.pop("triggers", None)
        outside.pop("actions", None)
        others: list[object] = [outside]
        for name, item in mapping(definition.get("triggers")).items():
            others.append({name: None})
            rest = dict(mapping(item))
            sites.append(("the trigger", rest.pop("inputs", None), set()))
            conditions = rest.pop("conditions", None)
            for condition in conditions if isinstance(conditions, list) else []:
                text = mapping(condition).get("expression")
                if isinstance(text, str):
                    self.expression("a condition", text, parameters, set())
                    self.reads(text, trigger, actions, tables)
                else:
                    others.append(condition)
            others.append(rest)
        earlier = earlier_actions(after, topological(after))
        every = set(actions)
        for name, item in actions.items():
            others.append({name: None})
            rest = dict(mapping(item))
            if "inputs" in rest:
                found = earlier.get(name, every)
                sites.append((f"action {shown(name)}", rest.pop("inputs"), found))
            others.append(rest)
        for _, _, text in every_text(others):
            if text.startswith("@") or "@{" in text:
                self.add("flow-expression", f"no expression belongs in {shown(text)}")
        for label, value, found in sites:
            try:
                items = list(nested_items(value))
            except FlowError as error:
                self.add("flow-expression", f"{label}: {error}")
                continue
            for is_key, text in items:
                if not isinstance(text, str):
                    continue
                if is_key and (text.startswith("@") or "@{" in text):
                    self.add("flow-expression", f"{label} has a key with @")
                elif "@{" in text:
                    self.add("flow-expression", f"{label} has text with @{{")
                elif not is_key and text.startswith("@"):
                    self.expression(label, text, parameters, found)
                    self.reads(text, trigger, actions, tables)

    def expression(
        self, label: str, text: str, parameters: dict[str, Any], earlier: set[str]
    ) -> None:
        try:
            check_expression(text, parameters, earlier)
        except FlowError as error:
            self.add("flow-expression", f"{label}: {error}")

    def reads(
        self,
        text: str,
        trigger: dict[str, Any],
        actions: dict[str, Any],
        tables: list[Table],
    ) -> None:
        try:
            top = parse(text)
        except FlowError:
            return
        table = self.trigger_table(tables, trigger)
        for item in calls(top):
            self.check_read(item, table, actions)

    def check_read(
        self, item: Call, table: Table | None, actions: dict[str, Any]
    ) -> None:
        if item.name == "triggerOutputs":
            key = item.keys[0] if len(item.keys) == 1 else None
            if not isinstance(key, str) or not key.startswith("body/"):
                message = "triggerOutputs() is read as one 'body/<column>' key"
                self.add("flow-column", message)
            elif table is not None and key.removeprefix("body/") not in table.columns:
                self.add("flow-column", f"the trigger row has no {shown(key)}")
        elif item.name == "actions" and item.keys != ("status",):
            self.add("flow-column", "actions() is read for the status only")
        elif item.name == "outputs":
            name = str(item.args[0])
            if operation_key(actions.get(name))[0] == DATAVERSE:
                message = f"the outputs of the Dataverse step {shown(name)} are read"
                self.add("flow-column", message)

    def solution_references(self) -> dict[str, str]:
        root = read_xml(self.root / "Other" / "Customizations.xml")
        if root is None:
            self.add("flow-connection", "cannot read Other/Customizations.xml")
            return {}
        return {
            item.get("connectionreferencelogicalname", ""): item.findtext(
                "connectorid", ""
            )
            for item in root.findall("connectionreferences/connectionreference")
        }

    def check_connections(
        self, value: object, trigger: dict[str, Any], actions: dict[str, Any]
    ) -> None:
        if not isinstance(value, dict):
            self.add("flow-connection", "connectionReferences is not an object")
        solution = self.solution_references()
        apis: dict[str, str] = {}
        for name, item in mapping(value).items():
            entry = mapping(item)
            connection = mapping(entry.get("connection"))
            api = mapping(entry.get("api"))
            logical = connection.get("connectionReferenceLogicalName")
            wanted = api.get("name")
            if (
                set(entry) != {"runtimeSource", "connection", "api"}
                or entry.get("runtimeSource") != "embedded"
                or set(connection) != {"connectionReferenceLogicalName"}
                or set(api) != {"name"}
                or not isinstance(logical, str)
                or not isinstance(wanted, str)
            ):
                self.add("flow-connection", f"reference {shown(name)} has a bad shape")
                continue
            apis[name] = wanted
            if solution.get(logical) != API_PREFIX + wanted:
                message = f"the solution has no reference {shown(logical)}"
                self.add("flow-connection", f"{message} for {shown(wanted)}")
        for label, _, step in self.connector_steps(trigger, actions):
            host = host_of(step)
            used = host.get("connectionName")
            if not isinstance(used, str) or used not in mapping(value):
                message = f"{label} uses no connection reference of the flow"
                self.add("flow-connection", message)
            elif used in apis and host.get("apiId") != API_PREFIX + apis[used]:
                message = f"{label} names another connector than its reference"
                self.add("flow-connection", message)

    def check_environment(self, parameters: dict[str, Any]) -> None:
        for name, item in parameters.items():
            if name in BUILT_IN:
                continue
            label = f"parameter {shown(name)}"
            schema = mapping(mapping(item).get("metadata")).get("schemaName")
            if not isinstance(schema, str) or not VARIABLE_NAME.fullmatch(schema):
                self.add("flow-environment", f"{label} names no environment variable")
                continue
            folder = self.root / "environmentvariabledefinitions" / schema
            root = read_xml(folder / "environmentvariabledefinition.xml")
            if root is None or root.get("schemaname") != schema:
                message = f"{label}: the solution has no variable {shown(schema)}"
                self.add("flow-environment", message)
                continue
            kind = mapping(item).get("type")
            wanted = VARIABLE_TYPES.get(kind) if isinstance(kind, str) else None
            if wanted is None or root.findtext("type") != wanted:
                message = f"{label} does not have the type of its variable"
                self.add("flow-environment", message)
                continue
            default = mapping(item).get("defaultValue")
            if default is not None and (
                isinstance(default, bool)
                or not isinstance(default, DEFAULT_TYPES[str(kind)])
            ):
                message = f"{label} has a default value of another type"
                self.add("flow-environment", message)

    def check_solution(self) -> None:
        name = self.path.name
        found = FLOW_NAME.fullmatch(name)
        if found is None:
            self.add("flow-solution", "the file name is not <Name>-<ID>.json")
            return
        try:
            inside = self.path.parent.resolve() == (self.root / "Workflows").resolve()
        except (OSError, RuntimeError):
            inside = False
        if not inside:
            self.add("flow-solution", "the file is not in the Workflows folder")
        wanted = "{" + found.group(1).lower() + "}"
        data = read_xml(self.path.with_name(name + ".data.xml"))
        if (
            data is None
            or data.tag != "Workflow"
            or data.get("WorkflowId", "").lower() != wanted
            or data.findtext("Category") != "5"
            or data.findtext("JsonFileName") != f"/Workflows/{name}"
        ):
            self.add("flow-solution", "the data file does not describe this cloud flow")
        solution = read_xml(self.root / "Other" / "Solution.xml")
        components = [] if solution is None else solution.iter("RootComponent")
        ids = [c.get("id", "").lower() for c in components if c.get("type") == "29"]
        if ids.count(wanted) != 1:
            self.add("flow-solution", "Solution.xml does not list the flow once")


def check_flow(path: Path, solution_root: Path) -> list[Finding]:
    checker = FlowChecker(path, solution_root)
    doc = read_flow(path)
    if isinstance(doc, tuple):
        checker.add(*doc)
    else:
        checker.check(doc)
    return checker.findings


def check_workflows(solution_root: Path) -> list[Finding]:
    folder = solution_root / "Workflows"
    names = [e.name for e in list_folder(folder) if not finder_file(e)]
    flows = [name for name in names if name.endswith(".json")]
    if not flows:
        message = "no flow file in the Workflows folder"
        return [Finding("Workflows", "flow-file", message)]
    findings = []
    for name in names:
        if name not in flows and name.removesuffix(".data.xml") not in flows:
            message = "not a flow file or the data file of one"
            findings.append(Finding(clean(name), "flow-file", message))
    for name in flows:
        findings += check_flow(folder / name, solution_root)
    return findings


def to_mermaid(path: Path) -> str:
    doc = read_flow(path)
    if isinstance(doc, tuple):
        raise FlowError(doc[1])
    definition = mapping(doc.get("properties")).get("definition")
    plan = load_plan(definition)
    trigger = next(iter(mapping(mapping(definition).get("triggers"))))
    names = [trigger, *plan.order]
    ids = {name: f"n{index}" for index, name in enumerate(plan.order, start=1)}
    lines = ["flowchart TD"]
    for index, name in enumerate(names):
        label = re.sub(r"[^A-Za-z0-9 _.-]", "_", name)[:80]
        lines.append(f'  n{index}["{label}"]')
    for name in plan.order:
        links = plan.after[name]
        if not links:
            lines.append(f"  n0 --> {ids[name]}")
        for target, statuses in links.items():
            lines.append(f"  {ids[target]} -->|{', '.join(statuses)}| {ids[name]}")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m ledgerpower.flowcheck <solution/src>")
        return 2
    findings = check_workflows(Path(argv[0]))
    for item in findings:
        print(f"{item.file}: {item.rule}: {item.message}")
    if findings:
        return 1
    print("flow check ok")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main(sys.argv[1:])))
