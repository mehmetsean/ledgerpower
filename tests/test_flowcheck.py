import ast
import json
import os
import re
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ledgerpower.flowcheck import check_flow, check_workflows
from ledgerpower.flowsim import MAX_ACTIONS
from ledgerpower.solutioncheck import MAX_BYTES, Finding, parse_xml
from tests import solution_support
from tests.flow_support import FILE, FLOW, WAIT, definition, load_flow
from tests.solution_support import ROOT, SOURCE, copy_solution, edit

TRIGGER = "When_an_invoice_is_created"
DATA = f"Workflows/{FILE}.data.xml"
CUSTOM = "Other/Customizations.xml"
SOLUTION = "Other/Solution.xml"
THRESHOLD = "Approval threshold in cents (tzk_approvalthresholdcents)"
APPROVER = "Approver email (tzk_approveremail)"
THRESHOLD_FILE = (
    "environmentvariabledefinitions/tzk_approvalthresholdcents/"
    "environmentvariabledefinition.xml"
)
WORKFLOW_ID = "912307ca-68ed-5833-842f-7f72c9b39b56"

Change = Callable[[Any], object]
Edit = Callable[[Path], object]


def flow_path(root: Path) -> Path:
    return root / "Workflows" / FILE


def check_bytes(folder: Path, data: bytes) -> list[Finding]:
    root = copy_solution(folder / "src")
    flow_path(root).write_bytes(data)
    return check_flow(flow_path(root), root)


def check_doc(folder: Path, doc: object) -> list[Finding]:
    return check_bytes(folder, json.dumps(doc).encode())


def rules(findings: list[Finding]) -> list[str]:
    return sorted({item.rule for item in findings})


def inner(doc: Any) -> Any:
    return doc["properties"]["definition"]


def action(doc: Any, name: str = "Decision") -> Any:
    return inner(doc)["actions"][name]


def inputs(doc: Any, name: str = "Mark_pending") -> Any:
    return action(doc, name)["inputs"]


def parameters(doc: Any, name: str = "Mark_pending") -> Any:
    return inputs(doc, name)["parameters"]


def trigger(doc: Any) -> Any:
    return inner(doc)["triggers"][TRIGGER]


def reference(doc: Any, name: str = "shared_approvals") -> Any:
    return doc["properties"]["connectionReferences"][name]


def compose(value: object, after: str = "Decision") -> Change:
    step = {
        "type": "Compose",
        "inputs": value,
        "runAfter": {after: ["Succeeded"]},
    }
    return lambda d: inner(d)["actions"].update(Extra=step)


def after(name: str, links: dict[str, list[str]]) -> Change:
    return lambda d: action(d, name).update(runAfter=links)


def test_shipped_flow_gives_zero_findings() -> None:
    assert check_flow(FLOW, SOURCE) == []
    assert check_workflows(SOURCE) == []


def test_shipped_trigger_is_the_created_event_for_the_whole_organization() -> None:
    given = trigger(load_flow())["inputs"]["parameters"]
    assert given == {
        "subscriptionRequest/message": 1,
        "subscriptionRequest/entityname": "tzk_invoice",
        "subscriptionRequest/scope": 4,
    }
    assert trigger(load_flow())["conditions"] == [
        {
            "expression": "@greaterOrEquals(triggerOutputs()?"
            f"['body/tzk_amountcents'], parameters('{THRESHOLD}'))"
        }
    ]


def test_shipped_defaults_are_the_variable_defaults() -> None:
    parameters_found = inner(load_flow())["parameters"]
    for name, schema, wanted in (
        (THRESHOLD, "tzk_approvalthresholdcents", "100000"),
        (APPROVER, "tzk_approveremail", None),
    ):
        folder = SOURCE / "environmentvariabledefinitions" / schema
        root = parse_xml((folder / "environmentvariabledefinition.xml").read_bytes())
        assert root.findtext("defaultvalue") == wanted
        default = parameters_found[name]["defaultValue"]
        assert str(default) == (wanted or "")


def test_shipped_approval_goes_to_the_approver_variable_for_seven_days() -> None:
    step = action(load_flow(), WAIT)
    assert step["limit"] == {"timeout": "P7D"}
    given = step["inputs"]["parameters"]
    assert given["approvalType"] == "Basic"
    assert given["WebhookApprovalCreationInput/assignedTo"] == (
        f"@parameters('{APPROVER}')"
    )


def test_literal_patterns_are_quick_on_long_runs(tmp_path: Path) -> None:
    runs = ["a@" * 200_000, "a@a" * 130_000, "0123abcd-" * 40_000, "www" * 130_000]
    doc = load_flow()
    compose(runs)(doc)
    start = time.monotonic()
    check_doc(tmp_path, doc)
    assert time.monotonic() - start < 10


@pytest.mark.parametrize(
    "expression",
    ["@equals('@{x}', '@{x}')", "@equals(concat('a@{', 'b'), 'c')"],
)
def test_condition_with_a_brace_expression_is_refused(
    tmp_path: Path, expression: str
) -> None:
    doc = load_flow()
    trigger(doc)["conditions"][0]["expression"] = expression
    assert [(item.rule, item.message) for item in check_doc(tmp_path, doc)] == [
        ("flow-expression", "a condition: text with @{ is not supported")
    ]


def test_many_links_under_a_huge_name_are_checked_quickly(tmp_path: Path) -> None:
    doc = load_flow()
    inner(doc)["actions"]["n" * 1_000_000] = {
        "type": "Compose",
        "inputs": 1,
        "runAfter": {f"m{n}": ["Succeeded"] for n in range(20_000)}
        | {f"s{n}": [] for n in range(20_000)},
    }
    data = json.dumps(doc, separators=(",", ":")).encode()
    assert len(data) < MAX_BYTES
    start = time.monotonic()
    findings = check_bytes(tmp_path, data)
    assert time.monotonic() - start < 10
    assert len([f for f in findings if f.rule == "flow-run-after"]) == 40_000


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            compose("https://secret.invalid/token"),
            "literal address in a value at properties > definition > actions > inputs",
        ),
        (
            compose({"secret@host.invalid": 1}),
            "literal email in a key at properties > definition > actions > inputs",
        ),
        (
            compose({"secret@host.invalid": "www.secret.invalid"}),
            "literal address in a value at properties > definition > actions > (name)",
        ),
        (
            lambda d: d.update({"secret@host.invalid": 1}),
            "literal email in a key at (top)",
        ),
        (
            lambda d: reference(d)["api"].update(note="secret@host.invalid"),
            "literal email in a value at "
            "properties > connectionReferences > shared_approvals > note",
        ),
    ],
)
def test_literal_finding_names_the_kind_and_place_only(
    tmp_path: Path, change: Change, message: str
) -> None:
    doc = load_flow()
    change(doc)
    findings = check_doc(tmp_path, doc)
    assert message in [f.message for f in findings if f.rule == "flow-literal"]
    assert all("secret" not in item.message for item in findings)


@pytest.mark.parametrize(
    "change",
    [
        compose("@parameters('secret@host.invalid')"),
        compose("@outputs('secret@host.invalid')"),
        compose("@triggerOutputs()?['body/secret@host.invalid']"),
        compose(1, "secret@host.invalid"),
        compose({"@secret@host.invalid": 1}),
        lambda d: parameters(d).update(entityName="secret@host.invalid"),
        lambda d: parameters(d).update({"item/secret@host.invalid": 1}),
        lambda d: parameters(d).update({"secret@host.invalid": 1}),
        lambda d: action(d).update(runAfter={"secret@host.invalid": ["Succeeded"]}),
        lambda d: reference(d)["connection"].update(
            connectionReferenceLogicalName="secret@host.invalid"
        ),
        lambda d: reference(d)["api"].update(name="secret@host.invalid"),
        lambda d: inner(d)["parameters"].update({"secret@host.invalid": 1}),
        lambda d: inner(d).update(contentVersion="@secret@host.invalid"),
    ],
)
def test_no_finding_prints_a_literal(tmp_path: Path, change: Change) -> None:
    doc = load_flow()
    change(doc)
    findings = check_doc(tmp_path, doc)
    assert len(findings) >= 2
    assert all("secret" not in item.message for item in findings)


def test_shipped_rows_write_every_required_approval_column() -> None:
    path = SOURCE / "Entities" / "tzk_approval" / "Entity.xml"
    required = {
        item.findtext("LogicalName", "")
        for item in parse_xml(path.read_bytes()).iter("attribute")
        if item.findtext("RequiredLevel") == "required"
    }
    assert required == {"tzk_name", "tzk_invoice", "tzk_decision"}
    for name in ("Record_decision", "Record_failure"):
        keys = parameters(load_flow(), name)
        written = {k.removeprefix("item/").removesuffix("@odata.bind") for k in keys}
        assert required <= written


def test_a_stray_file_in_the_entities_folder_is_ignored(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    (root / "Entities" / ".DS_Store").write_bytes(b"x")
    assert check_flow(flow_path(root), root) == []


def test_schema_address_inside_a_list_is_still_a_literal(tmp_path: Path) -> None:
    doc = load_flow()
    inner(doc)["$schema"] = [inner(doc)["$schema"]]
    assert "flow-literal" in rules(check_doc(tmp_path, doc))


def test_shipped_flow_has_something_to_check() -> None:
    doc = definition()
    assert len(doc["actions"]) == 7
    assert len(doc["parameters"]) == 4


CASES: list[tuple[str, Change, list[str]]] = [
    ("extra top key", lambda d: d.update(extra=1), ["flow-shape"]),
    ("no schema version", lambda d: d.pop("schemaVersion"), ["flow-shape"]),
    (
        "extra properties key",
        lambda d: d["properties"].update(extra=1),
        ["flow-shape"],
    ),
    (
        "definition with outputs",
        lambda d: inner(d).update(outputs={}),
        ["flow-shape"],
    ),
    (
        "another schema address",
        lambda d: inner(d).update({"$schema": "wrong"}),
        ["flow-schema", "flow-shape"],
    ),
    (
        "parameter with another key",
        lambda d: inner(d)["parameters"][APPROVER].update(value="x"),
        ["flow-shape"],
    ),
    (
        "second trigger",
        lambda d: inner(d)["triggers"].update(Again=trigger(d)),
        ["flow-shape"],
    ),
    (
        "trigger with split on",
        lambda d: trigger(d).update(splitOn="x"),
        ["flow-shape"],
    ),
    (
        "empty conditions",
        lambda d: trigger(d).update(conditions=[]),
        ["flow-shape"],
    ),
    (
        "condition with two keys",
        lambda d: trigger(d)["conditions"][0].update(dependsOn="x"),
        ["flow-shape"],
    ),
    (
        "action with another key",
        lambda d: action(d).update(operationOptions="x"),
        ["flow-shape"],
    ),
    (
        "action type outside the subset",
        lambda d: inner(d)["actions"].update(
            Extra={"type": "Response", "inputs": {"statusCode": 200}, "runAfter": {}}
        ),
        ["flow-shape"],
    ),
    (
        "limit on a Dataverse step",
        lambda d: action(d, "Mark_pending").update(limit={"timeout": "P1D"}),
        ["flow-shape"],
    ),
    (
        "limit that is no duration",
        lambda d: action(d, WAIT).update(limit={"timeout": "7 days"}),
        ["flow-shape"],
    ),
    (
        "content version that is a number",
        lambda d: inner(d).update(contentVersion=1),
        ["flow-schema"],
    ),
    (
        "parameter type outside the schema",
        lambda d: inner(d)["parameters"]["$connections"].update(type="Map"),
        ["flow-schema", "flow-shape"],
    ),
    (
        "missing runAfter target",
        after("Record_failure", {"Gone": ["Succeeded"]}),
        ["flow-run-after"],
    ),
    (
        "unknown runAfter status",
        after("Record_failure", {"Reopen_invoice": ["Ignored"]}),
        ["flow-run-after"],
    ),
    (
        "empty runAfter list",
        after("Record_failure", {"Reopen_invoice": []}),
        ["flow-run-after"],
    ),
    (
        "cycle",
        after("Mark_pending", {"Record_failure": ["Succeeded"]}),
        ["flow-cycle"],
    ),
    (
        "self cycle",
        after("Mark_pending", {"Mark_pending": ["Succeeded"]}),
        ["flow-cycle"],
    ),
    (
        "start step asked to be skipped",
        after("Wait_for_approval", {"Mark_pending": ["Skipped"]}),
        ["flow-reachable"],
    ),
    (
        "approval with only a success path",
        after("Decision", {WAIT: ["Succeeded"]}),
        ["flow-approval"],
    ),
    (
        "no approval step",
        lambda d: (
            parameters(d, WAIT).clear()
            or action(d, WAIT).update(type="Compose", inputs="x")
            or action(d, WAIT).pop("limit")
        ),
        ["flow-approval"],
    ),
    (
        "approval inputs on a compose step",
        lambda d: action(d, WAIT).update(type="Compose"),
        ["flow-approval", "flow-shape"],
    ),
    (
        "second status unknown",
        after("Record_failure", {"Reopen_invoice": ["Succeeded", "Ignored"]}),
        ["flow-run-after"],
    ),
    (
        "second condition bad",
        lambda d: trigger(d)["conditions"].append({"expression": "@utcNow()"}),
        ["flow-expression"],
    ),
    (
        "action names that differ in case",
        lambda d: inner(d)["actions"].update(
            decision={"type": "Compose", "inputs": 1, "runAfter": {}}
        ),
        ["flow-shape"],
    ),
    (
        "number default that is text",
        lambda d: inner(d)["parameters"][THRESHOLD].update(defaultValue="100000"),
        ["flow-environment"],
    ),
    (
        "number default that is true",
        lambda d: inner(d)["parameters"][THRESHOLD].update(defaultValue=True),
        ["flow-environment"],
    ),
    (
        "text default that is a number",
        lambda d: inner(d)["parameters"][APPROVER].update(defaultValue=1),
        ["flow-environment"],
    ),
    (
        "unknown operation",
        lambda d: inputs(d)["host"].update(operationId="DeleteRecord"),
        ["flow-operation"],
    ),
    (
        "operation with another parameter",
        lambda d: parameters(d).update({"$filter": "tzk_nothing eq 1"}),
        ["flow-operation"],
    ),
    (
        "update without a record id",
        lambda d: parameters(d).pop("recordId"),
        ["flow-operation"],
    ),
    (
        "update that writes no column",
        lambda d: parameters(d).pop("item/tzk_status"),
        ["flow-operation"],
    ),
    (
        "approval step without webhook type",
        lambda d: action(d, WAIT).update(type="OpenApiConnection"),
        ["flow-operation"],
    ),
    (
        "other authentication",
        lambda d: inputs(d).update(authentication="@parameters('$connections')"),
        ["flow-operation"],
    ),
    (
        "unknown function",
        compose("@utcNow()"),
        ["flow-expression"],
    ),
    (
        "interpolation",
        compose("id @{triggerOutputs()?['body/tzk_name']}"),
        ["flow-expression"],
    ),
    (
        "escaped at sign",
        compose("@@concat('a')"),
        ["flow-expression"],
    ),
    (
        "undeclared parameter",
        compose("@parameters('tzk_other')"),
        ["flow-expression"],
    ),
    (
        "later action",
        compose("@outputs('Decision')", "Mark_pending"),
        ["flow-expression"],
    ),
    (
        "action output in a condition",
        lambda d: trigger(d)["conditions"][0].update(
            expression="@equals(outputs('Decision'), 1)"
        ),
        ["flow-expression"],
    ),
    (
        "condition that is plain text",
        lambda d: trigger(d)["conditions"][0].update(expression="true"),
        ["flow-expression"],
    ),
    (
        "expression in a default value",
        lambda d: inner(d)["parameters"][APPROVER].update(defaultValue="@concat('a')"),
        ["flow-expression"],
    ),
    (
        "key that is an expression",
        compose({"@concat('a')": 1}),
        ["flow-expression"],
    ),
    (
        "inputs nested too deep",
        compose(json.loads("[" * 40 + "]" * 40)),
        ["flow-expression"],
    ),
    (
        "unknown connection name",
        lambda d: inputs(d)["host"].update(connectionName="shared_other"),
        ["flow-connection"],
    ),
    (
        "other api id",
        lambda d: inputs(d)["host"].update(
            apiId="/providers/Microsoft.PowerApps/apis/shared_approvals"
        ),
        ["flow-connection", "flow-operation"],
    ),
    (
        "reference that the solution lacks",
        lambda d: reference(d)["connection"].update(
            connectionReferenceLogicalName="tzk_missing"
        ),
        ["flow-connection"],
    ),
    (
        "reference of the wrong connector",
        lambda d: reference(d)["connection"].update(
            connectionReferenceLogicalName="tzk_ledgerpower_dataverse"
        ),
        ["flow-connection"],
    ),
    (
        "reference with a fixed connection",
        lambda d: reference(d).update(runtimeSource="invoker"),
        ["flow-connection"],
    ),
    (
        "parameter without a variable",
        lambda d: inner(d)["parameters"][APPROVER].pop("metadata"),
        ["flow-environment"],
    ),
    (
        "variable that the solution lacks",
        lambda d: inner(d)["parameters"][APPROVER]["metadata"].update(
            schemaName="tzk_missing"
        ),
        ["flow-environment"],
    ),
    (
        "variable name that leaves the folder",
        lambda d: inner(d)["parameters"][APPROVER]["metadata"].update(
            schemaName="../x"
        ),
        ["flow-environment"],
    ),
    (
        "variable of another type",
        lambda d: inner(d)["parameters"][APPROVER].update(type="Float"),
        ["flow-environment"],
    ),
    (
        "literal address",
        compose("https://example.invalid/x"),
        ["flow-literal"],
    ),
    ("literal www name", compose("see www.example"), ["flow-literal"]),
    ("www after an underscore", compose("see_www.example.com"), ["flow-literal"]),
    ("www inside a word", compose("xWwW.example"), ["flow-literal"]),
    (
        "literal id",
        compose("00000000-0000-0000-0000-00000000000A"),
        ["flow-literal"],
    ),
    (
        "literal email in an expression",
        compose("@concat('a@example.invalid')"),
        ["flow-literal"],
    ),
    ("literal email as a key", compose({"a@b.invalid": 1}), ["flow-literal"]),
    (
        "literal email as a default",
        lambda d: inner(d)["parameters"][APPROVER].update(
            defaultValue="a@example.invalid"
        ),
        ["flow-literal"],
    ),
    (
        "email outside the definition",
        lambda d: reference(d)["api"].update(note="a@b.invalid"),
        ["flow-connection", "flow-literal"],
    ),
    (
        "unknown column",
        lambda d: parameters(d).update({"item/tzk_state": 1}),
        ["flow-column"],
    ),
    (
        "column of another table",
        lambda d: parameters(d).update({"item/tzk_decision": 1}),
        ["flow-column"],
    ),
    (
        "unknown table",
        lambda d: parameters(d).update(entityName="tzk_invoice"),
        ["flow-column"],
    ),
    (
        "unknown trigger table",
        lambda d: trigger(d)["inputs"]["parameters"].update(
            {"subscriptionRequest/entityname": "tzk_invoices"}
        ),
        ["flow-column"],
    ),
    (
        "bind on a column that is no lookup",
        lambda d: parameters(d).update({"item/tzk_name@odata.bind": "x"}),
        ["flow-column"],
    ),
    (
        "lookup without bind",
        lambda d: parameters(d, "Record_failure").update({"item/tzk_invoice": "x"}),
        ["flow-column"],
    ),
    (
        "unknown trigger column",
        compose("@triggerOutputs()?['body/tzk_total']"),
        ["flow-column"],
    ),
    (
        "whole trigger body",
        compose("@triggerOutputs()?['body']?['tzk_name']"),
        ["flow-column"],
    ),
    (
        "outputs of a Dataverse step",
        compose("@outputs('Mark_pending')?['body/tzk_name']"),
        ["flow-column"],
    ),
    (
        "step read for more than its status",
        compose("@actions('Mark_pending')?['outputs']"),
        ["flow-column"],
    ),
]


@pytest.mark.parametrize(
    ("change", "want"), [c[1:] for c in CASES], ids=[c[0] for c in CASES]
)
def test_flow_rules(tmp_path: Path, change: Change, want: list[str]) -> None:
    doc = load_flow()
    change(doc)
    assert rules(check_doc(tmp_path, doc)) == want


def replace(name: str, old: str, new: str) -> Edit:
    return lambda root: edit(root, name, old, new)


SOLUTION_CASES: list[tuple[str, Edit, list[str]]] = [
    (
        "no data file",
        lambda root: (root / DATA).unlink(),
        ["flow-solution"],
    ),
    (
        "data file that is no XML",
        lambda root: (root / DATA).write_bytes(b"<Workflow>"),
        ["flow-solution"],
    ),
    (
        "other category",
        replace(DATA, "<Category>5</Category>", "<Category>0</Category>"),
        ["flow-solution"],
    ),
    (
        "other id",
        replace(DATA, WORKFLOW_ID, WORKFLOW_ID[:-1] + "7"),
        ["flow-solution"],
    ),
    (
        "other file name",
        replace(DATA, f"/Workflows/{FILE}", "/Workflows/other.json"),
        ["flow-solution"],
    ),
    (
        "no root component",
        replace(SOLUTION, 'type="29"', 'type="28"'),
        ["flow-solution"],
    ),
    (
        "no reference in the solution",
        replace(
            CUSTOM,
            'connectionreferencelogicalname="tzk_ledgerpower_approvals"',
            'connectionreferencelogicalname="tzk_other"',
        ),
        ["flow-connection"],
    ),
    (
        "reference file unreadable",
        lambda root: (root / CUSTOM).write_bytes(b"<x"),
        ["flow-connection"],
    ),
    (
        "no variable file",
        lambda root: (root / THRESHOLD_FILE).unlink(),
        ["flow-environment"],
    ),
    (
        "variable file with another name",
        replace(
            THRESHOLD_FILE,
            'schemaname="tzk_approvalthresholdcents"',
            'schemaname="tzk_other"',
        ),
        ["flow-environment"],
    ),
    (
        "variable file with another type",
        replace(THRESHOLD_FILE, "100000001", "100000000"),
        ["flow-environment"],
    ),
    (
        "table file unreadable",
        lambda root: (root / "Entities/tzk_approval/Entity.xml").write_bytes(b"<x"),
        ["flow-column"],
    ),
    (
        "column removed from the table",
        replace(
            "Entities/tzk_invoice/Entity.xml",
            "<LogicalName>tzk_enteredby</LogicalName>",
            "<LogicalName>tzk_other</LogicalName>",
        ),
        ["flow-column"],
    ),
]


@pytest.mark.parametrize(
    ("change", "want"),
    [c[1:] for c in SOLUTION_CASES],
    ids=[c[0] for c in SOLUTION_CASES],
)
def test_flow_rules_against_the_solution(
    tmp_path: Path, change: Edit, want: list[str]
) -> None:
    root = copy_solution(tmp_path / "src")
    change(root)
    assert rules(check_flow(flow_path(root), root)) == want


@pytest.mark.parametrize("name", ["flow.json", f"InvoiceApproval-{WORKFLOW_ID}.json"])
def test_flow_file_name_must_hold_the_upper_case_id(tmp_path: Path, name: str) -> None:
    root = copy_solution(tmp_path / "src")
    target = root / "Workflows" / name
    flow_path(root).rename(target)
    assert rules(check_flow(target, root)) == ["flow-solution"]


def test_folder_that_cannot_be_resolved_is_a_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = copy_solution(tmp_path / "src")

    def broken(self: Path, strict: bool = False) -> Path:
        raise RuntimeError("loop")

    monkeypatch.setattr(Path, "resolve", broken)
    found = check_flow(flow_path(root), root)
    assert [item.message for item in found] == [
        "the file is not in the Workflows folder"
    ]


def test_flow_outside_the_workflows_folder_is_a_finding(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    target = tmp_path / FILE
    target.write_bytes(FLOW.read_bytes())
    assert "flow-solution" in rules(check_flow(target, root))


BAD_BYTES: list[tuple[bytes, str]] = [
    (b"", "flow-json"),
    (b"\xff\xfe{}", "flow-json"),
    (b'{"a": 1,', "flow-json"),
    (b'{"a": 1, "a": 2}', "flow-json"),
    (b'{"a": NaN}', "flow-json"),
    (b'{"a": -Infinity}', "flow-json"),
    (b'{"a": 1e999}', "flow-json"),
    (b'{"a": ' + b"1" * 5000 + b"}", "flow-json"),
    (b'{"a": 1' + b"0" * 400 + b"}", "flow-json"),
    (b'{"a": -1' + b"0" * 400 + b"}", "flow-json"),
    (b"[" * 100_000 + b"]" * 100_000, "flow-json"),
    (b"[]", "flow-shape"),
    (b"1", "flow-shape"),
    (b"{}", "flow-shape"),
]


@pytest.mark.parametrize(("data", "rule"), BAD_BYTES)
def test_bad_flow_bytes_are_a_finding(tmp_path: Path, data: bytes, rule: str) -> None:
    assert rule in rules(check_bytes(tmp_path, data))


@pytest.mark.parametrize(
    ("timeout", "found"),
    [
        ("P999D", []),
        ("PT12H", []),
        ("P1000D", ["flow-shape"]),
        ("P1DT1H", ["flow-shape"]),
    ],
)
def test_limit_duration_edges(tmp_path: Path, timeout: str, found: list[str]) -> None:
    doc = load_flow()
    action(doc, WAIT)["limit"] = {"timeout": timeout}
    assert rules(check_doc(tmp_path, doc)) == found


def test_byte_order_mark_is_accepted(tmp_path: Path) -> None:
    assert check_bytes(tmp_path, b"\xef\xbb\xbf" + FLOW.read_bytes()) == []


def test_read_limit(tmp_path: Path) -> None:
    body = FLOW.read_bytes()
    full = body + b" " * (MAX_BYTES - len(body))
    assert check_bytes(tmp_path / "a", full) == []
    assert rules(check_bytes(tmp_path / "b", full + b" ")) == ["flow-file"]


def test_missing_link_folder_and_pipe_are_findings(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    path = flow_path(root)
    path.unlink()
    assert "flow-file" in rules(check_flow(path, root))
    path.symlink_to(FLOW)
    assert "flow-file" in rules(check_flow(path, root))
    path.unlink()
    path.mkdir()
    assert "flow-file" in rules(check_flow(path, root))
    path.rmdir()
    os.mkfifo(path)
    assert "flow-file" in rules(check_flow(path, root))


@pytest.mark.parametrize(
    ("name", "rule"),
    [
        (DATA, "flow-solution"),
        (SOLUTION, "flow-solution"),
        (CUSTOM, "flow-connection"),
        (THRESHOLD_FILE, "flow-environment"),
        ("Entities/tzk_invoice/Entity.xml", "flow-column"),
    ],
)
def test_solution_file_that_is_a_link_is_a_finding(
    tmp_path: Path, name: str, rule: str
) -> None:
    root = copy_solution(tmp_path / "src")
    (root / name).unlink()
    (root / name).symlink_to(SOURCE / name)
    assert rule in rules(check_flow(flow_path(root), root))


@given(st.integers(0, 0o777), st.integers(0, 20))
@settings(max_examples=60, deadline=None)
def test_random_modes_never_raise(mode: int, index: int) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = copy_solution(Path(folder) / "src")
        every = sorted(root.rglob("*"))
        picked = [p for p in every if "Workflows" in p.parts or p.suffix == ".xml"]
        picked += [root / "Entities", root / "Other", root / "Workflows"]
        target = picked[index % len(picked)]
        before = target.stat().st_mode
        target.chmod(mode)
        try:
            assert isinstance(check_flow(flow_path(root), root), list)
            assert isinstance(check_workflows(root), list)
        finally:
            target.chmod(before)


def paths(value: object, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    found = [path] if path else []
    items: list[tuple[Any, object]] = []
    if isinstance(value, dict):
        items = list(value.items())
    elif isinstance(value, list):
        items = list(enumerate(value))
    for key, item in items:
        found += paths(item, (*path, key))
    return found


def put(doc: Any, path: tuple[Any, ...], value: object) -> None:
    target = doc
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value


def at(doc: Any, path: tuple[Any, ...]) -> object:
    for key in path:
        doc = doc[key]
    return doc


def containers() -> list[tuple[Any, ...]]:
    doc = load_flow()
    return [
        path
        for path in paths(doc)
        if isinstance(at(doc, path), dict | list) and path[-1] != "defaultValue"
    ]


@pytest.mark.parametrize("wrong", [None, 1, "x", True, [], {}, [[]]])
def test_every_wrong_shape_gives_a_finding(tmp_path: Path, wrong: object) -> None:
    root = copy_solution(tmp_path / "src")
    found = containers()
    assert len(found) > 40
    for path in found:
        doc = load_flow()
        if at(doc, path) == wrong or (path[-1] == "runAfter" and wrong == {}):
            continue
        put(doc, path, wrong)
        flow_path(root).write_text(json.dumps(doc), encoding="utf-8")
        assert check_flow(flow_path(root), root), path


def test_each_approval_step_needs_its_own_branch(tmp_path: Path) -> None:
    doc = load_flow()
    second = json.loads(json.dumps(action(doc, WAIT)))
    second["runAfter"] = {"Decision": ["Succeeded"]}
    inner(doc)["actions"]["Second"] = second
    found = check_doc(tmp_path / "a", doc)
    assert [item.message for item in found] == [
        "approval Second has no step that runs after Failed or TimedOut"
    ]
    compose(1, "Second")(doc)
    action(doc, "Extra")["runAfter"] = {"Second": ["Failed"]}
    assert check_doc(tmp_path / "b", doc) == []


def test_hostile_text_is_escaped_and_cut(tmp_path: Path) -> None:
    name = "\u202e\n" + "a" * 5000
    doc = load_flow()
    inner(doc)["actions"][name] = {
        "type": "Compose",
        "inputs": f"@{name}()",
        "runAfter": {name + "x": ["Succeeded"]},
    }
    parameters(doc)["item/" + name] = f"a@{'b' * 5000}.invalid"
    reference(doc)["connection"]["connectionReferenceLogicalName"] = name
    findings = check_doc(tmp_path, doc)
    assert len(findings) >= 4
    for item in findings:
        line = f"{item.file}: {item.rule}: {item.message}"
        assert line.isascii() and line.isprintable()
        assert len(line) < 400


def test_largest_flow_is_checked_quickly(tmp_path: Path) -> None:
    doc = load_flow()
    long = "a@" * 20_000 + "a@" + "b" * 20_000 + ".invalid"
    for index in range(MAX_ACTIONS - 7):
        inner(doc)["actions"][f"extra{index}"] = {
            "type": "Compose",
            "inputs": [long if index < 5 else "@utcNow()"] * 2,
            "runAfter": {
                f"extra{n}": ["Succeeded"] for n in range(max(0, index - 150), index)
            },
        }
    data = json.dumps(doc).encode()
    assert len(data) < MAX_BYTES
    start = time.monotonic()
    findings = check_bytes(tmp_path, data)
    assert time.monotonic() - start < 20
    assert rules(findings) == ["flow-expression", "flow-literal"]


def test_more_actions_than_the_limit_is_a_finding(tmp_path: Path) -> None:
    doc = load_flow()
    step = {"type": "Compose", "inputs": 1, "runAfter": {}}
    for index in range(MAX_ACTIONS - 7):
        inner(doc)["actions"][f"extra{index}"] = step
    assert check_doc(tmp_path / "a", doc) == []
    inner(doc)["actions"]["one_more"] = step
    assert rules(check_doc(tmp_path / "b", doc)) == ["flow-shape"]


def test_workflows_folder_needs_a_flow(tmp_path: Path) -> None:
    assert [item.message for item in check_workflows(tmp_path)] == [
        "no flow file in the Workflows folder"
    ]


@pytest.mark.parametrize(
    "name", ["notes.txt", "Other.JSON", ".ds_store", "lonely.json.data.xml"]
)
def test_unexpected_entry_in_workflows_is_a_finding(tmp_path: Path, name: str) -> None:
    root = copy_solution(tmp_path / "src")
    (root / "Workflows" / name).write_bytes(b"x")
    assert [(item.file, item.message) for item in check_workflows(root)] == [
        (name, "not a flow file or the data file of one")
    ]


def test_a_finder_file_in_workflows_is_skipped(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    (root / "Workflows" / ".DS_Store").write_bytes(b"x")
    assert check_workflows(root) == []


def test_a_test_copy_leaves_finder_files_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    (source / "Roles").mkdir(parents=True)
    (source / "Roles" / ".DS_Store").write_bytes(b"x")
    (source / "Roles" / "a.xml").write_bytes(b"x")
    monkeypatch.setattr(solution_support, "SOURCE", source)
    root = copy_solution(tmp_path / "src")
    assert sorted(p.name for p in root.rglob("*")) == ["Roles", "a.xml"]


@pytest.mark.parametrize("kind", ["folder", "link"])
def test_only_a_plain_finder_file_is_skipped(tmp_path: Path, kind: str) -> None:
    root = copy_solution(tmp_path / "src")
    path = root / "Workflows" / ".DS_Store"
    if kind == "folder":
        path.mkdir()
    else:
        path.symlink_to(root / "Other" / "Solution.xml")
    assert [item.file for item in check_workflows(root)] == [".DS_Store"]


def test_every_flow_in_the_folder_is_checked(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    (root / "Workflows" / "second.json").write_bytes(b"{}")
    assert {item.file for item in check_workflows(root)} == {"second.json"}


def test_every_rule_has_a_negative_fixture() -> None:
    source = ROOT / "src" / "ledgerpower" / "flowcheck.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    used = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.fullmatch(r"flow-[a-z-]+", node.value)
    }
    covered = {rule for case in CASES for rule in case[2]}
    covered |= {rule for case in SOLUTION_CASES for rule in case[2]}
    covered |= {rule for _, rule in BAD_BYTES}
    covered |= {"flow-file"}
    assert len(used) == 15
    assert used == covered


def test_flow_file_rule_has_a_fixture(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    assert "flow-file" in rules(check_flow(root / "Workflows" / "none.json", root))


APPROVAL_API = "/providers/Microsoft.PowerApps/apis/shared_approvals"
NOT_BUILT_IN = "is not the built in shape"


def used(name: str, api: str, operation: str) -> Change:
    def change(doc: Any) -> None:
        host = trigger(doc)["inputs"]["host"] if name == TRIGGER else None
        found = host or inputs(doc, name)["host"]
        found.update(connectionName=api, operationId=operation)
        found.update(apiId=f"/providers/Microsoft.PowerApps/apis/{api}")

    return change


def twin_parameter(doc: Any) -> None:
    found = inner(doc)["parameters"]
    found[APPROVER.upper()] = dict(found[APPROVER])


def no_inputs(doc: Any) -> None:
    compose(1)(doc)
    action(doc, "Extra").pop("inputs")


EXACT: list[tuple[str, Change, str]] = [
    (
        "schema version that is a number",
        lambda d: d.update(schemaVersion=1),
        "schemaVersion is not text",
    ),
    (
        "parameter names that differ in case",
        twin_parameter,
        "two parameter names differ only in case",
    ),
    (
        "another trigger type",
        lambda d: trigger(d).update(type="Recurrence"),
        "the trigger type is not supported",
    ),
    ("action without inputs", no_inputs, "action Extra has no inputs"),
    (
        "limit with another key",
        lambda d: action(d, WAIT)["limit"].update(count=1),
        f"action {WAIT} has a bad limit",
    ),
    (
        "inputs with another key",
        lambda d: inputs(d).update(retry=1),
        "action Mark_pending has inputs of a bad shape",
    ),
    (
        "host with another key",
        lambda d: inputs(d)["host"].update(extra="x"),
        "action Mark_pending has inputs of a bad shape",
    ),
    (
        "operation with the wrong action type",
        lambda d: action(d, "Mark_pending").update(type="OpenApiConnectionWebhook"),
        "action Mark_pending has the wrong type or place",
    ),
    (
        "action operation used as the trigger",
        used(TRIGGER, "shared_approvals", "StartAndWaitForAnApproval"),
        "the trigger has the wrong type or place",
    ),
    (
        "parameters that are a list",
        lambda d: inputs(d).update(parameters=[]),
        "action Mark_pending has no parameters object",
    ),
    (
        "reference with another key",
        lambda d: reference(d).update(extra=1),
        "reference shared_approvals has a bad shape",
    ),
    (
        "connection with another key",
        lambda d: reference(d)["connection"].update(extra=1),
        "reference shared_approvals has a bad shape",
    ),
    (
        "connections default that is not empty",
        lambda d: inner(d)["parameters"]["$connections"].update(defaultValue={"a": 1}),
        f"parameter $connections {NOT_BUILT_IN}",
    ),
    (
        "connections with metadata",
        lambda d: inner(d)["parameters"]["$connections"].update(metadata={}),
        f"parameter $connections {NOT_BUILT_IN}",
    ),
    (
        "authentication default that is null",
        lambda d: inner(d)["parameters"]["$authentication"].update(defaultValue=None),
        f"parameter $authentication {NOT_BUILT_IN}",
    ),
    (
        "authentication of another type",
        lambda d: inner(d)["parameters"]["$authentication"].update(type="Object"),
        f"parameter $authentication {NOT_BUILT_IN}",
    ),
]


@pytest.mark.parametrize(
    ("change", "message"), [c[1:] for c in EXACT], ids=[c[0] for c in EXACT]
)
def test_flow_sub_rules_give_their_own_message(
    tmp_path: Path, change: Change, message: str
) -> None:
    doc = load_flow()
    change(doc)
    assert message in [item.message for item in check_doc(tmp_path, doc)]


def test_trigger_operation_used_as_an_action_has_the_wrong_place(
    tmp_path: Path,
) -> None:
    doc = load_flow()
    used(WAIT, "shared_commondataserviceforapps", "SubscribeWebhookTrigger")(doc)
    messages = [item.message for item in check_doc(tmp_path, doc)]
    assert f"action {WAIT} has the wrong type or place" in messages


def other_root(root: Path) -> None:
    edit(root, DATA, "<Workflow ", "<Other ")
    edit(root, DATA, "</Workflow>", "</Other>")


def listed_twice(root: Path) -> None:
    item = f'<RootComponent type="29" id="{{{WORKFLOW_ID}}}" behavior="0" />'
    edit(root, SOLUTION, "</RootComponents>", f"{item}</RootComponents>")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (other_root, "the data file does not describe this cloud flow"),
        (listed_twice, "Solution.xml does not list the flow once"),
    ],
)
def test_flow_solution_sub_rules_give_their_own_message(
    tmp_path: Path, change: Edit, message: str
) -> None:
    root = copy_solution(tmp_path / "src")
    change(root)
    assert [item.message for item in check_flow(flow_path(root), root)] == [message]


def test_repeated_literal_key_is_not_printed(tmp_path: Path) -> None:
    data = b'{"secret@host.invalid": 1, "secret@host.invalid": 2}'
    assert [item.message for item in check_bytes(tmp_path, data)] == [
        "key (hidden) repeats"
    ]


def test_literals_outside_the_flow_json_are_not_scanned(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    address = "https://a@example.invalid/x"
    edit(root, DATA, 'Name="Invoice approval"', f'Name="{address}"')
    edit(
        root,
        THRESHOLD_FILE,
        'default="Approval threshold in cents"',
        f'default="{address}"',
    )
    assert check_flow(flow_path(root), root) == []
