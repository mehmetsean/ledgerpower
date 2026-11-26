import ast
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from ledgerpower.flowsim import (
    MAX_ACTIONS,
    MAX_DEPTH,
    MAX_DIGITS,
    MAX_EXPRESSION,
    MAX_RUN_TEXT,
    MAX_TEXT,
    ActionResult,
    FlowError,
    RunTrace,
    evaluate,
    run,
)
from ledgerpower.solutioncheck import parse_xml
from tests.flow_support import ENTERED, OTHER, WAIT, answer, definition, invoice
from tests.solution_support import APPROVAL, INVOICE, SOURCE

OPEN, PENDING, APPROVED, REJECTED = 512900000, 512900001, 512900002, 512900003
SAID_YES, SAID_NO, TIMED_OUT, MISSING = 512900000, 512900001, 512900002, 512900003


def labels(entity: str, column: str) -> dict[int, str]:
    root = parse_xml((SOURCE / entity).read_bytes())
    result = {}
    for attribute in root.iter("attribute"):
        if attribute.findtext("LogicalName") == column:
            for option in attribute.iter("option"):
                label = option.find("labels/label")
                assert label is not None
                result[int(option.get("value", ""))] = label.get("description", "")
    return result


def test_model_option_numbers_are_the_table_options() -> None:
    assert labels(INVOICE, "tzk_status") == {
        OPEN: "Open",
        PENDING: "Pending",
        APPROVED: "Approved",
        REJECTED: "Rejected",
    }
    assert labels(APPROVAL, "tzk_decision") == {
        SAID_YES: "Approved",
        SAID_NO: "Rejected",
        TIMED_OUT: "TimedOut",
        MISSING: "Missing",
    }


def simulate(
    results: Mapping[str, ActionResult] | None = None,
    body: Mapping[str, object] | None = None,
) -> RunTrace:
    return run(definition(), invoice() if body is None else body, results or {})


def approval(outcome: str, email: str = OTHER) -> dict[str, ActionResult]:
    return {WAIT: ActionResult("Succeeded", answer(outcome, email))}


def written(trace: RunTrace) -> tuple[list[int], list[Any]]:
    statuses: list[int] = []
    rows: list[Any] = []
    for step in trace.steps:
        inputs: Any = step.inputs
        if step.status != "Succeeded" or not isinstance(inputs, dict):
            continue
        parameters = inputs.get("parameters", {})
        if parameters.get("entityName") == "tzk_invoices":
            statuses.append(parameters["item/tzk_status"])
        if parameters.get("entityName") == "tzk_approvals":
            rows.append(parameters)
    return statuses, rows


def decisions(trace: RunTrace) -> list[int]:
    return [row["item/tzk_decision"] for row in written(trace)[1]]


def step_status(trace: RunTrace) -> dict[str, str]:
    return {step.name: step.status for step in trace.steps}


@pytest.mark.parametrize(
    ("cents", "fired"), [(0, False), (99999, False), (100000, True), (100001, True)]
)
def test_model_threshold_starts_the_flow_at_and_above(cents: int, fired: bool) -> None:
    trace = simulate(approval("Approve"), invoice(cents))
    assert trace.fired is fired
    assert (WAIT in step_status(trace)) is fired
    if not fired:
        assert trace.steps == ()


def test_model_threshold_is_read_from_the_parameter() -> None:
    changed = definition()
    name = "Approval threshold in cents (tzk_approvalthresholdcents)"
    changed["parameters"][name]["defaultValue"] = 5
    assert run(changed, invoice(5), {}).fired
    assert not run(changed, invoice(4), {}).fired


def test_model_approve_ends_approved_with_one_row() -> None:
    trace = simulate(approval("Approve"))
    assert written(trace)[0] == [PENDING, APPROVED]
    assert written(trace)[1] == [
        {
            "entityName": "tzk_approvals",
            "item/tzk_name": "INV-1",
            "item/tzk_invoice@odata.bind": "/tzk_invoices(invoice-1)",
            "item/tzk_decision": SAID_YES,
            "item/tzk_approver": OTHER,
            "item/tzk_decidedon": "2026-01-05",
        }
    ]
    assert step_status(trace) == {
        "Mark_pending": "Succeeded",
        "Wait_for_approval": "Succeeded",
        "Decision": "Succeeded",
        "Update_invoice_status": "Succeeded",
        "Record_decision": "Succeeded",
        "Reopen_invoice": "Skipped",
        "Record_failure": "Skipped",
    }


def test_model_reject_ends_rejected_with_one_row() -> None:
    trace = simulate(approval("Reject"))
    assert written(trace)[0] == [PENDING, REJECTED]
    assert decisions(trace) == [SAID_NO]


def test_model_timeout_ends_open_with_one_timed_out_row() -> None:
    trace = simulate({WAIT: ActionResult("TimedOut", {})})
    assert written(trace)[0] == [PENDING, OPEN]
    assert decisions(trace) == [TIMED_OUT]
    row = written(trace)[1][0]
    assert row["item/tzk_approver"] == ""
    assert row["item/tzk_decidedon"] is None
    assert step_status(trace)["Record_failure"] == "Skipped"


@pytest.mark.parametrize("outcome", ["Approve", "Reject"])
@pytest.mark.parametrize("email", [ENTERED, ENTERED.upper()])
def test_model_entering_user_as_approver_is_refused(outcome: str, email: str) -> None:
    trace = simulate(approval(outcome, email))
    assert written(trace)[0] == [PENDING, OPEN]
    assert decisions(trace) == [MISSING]
    assert written(trace)[1][0]["item/tzk_approver"] == email


@pytest.mark.parametrize(
    ("body", "entered"),
    [
        (answer("Approve", ""), ENTERED),
        ({"outcome": "Approve"}, ENTERED),
        (answer("Approve"), ""),
        (answer("Approve"), None),
        (answer("approve"), ENTERED),
        (answer("Something"), ENTERED),
    ],
)
def test_model_unclear_answer_is_never_approved(
    body: Mapping[str, object], entered: object
) -> None:
    trace = simulate({WAIT: ActionResult("Succeeded", body)}, invoice(entered=entered))
    assert APPROVED not in written(trace)[0]
    assert written(trace)[0][-1] == OPEN
    assert len(decisions(trace)) == 1
    assert decisions(trace) == [MISSING]


def test_model_surrounding_space_is_not_trimmed_in_the_same_person_rule() -> None:
    trace = simulate(approval("Approve", f" {ENTERED}"))
    assert decisions(trace) == [SAID_YES]


def test_model_empty_response_list_takes_the_failure_path() -> None:
    body = {"outcome": "Approve", "responses": []}
    trace = simulate({WAIT: ActionResult("Succeeded", body)})
    assert step_status(trace)["Decision"] == "Failed"
    assert written(trace)[0] == [PENDING, OPEN]
    assert decisions(trace) == [MISSING]


@pytest.mark.parametrize("status", ["Failed", "TimedOut"])
@pytest.mark.parametrize(
    ("step", "statuses"),
    [
        ("Mark_pending", [OPEN]),
        ("Update_invoice_status", [PENDING, OPEN]),
        ("Record_decision", [PENDING, APPROVED, OPEN]),
    ],
)
def test_model_failed_dataverse_step_ends_open_with_one_row(
    step: str, statuses: list[int], status: str
) -> None:
    results = approval("Approve")
    results[step] = ActionResult(status, {})
    trace = simulate(results)
    assert written(trace)[0] == statuses
    assert decisions(trace) == [MISSING]
    assert step_status(trace)["Record_failure"] == "Succeeded"


def test_model_failed_approval_ends_open_with_one_row() -> None:
    trace = simulate({WAIT: ActionResult("Failed", {})})
    assert step_status(trace)["Decision"] == "Skipped"
    assert written(trace)[0] == [PENDING, OPEN]
    assert decisions(trace) == [MISSING]


def test_model_failed_reopen_still_writes_one_row() -> None:
    results = approval("Approve")
    results["Record_decision"] = ActionResult("Failed", {})
    results["Reopen_invoice"] = ActionResult("Failed", {})
    trace = simulate(results)
    assert written(trace)[0] == [PENDING, APPROVED]
    assert decisions(trace) == [MISSING]


def test_model_failed_failure_row_leaves_no_row() -> None:
    results = approval("Approve")
    results["Update_invoice_status"] = ActionResult("Failed", {})
    results["Record_failure"] = ActionResult("Failed", {})
    trace = simulate(results)
    assert written(trace) == ([PENDING, OPEN], [])


STEPS = ["Mark_pending", WAIT, "Update_invoice_status", "Record_decision"]


@given(
    st.fixed_dictionaries(
        {name: st.sampled_from(["Succeeded", "Failed", "TimedOut"]) for name in STEPS}
    ),
    st.sampled_from(["Approve", "Reject"]),
    st.sampled_from([ENTERED, OTHER]),
)
@settings(max_examples=200, deadline=None)
def test_model_one_row_when_the_failure_steps_work(
    statuses: dict[str, str], outcome: str, email: str
) -> None:
    results = {name: ActionResult(status, {}) for name, status in statuses.items()}
    results[WAIT] = ActionResult(statuses[WAIT], answer(outcome, email))
    trace = simulate(results)
    assert len(decisions(trace)) == 1
    approved = written(trace)[0][-1] == APPROVED
    clean = all(status == "Succeeded" for status in statuses.values())
    assert approved == (clean and outcome == "Approve" and email != ENTERED)


SCOPE: Mapping[str, object] = {
    "parameters": {"Limit (x)": 10, "it's": "q"},
    "trigger": {"body": {"a": "Text", "n": 7, "list": [{"b": 1}]}},
    "actions": {"Step": {"status": "Failed", "outputs": {"body": {"c": None}}}},
}


@pytest.mark.parametrize(
    ("expression", "value"),
    [
        ("@parameters('Limit (x)')", 10),
        ("@parameters('it''s')", "q"),
        ("@triggerOutputs()?['body/a']", "Text"),
        ("@triggerOutputs()?['body']?['n']", 7),
        ("@triggerOutputs()?['body/list']?[0]?['b']", 1),
        ("@triggerOutputs()?['body/none']?[0]?['b']", None),
        ("@actions('Step')?['status']", "Failed"),
        ("@outputs('Step')?['body/c']", None),
        ("@equals('a', 'a')", True),
        ("@equals('a', 'A')", False),
        ("@equals(1, '1')", False),
        ("@greaterOrEquals(7, 7)", True),
        ("@greaterOrEquals(-1, 0)", False),
        ("@or(equals(1, 2), equals(2, 2))", True),
        ("@or(equals(1, 2), equals(3, 2), equals(0, 1))", False),
        ("@toLower('AbC')", "abc"),
        ("@coalesce(outputs('Step')?['body/c'], 'x')", "x"),
        ("@coalesce(outputs('Step')?['body/c'])", None),
        ("@concat('a', 'b', '')", "ab"),
        ("@if(equals(1, 1), 'yes', 'no')", "yes"),
        ("@if(equals(1, 2),'yes' ,  'no' )", "no"),
    ],
)
def test_model_expression_values(expression: str, value: object) -> None:
    assert evaluate(expression, SCOPE) == value
    assert type(evaluate(expression, SCOPE)) is type(value)


def test_model_equals_keeps_booleans_apart_from_numbers() -> None:
    scope = {"parameters": {"t": True, "one": 1}, "actions": {}}
    assert evaluate("@equals(parameters('t'), parameters('one'))", scope) is False


REFUSED = [
    ("plain text", "an expression starts with @ and a function name"),
    ("@@equals(1, 1)", "an expression starts with @ and a function name"),
    ("@{concat('a')}", "an expression starts with @ and a function name"),
    ("@ equals(1, 1)", "an expression starts with @ and a function name"),
    ("@true", "expected ( after true"),
    ("@body('Step')", "function body is not supported"),
    ("@Equals(1, 1)", "function Equals is not supported"),
    ("@equals(1)", "equals takes 2 arguments, not 1"),
    ("@equals(1, 2, 3)", "equals takes 2 arguments, not 3"),
    ("@or(equals(1, 1))", "or takes at least 2 arguments, not 1"),
    ("@triggerOutputs('a')", "triggerOutputs takes 0 arguments, not 1"),
    ("@parameters(coalesce('a'))", "parameters takes one quoted name"),
    ("@outputs(1)", "outputs takes one quoted name"),
    ("@actions('Step')['status']", "unexpected text at position 16"),
    ("@actions('Step').status", "unexpected text at position 16"),
    ("@concat('a') ", "unexpected text at position 12"),
    ("@concat('a') x", "unexpected text after the expression"),
    ("@concat('a)", "unexpected text at position 8"),
    ("@concat('a',)", "expected a value"),
    ("@concat('a' 'b')", "expected , or )"),
    ("@concat(1.5)", "unexpected text at position 9"),
    ("@concat(true)", "expected ( after true"),
    ("@concat('a')?[-1]", "an index is a whole number from 0 or a quoted key"),
    ("@concat('a')?[concat('a')]", "an index is a whole number from 0 or a quoted key"),
    ("@concat('a')?['a'", "expected ]"),
    ("@concat(1234567890123456)", "a number has at most 15 digits"),
    ("@concat('a')?[1234567890123456]", "a number has at most 15 digits"),
    ("@concat(", "expected a value"),
    ("@concat", "expected ( after concat"),
]


@pytest.mark.parametrize(("expression", "message"), REFUSED)
def test_model_refuses_other_expression_forms(expression: str, message: str) -> None:
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        evaluate(expression, SCOPE)


def test_model_longest_number_is_accepted() -> None:
    digits = "9" * MAX_DIGITS
    assert evaluate(f"@coalesce({digits})", {}) == int(digits)
    assert MAX_DIGITS == 15


def test_model_expression_length_limit() -> None:
    start, end = "@concat('", "')"
    fits = start + "a" * (MAX_EXPRESSION - len(start) - len(end)) + end
    assert evaluate(fits, {}) == "a" * (MAX_EXPRESSION - 11)
    message = f"an expression has at most {MAX_EXPRESSION} characters"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        evaluate(start + "a" + fits[len(start) :], {})


def test_model_expression_depth_limit() -> None:
    def nested(depth: int) -> str:
        return "@" + "concat(" * depth + "'a'" + ")" * depth

    assert evaluate(nested(MAX_DEPTH), {}) == "a"
    message = f"calls nest at most {MAX_DEPTH} deep"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        evaluate(nested(MAX_DEPTH + 1), {})


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        ("@if('x', 1, 2)", "if needs true or false first"),
        ("@or(equals(1, 1), 'x')", "or needs true or false values"),
        ("@greaterOrEquals('2', 1)", "greaterOrEquals needs two numbers"),
        ("@greaterOrEquals(equals(1, 1), 1)", "greaterOrEquals needs two numbers"),
        ("@toLower(coalesce(outputs('Step')?['body/c']))", "toLower needs text"),
        ("@equals(triggerOutputs()?['body/list'], 1)", "equals needs simple values"),
        ("@equals(1, triggerOutputs()?['body'])", "equals needs simple values"),
        ("@concat('a', 1)", "concat needs text values"),
        ("@parameters('none')", "no parameter named none"),
        ("@outputs('none')", "no finished action named none"),
        ("@actions('none')?['status']", "no finished action named none"),
        ("@triggerOutputs()?['body/a']?['b']", "cannot read key b of this value"),
        ("@triggerOutputs()?['body/a']?[0]", "cannot read item 0 of this value"),
        ("@triggerOutputs()?['body/list']?[1]", "cannot read item 1 of this value"),
        ("@if(equals(1, 1), 'a', toLower(1))", "toLower needs text"),
    ],
)
def test_model_refuses_wrong_values(expression: str, message: str) -> None:
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        evaluate(expression, SCOPE)


@pytest.mark.parametrize("scope", [{}, {"parameters": [], "actions": "x"}])
def test_model_wrong_scope_is_a_flow_error(scope: Mapping[str, object]) -> None:
    for expression, kind in (
        ("@parameters('a')", "parameter"),
        ("@outputs('a')", "finished action"),
    ):
        message = f"no {kind} named a"
        with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
            evaluate(expression, scope)
    assert evaluate("@triggerOutputs()", scope) is None


def test_model_error_text_is_escaped_and_cut() -> None:
    message = "no parameter named \\u202e\\n" + "a" * 72
    assert len(message) == len("no parameter named ") + 80
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        evaluate("@parameters('\u202e\n" + "a" * 500 + "')", SCOPE)


Change = Any


def broken(change: Change) -> Any:
    doc = definition()
    change(doc)
    return doc


def action(doc: Any, name: str = "Decision") -> Any:
    return doc["actions"][name]


TRIGGER = "When_an_invoice_is_created"


def trigger(doc: Any) -> Any:
    return doc["triggers"][TRIGGER]


NOT_SUPPORTED: list[tuple[Change, str]] = [
    (lambda d: d.update(outputs={}), "definition has unsupported keys"),
    (lambda d: d.update(parameters=[]), "parameters are not an object"),
    (lambda d: d["parameters"].update(x=1), "parameter x is not an object"),
    (lambda d: d.update(triggers={}), "exactly one trigger is needed"),
    (lambda d: d["triggers"].update(b=trigger(d)), "exactly one trigger is needed"),
    (lambda d: d.update(triggers=[]), "exactly one trigger is needed"),
    (
        lambda d: trigger(d).update(type="Recurrence"),
        "the trigger type is not supported",
    ),
    (lambda d: trigger(d).update(splitOn="x"), "the trigger has unsupported keys"),
    (lambda d: trigger(d).update(inputs=1), "the trigger has no inputs object"),
    (lambda d: trigger(d).update(conditions={}), "conditions are not a list"),
    (lambda d: trigger(d).update(conditions=[1]), "a condition is not one expression"),
    (
        lambda d: trigger(d).update(conditions=[{"expression": "x"}]),
        "an expression starts with @ and a function name",
    ),
    (
        lambda d: trigger(d).update(
            conditions=[{"expression": "@outputs('Decision')"}]
        ),
        "no earlier action named Decision",
    ),
    (lambda d: d.update(actions={}), "actions are missing"),
    (lambda d: d.update(actions=[]), "actions are missing"),
    (lambda d: d["actions"].update(x=1), "action x is not an object"),
    (lambda d: action(d).update(type="If"), "action Decision has an unsupported type"),
    (lambda d: action(d).update(type=[]), "action Decision has an unsupported type"),
    (
        lambda d: action(d).update({"else": {}}),
        "action Decision has unsupported keys",
    ),
    (lambda d: action(d).pop("inputs"), "action Decision has no inputs"),
    (
        lambda d: action(d, "Mark_pending").update(inputs="x"),
        "action Mark_pending has no parameters object",
    ),
    (
        lambda d: action(d).pop("runAfter"),
        "action Decision has no runAfter object",
    ),
    (
        lambda d: action(d).update(runAfter={WAIT: []}),
        "action Decision has a bad runAfter list",
    ),
    (
        lambda d: action(d).update(runAfter={WAIT: ["Done"]}),
        "action Decision has a bad runAfter list",
    ),
    (
        lambda d: action(d).update(runAfter={WAIT: [[]]}),
        "action Decision has a bad runAfter list",
    ),
    (
        lambda d: action(d).update(runAfter={"Gone": ["Succeeded"]}),
        "action Decision runs after a missing action",
    ),
    (
        lambda d: action(d, "Mark_pending").update(
            runAfter={"Record_failure": ["Succeeded"]}
        ),
        "the runAfter links hold a cycle",
    ),
    (
        lambda d: action(d).update(inputs="@parameters('none')"),
        "no parameter named none",
    ),
    (
        lambda d: action(d).update(inputs="@outputs('Record_decision')"),
        "no earlier action named Record_decision",
    ),
    (
        lambda d: action(d).update(inputs=["a @{concat('b')}"]),
        "text with @{ is not supported",
    ),
    (lambda d: action(d).update(inputs={"@x": 1}), "a key must not start with @"),
]


@pytest.mark.parametrize(("change", "message"), NOT_SUPPORTED)
def test_model_refuses_a_definition_outside_the_subset(
    change: Change, message: str
) -> None:
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        run(broken(change), invoice(), {})


@pytest.mark.parametrize(
    "expression",
    ["@equals('@{x}', '@{x}')", "@equals(concat('a@{', 'b'), 'c')"],
)
def test_model_refuses_a_brace_expression_in_a_condition(expression: str) -> None:
    changed = broken(
        lambda d: next(iter(d["triggers"].values()))["conditions"][0].update(
            expression=expression
        )
    )
    message = "text with @{ is not supported"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        run(changed, invoice(), {})
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        evaluate(expression, SCOPE)


@pytest.mark.parametrize("value", ["a@{b}", {"k": ["@{b}"]}, {"@{k}": 1}])
def test_model_refuses_a_brace_expression_in_a_default_value(value: object) -> None:
    changed = broken(
        lambda d: d["parameters"]["$connections"].update(defaultValue=value)
    )
    message = "text with @{ is not supported"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        run(changed, invoice(), {})


def many(count: int) -> Any:
    step = {"type": "Compose", "inputs": 1, "runAfter": {}}
    return broken(lambda d: d.update(actions={f"a{n}": step for n in range(count)}))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda: [], "the definition is not an object"),
        (
            lambda: broken(lambda d: action(d).update(inputs={1: 2})),
            "a key is not text",
        ),
    ],
)
def test_model_refuses_values_that_json_cannot_hold(
    change: Callable[[], Any], message: str
) -> None:
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        run(change(), invoice(), {})


def test_model_action_count_limit() -> None:
    assert len(run(many(MAX_ACTIONS), invoice(), {}).steps) == MAX_ACTIONS
    message = f"at most {MAX_ACTIONS} actions are supported"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        run(many(MAX_ACTIONS + 1), invoice(), {})


def test_model_input_depth_limit() -> None:
    def nested(depth: int) -> Any:
        value: object = 1
        for _ in range(depth):
            value = [value]
        return broken(lambda d: action(d).update(inputs=value))

    assert run(nested(MAX_DEPTH), invoice(), {}).fired
    message = f"inputs nest at most {MAX_DEPTH} deep"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        run(nested(MAX_DEPTH + 1), invoice(), {})


@pytest.mark.parametrize(
    ("results", "message"),
    [
        ({"Gone": ActionResult("Failed", {})}, "no connector action named Gone"),
        (
            {"Decision": ActionResult("Failed", {})},
            "no connector action named Decision",
        ),
        ({WAIT: ActionResult("Skipped", {})}, "a result status is not supported"),
    ],
)
def test_model_refuses_wrong_action_results(
    results: dict[str, ActionResult], message: str
) -> None:
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        run(definition(), invoice(), results)


@pytest.mark.parametrize(
    ("cents", "message"),
    [
        (None, "greaterOrEquals needs two numbers"),
        ("100000", "greaterOrEquals needs two numbers"),
    ],
)
def test_model_bad_trigger_value_is_a_flow_error(cents: object, message: str) -> None:
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        run(definition(), invoice(cents), {})


def test_model_condition_must_be_true_or_false() -> None:
    changed = broken(
        lambda d: trigger(d).update(conditions=[{"expression": "@concat('a')"}])
    )
    message = "a trigger condition is not true or false"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        run(changed, invoice(), {})


def test_model_trigger_without_conditions_always_fires() -> None:
    changed = broken(lambda d: trigger(d).pop("conditions"))
    assert run(changed, invoice(0), {}).fired


def test_model_every_condition_must_hold() -> None:
    def two(first: str, second: str) -> Any:
        conditions = [{"expression": first}, {"expression": second}]
        return broken(lambda d: trigger(d).update(conditions=conditions))

    yes, no = "@equals(1, 1)", "@equals(1, 2)"
    assert run(two(yes, yes), invoice(), {}).fired
    assert not run(two(yes, no), invoice(), {}).fired
    assert not run(two(no, yes), invoice(), {}).fired


def test_model_approval_is_asked_of_the_approver_parameter() -> None:
    changed = definition()
    changed["parameters"]["Approver email (tzk_approveremail)"]["defaultValue"] = "x"
    trace = run(changed, invoice(), {})
    asked: Any = next(step.inputs for step in trace.steps if step.name == WAIT)
    assert asked["parameters"] == {
        "approvalType": "Basic",
        "WebhookApprovalCreationInput/title": "Approve invoice INV-1",
        "WebhookApprovalCreationInput/assignedTo": "x",
        "WebhookApprovalCreationInput/details": (
            f"Entered by {ENTERED}. "
            "The person who entered an invoice may not approve it."
        ),
    }


def test_model_runs_in_run_after_order_not_file_order() -> None:
    changed = definition()
    changed["actions"] = dict(reversed(list(changed["actions"].items())))
    trace = run(changed, invoice(), approval("Approve"))
    assert [step.name for step in trace.steps] == [
        "Mark_pending",
        "Wait_for_approval",
        "Decision",
        "Update_invoice_status",
        "Record_decision",
        "Reopen_invoice",
        "Record_failure",
    ]


def test_model_run_after_needs_every_listed_action() -> None:
    step = {"type": "Compose", "inputs": 1, "runAfter": {}}
    both = {**step, "runAfter": {"a": ["Succeeded"], "b": ["Failed"]}}
    changed = broken(lambda d: d.update(actions={"a": step, "b": step, "c": both}))
    assert step_status(run(changed, invoice(), {}))["c"] == "Skipped"


def test_model_failed_step_keeps_the_error_and_the_trace() -> None:
    changed = broken(lambda d: action(d).update(inputs="@toLower(1)"))
    trace = run(changed, invoice(), approval("Approve"))
    failed = next(step for step in trace.steps if step.name == "Decision")
    assert (failed.status, failed.error) == ("Failed", "toLower needs text")
    assert len(trace.steps) == 7
    assert decisions(trace) == [MISSING]


def test_model_connector_step_with_bad_input_fails_without_a_result() -> None:
    def change(doc: Any) -> None:
        parameters = action(doc, "Mark_pending")["inputs"]["parameters"]
        parameters["recordId"] = "@toLower(1)"

    trace = run(broken(change), invoice(), {})
    assert step_status(trace)["Mark_pending"] == "Failed"
    assert decisions(trace) == [MISSING]


def test_model_concat_result_limit() -> None:
    half = "a" * (MAX_TEXT // 2)
    scope = {"parameters": {"a": half, "b": half + "a"}}
    both = "@concat(parameters('a'), parameters('a'))"
    assert evaluate(both, scope) == half + half
    message = f"a concat result has at most {MAX_TEXT} characters"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        evaluate("@concat(parameters('a'), parameters('b'))", scope)


leaves = st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=8)
values = st.recursive(
    leaves,
    lambda inner: (
        st.lists(inner, max_size=3)
        | st.dictionaries(st.text(max_size=8), inner, max_size=3)
    ),
    max_leaves=10,
)
pieces = st.sampled_from(
    [
        "@",
        "if",
        "equals",
        "greaterOrEquals",
        "or",
        "toLower",
        "coalesce",
        "concat",
        "parameters",
        "outputs",
        "actions",
        "triggerOutputs",
        "(",
        ")",
        ",",
        " ",
        "?[",
        "]",
        "'Step'",
        "'status'",
        "'body/a'",
        "'",
        "0",
        "-1",
        "x",
    ]
)


@given(st.one_of(st.text(max_size=60), st.lists(pieces, max_size=30).map("".join)))
@settings(max_examples=600, deadline=None)
def test_model_evaluate_never_raises_other_errors(text: str) -> None:
    for expression in (text, "@" + text):
        try:
            evaluate(expression, SCOPE)
            event("value")
        except FlowError:
            event("flow error")


calls = st.recursive(
    st.sampled_from(["'a'", "1", "triggerOutputs()?['body/n']", "outputs('Step')"]),
    lambda inner: st.builds(
        lambda name, args: f"{name}({', '.join(args)})",
        st.sampled_from(
            ["if", "equals", "greaterOrEquals", "or", "toLower", "coalesce", "concat"]
        ),
        st.lists(inner, min_size=1, max_size=3),
    ),
    max_leaves=8,
)


@given(calls, values)
@settings(max_examples=400, deadline=None)
def test_model_well_formed_calls_never_raise_other_errors(
    text: str, value: object
) -> None:
    scope = {**SCOPE, "trigger": {"body": {"n": value}}}
    try:
        evaluate("@" + text, scope)
        event("value")
    except FlowError:
        event("flow error")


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


@given(st.data())
@settings(max_examples=500, deadline=None)
def test_model_run_never_raises_other_errors(data: st.DataObject) -> None:
    doc = definition()
    for _ in range(data.draw(st.integers(1, 3))):
        path = data.draw(st.sampled_from(paths(doc)))
        target: Any = doc
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = data.draw(values)
    names = st.sampled_from([WAIT, "Mark_pending", "Decision", "x"])
    status = st.sampled_from(["Succeeded", "Failed", "TimedOut", "Skipped"])
    bodies = st.dictionaries(
        st.sampled_from(["outcome", "responses"]), values, max_size=2
    )
    results = data.draw(
        st.dictionaries(names, st.builds(ActionResult, status, bodies), max_size=2)
    )
    body = data.draw(
        st.dictionaries(st.sampled_from(sorted(invoice())), values, max_size=4)
    )
    try:
        run(doc, body, results)
        event("trace")
    except FlowError:
        event("flow error")


@given(values, values)
@settings(deadline=None)
def test_model_random_definitions_never_raise_other_errors(
    first: object, second: object
) -> None:
    for doc in ({"actions": first, "triggers": second}, {str(first): second}):
        try:
            run(doc, {}, {})
        except FlowError:
            continue
        raise AssertionError("the definition was accepted")


def copies(count: int, extra: str = "") -> Any:
    step = {"type": "Compose", "inputs": "@concat(parameters('big'))"}
    steps = {f"a{n}": {**step, "runAfter": {}} for n in range(count)}
    if extra:
        last = {"type": "Compose", "inputs": extra, "runAfter": {}}
        steps["last"] = last

    def change(doc: Any) -> None:
        doc["parameters"]["big"] = {"type": "String", "defaultValue": "a" * MAX_TEXT}
        doc["actions"] = steps

    return broken(change)


def test_model_run_text_total_limit() -> None:
    fits = MAX_RUN_TEXT // MAX_TEXT
    assert fits == 10
    trace = run(copies(fits), invoice(), {})
    assert [step.status for step in trace.steps] == ["Succeeded"] * fits
    trace = run(copies(fits, "@concat('a')"), invoice(), {})
    last = trace.steps[-1]
    message = f"the text results of a run have at most {MAX_RUN_TEXT} characters"
    assert (last.status, last.error) == ("Failed", message)
    trace = run(copies(fits + 1), invoice(), {})
    assert [step.status for step in trace.steps].count("Failed") == 1


def test_model_run_text_total_counts_every_expression_of_one_step() -> None:
    changed = copies(1)
    changed["actions"]["a0"]["inputs"] = ["@concat(parameters('big'))"] * 11
    assert run(changed, invoice(), {}).steps[0].status == "Failed"
    changed["actions"]["a0"]["inputs"] = ["a" * MAX_TEXT] * 11
    assert run(changed, invoice(), {}).steps[0].status == "Succeeded"


def test_model_to_lower_has_no_final_sigma_rule() -> None:
    capital, small = chr(0x3A3), chr(0x3C3)
    scope = {"parameters": {"a": "A" + capital, "b": capital + " " + capital}}
    assert evaluate("@toLower(parameters('a'))", scope) == "a" + small
    assert evaluate("@toLower(parameters('b'))", scope) == small + " " + small


def test_model_to_lower_result_limit() -> None:
    scope = {"parameters": {"a": "A" * MAX_TEXT, "b": "A" * (MAX_TEXT + 1)}}
    assert evaluate("@toLower(parameters('a'))", scope) == "a" * MAX_TEXT
    message = f"a toLower result has at most {MAX_TEXT} characters"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        evaluate("@toLower(parameters('b'))", scope)


def test_model_every_test_name_says_it_is_a_model() -> None:
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    names = [
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    ]
    assert len(names) > 20
    assert all(name.startswith("test_model_") for name in names)
