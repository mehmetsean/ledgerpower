import itertools
import json
import re
import tempfile
from pathlib import Path

from hypothesis import event, given, settings
from hypothesis import strategies as st

from ledgerpower.flowcheck import check_flow
from ledgerpower.flowsim import FlowError, load_plan, run
from ledgerpower.solutioncheck import Finding
from tests.flow_support import FLOW, WAIT, invoice, load_flow
from tests.solution_support import SOURCE, copy_solution
from tests.test_flowcheck import (
    CUSTOM,
    DATA,
    SOLUTION,
    THRESHOLD_FILE,
    check_bytes,
    check_doc,
    compose,
    inner,
    paths,
    put,
    rules,
)

leaves = st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=8)
values = st.recursive(
    leaves,
    lambda items: (
        st.lists(items, max_size=3)
        | st.dictionaries(st.text(max_size=8), items, max_size=3)
    ),
    max_leaves=10,
)


def run_check(data: bytes) -> list[Finding]:
    with tempfile.TemporaryDirectory() as folder:
        return check_bytes(Path(folder), data)


@given(st.one_of(st.binary(max_size=200), values.map(lambda v: json.dumps(v).encode())))
@settings(max_examples=100, deadline=None)
def test_random_files_never_raise_and_give_a_finding(data: bytes) -> None:
    assert run_check(data)


@given(st.data())
@settings(max_examples=100, deadline=None)
def test_cut_off_files_give_a_finding(data: st.DataObject) -> None:
    body = FLOW.read_bytes().rstrip()
    cut = data.draw(st.integers(0, len(body) - 1))
    assert "flow-json" in rules(run_check(body[:cut]))


XML_READ = [
    DATA,
    SOLUTION,
    CUSTOM,
    THRESHOLD_FILE,
    "Entities/tzk_approval/Entity.xml",
    "Entities/tzk_invoice/Entity.xml",
    "Entities/tzk_vendor/Entity.xml",
]


def check_xml(name: str, data: bytes) -> list[Finding]:
    with tempfile.TemporaryDirectory() as folder:
        root = copy_solution(Path(folder) / "src")
        (root / name).write_bytes(data)
        return check_flow(root / "Workflows" / FLOW.name, root)


@given(st.sampled_from(XML_READ), st.binary(max_size=200))
@settings(max_examples=150, deadline=None)
def test_random_xml_files_never_raise_and_give_a_finding(
    name: str, data: bytes
) -> None:
    assert check_xml(name, data)


@given(st.sampled_from(XML_READ), st.data())
@settings(max_examples=150, deadline=None)
def test_cut_off_xml_files_give_a_finding(name: str, data: st.DataObject) -> None:
    body = (SOURCE / name).read_bytes().rstrip()
    cut = data.draw(st.integers(0, len(body) - 1))
    assert check_xml(name, body[:cut])


names = st.sampled_from(
    [WAIT, "Decision", "Mark_pending", "Record_failure", "x", "@x", "$schema"]
)
replacements = st.one_of(
    values,
    names,
    st.sampled_from(
        [
            "Succeeded",
            "TimedOut",
            "Compose",
            "OpenApiConnection",
            "@outputs('Decision')",
            "@parameters('$authentication')",
            "StartAndWaitForAnApproval",
            "tzk_approvals",
        ]
    ),
)


@given(st.data())
@settings(max_examples=300, deadline=None)
def test_random_edits_never_raise_and_a_clean_flow_runs(data: st.DataObject) -> None:
    doc = load_flow()
    for _ in range(data.draw(st.integers(1, 3))):
        path = data.draw(st.sampled_from(paths(doc)))
        put(doc, path, data.draw(replacements))
    findings = run_check(json.dumps(doc).encode())
    if findings:
        event("findings")
        return
    event("clean")
    try:
        run(inner(doc), invoice(), {})
    except FlowError as error:
        assert str(error) in (
            "greaterOrEquals needs two numbers",
            "a trigger condition is not true or false",
        )


pieces = st.sampled_from(
    [
        "@",
        "{",
        "if",
        "equals",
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
        "'Decision'",
        "'Record_failure'",
        "'status'",
        "'body/tzk_name'",
        "'$authentication'",
        "'",
        "1",
        "x",
    ]
)


whole_calls = st.sampled_from(
    [
        "concat('a')",
        "outputs('Decision')",
        "outputs('Record_failure')",
        "actions('Decision')?['status']",
        "parameters('$authentication')",
        "parameters('x')",
        "equals(1, 1)",
        "equals(1)",
        "triggerOutputs()?['body/tzk_name']",
        "body('Decision')",
    ]
)


@given(
    st.one_of(
        st.text(max_size=30),
        st.lists(pieces, max_size=12).map("".join),
        whole_calls,
        st.tuples(whole_calls, whole_calls).map(lambda p: f"concat({p[0]}, {p[1]})"),
    )
)
@settings(max_examples=300, deadline=None)
def test_checker_and_runner_accept_the_same_expressions(text: str) -> None:
    for value in (text, "@" + text):
        doc = load_flow()
        compose(value)(doc)
        findings = run_check(json.dumps(doc).encode())
        refused = "flow-expression" in rules(findings)
        try:
            load_plan(inner(doc))
        except FlowError:
            event("refused")
            assert refused
        else:
            event("accepted")
            assert not refused


STATUSES = ["Succeeded", "Failed", "Skipped", "TimedOut"]
Graph = list[dict[int, list[str]]]


def ran_in_some_run(graph: Graph) -> set[int]:
    found: set[int] = set()
    for picks in itertools.product(
        ["Succeeded", "Failed", "TimedOut"], repeat=len(graph)
    ):
        status: list[str] = []
        for index, links in enumerate(graph):
            if all(status[dep] in wanted for dep, wanted in links.items()):
                status.append(picks[index])
                found.add(index)
            else:
                status.append("Skipped")
    return found


def never_run(folder: Path, graph: Graph) -> set[int]:
    doc = load_flow()
    for index, links in enumerate(graph):
        inner(doc)["actions"][f"extra{index}"] = {
            "type": "Compose",
            "inputs": 1,
            "runAfter": {f"extra{dep}": wanted for dep, wanted in links.items()},
        }
    found = set()
    for item in check_doc(folder, doc):
        assert item.rule == "flow-reachable"
        match = re.fullmatch(r"action extra(\d+) can never run", item.message)
        assert match is not None
        found.add(int(match.group(1)))
    return found


@st.composite
def graphs(draw: st.DrawFn, most: int) -> Graph:
    graph: Graph = []
    wanted = st.lists(st.sampled_from(STATUSES), min_size=1, max_size=3, unique=True)
    for index in range(draw(st.integers(1, 5))):
        targets = st.integers(0, index - 1) if index else st.nothing()
        size = min(index, most)
        graph.append(draw(st.dictionaries(targets, wanted, max_size=size)))
    return graph


@given(graphs(1))
@settings(max_examples=150, deadline=None)
def test_reachable_rule_is_exact_with_one_link_each(graph: Graph) -> None:
    with tempfile.TemporaryDirectory() as folder:
        found = never_run(Path(folder), graph)
    assert found == set(range(len(graph))) - ran_in_some_run(graph)


@given(graphs(3))
@settings(max_examples=150, deadline=None)
def test_reachable_rule_never_reports_a_step_that_can_run(graph: Graph) -> None:
    with tempfile.TemporaryDirectory() as folder:
        found = never_run(Path(folder), graph)
    assert not found & ran_in_some_run(graph)


def test_reachable_rule_misses_links_that_depend_on_each_other(
    tmp_path: Path,
) -> None:
    graph: Graph = [{}, {0: ["Succeeded"]}, {0: ["Failed"], 1: ["Succeeded"]}]
    assert 2 not in ran_in_some_run(graph)
    assert never_run(tmp_path, graph) == set()
