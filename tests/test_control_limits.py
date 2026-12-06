import re
from pathlib import Path

from tools.build_demo import DISCLAIMER

from ledgerpower.flowsim import FUNCTIONS, ActionResult, run
from ledgerpower.solutioncheck import parse_xml
from tests.flow_support import WAIT, answer, definition, invoice, load_flow
from tests.solution_support import ROOT, SOURCE

ADR = "docs/adr/0004-flow-checker-and-model.md"
APPROVER = "Approver email (tzk_approveremail)"
PLACES = ["docs/local-limits.md", "docs/spec.md", ADR]
LIMITS = [
    "The approval is not a real control.",
    "create an invoice below the threshold and raise the amount later with no "
    "approval, set the status to Approved by hand with no approval row",
    "raise the amount while an approval is pending, or after it, and still leave "
    "the invoice Approved",
    "gets no new approval from this flow",
    "The condition reads only `tzk_amountcents`: `tzk_amount` is a separate column "
    "and nothing in these files keeps the two equal.",
    "The flow puts no amount column and no vendor column into the approval request.",
    "The approver role has write on `tzk_invoice` and create and write on "
    "`tzk_approval`, so a person with that role can set the status by hand and add "
    "or change approval rows. The rows are not proof of an approval.",
    "Text that a user types (`tzk_name`, `tzk_enteredby`) goes into the approval "
    "title and details, so a clerk could put misleading text or links in front of "
    "the approver (rendering not verified).",
    "The flow compares the responder only with `tzk_enteredby`, never with the "
    "approver address variable (`tzk_approveremail`), so an answer from another "
    "responder counts.",
]


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_every_limits_section_states_the_control_gaps() -> None:
    for name in PLACES:
        for sentence in LIMITS:
            assert sentence in read(name), (name, sentence)


def test_the_readme_limits_are_one_short_line_each() -> None:
    section = read("README.md").split("\n## Limits\n", 1)[1].split("\n## ", 1)[0]
    assert "(docs/local-limits.md)" in section
    assert "Limits in detail" in section
    assert "\n## Limits in detail\n" in read("docs/local-limits.md")
    lines = [x for x in section.splitlines() if x.startswith("- ")]
    starts = [
        "- Nothing here has been imported,",
        "- No connector was created,",
        "- The solution files were written by a script or by hand,",
        "- The flow never ran. The flow model and `to_mermaid`",
        "- The approval is not a real control:",
        "- The approval request shows no amount and no vendor,",
        "- The same-person rule compares text that a writer can change,",
        "- The Power Fx formulas ran on the open-source interpreter only,",
        "- The component was not tested inside an app host.",
        "- `make version` does not check the API version",
        "- The CLI was tried on one machine with one version.",
    ]
    assert len(lines) == len(starts) == 11
    for line, start in zip(lines, starts, strict=True):
        assert line.startswith(start), line
        assert len(line) <= 200, line
        assert line.count(" Check: ") == 1, line


def test_clerk_role_can_create_and_write_invoices() -> None:
    path = SOURCE / "Roles" / "Ledgerpower Clerk.xml"
    found = {p.get("name") for p in parse_xml(path.read_bytes()).iter("RolePrivilege")}
    assert {"prvCreatetzk_invoice", "prvWritetzk_invoice"} <= found


def test_approver_role_can_set_invoices_and_approval_rows() -> None:
    path = SOURCE / "Roles" / "Ledgerpower Approver.xml"
    found = {p.get("name") for p in parse_xml(path.read_bytes()).iter("RolePrivilege")}
    assert {
        "prvWritetzk_invoice",
        "prvCreatetzk_approval",
        "prvWritetzk_approval",
    } <= found


def test_title_and_details_hold_the_typed_columns() -> None:
    step = definition()["actions"][WAIT]["inputs"]["parameters"]
    title = step["WebhookApprovalCreationInput/title"]
    details = step["WebhookApprovalCreationInput/details"]
    assert "triggerOutputs()?['body/tzk_name']" in title
    assert "triggerOutputs()?['body/tzk_enteredby']" in details


def test_only_the_assigned_to_value_reads_the_approver_variable() -> None:
    actions = definition()["actions"]
    assert str(actions).count(APPROVER) == 1
    step = actions[WAIT]["inputs"]["parameters"]
    assert APPROVER in step["WebhookApprovalCreationInput/assignedTo"]


def test_model_counts_an_answer_from_another_responder() -> None:
    flow = definition()
    flow["parameters"][APPROVER]["defaultValue"] = "approver@example.invalid"
    reply = answer("Approve", "someone-else@example.invalid")
    trace = run(flow, invoice(), {WAIT: ActionResult("Succeeded", reply)})
    steps = {step.name: step for step in trace.steps}
    assert steps["Decision"].outputs == 512900000


def test_the_approver_variable_has_no_default_value() -> None:
    folder = SOURCE / "environmentvariabledefinitions"
    found = {}
    for name in ("tzk_approveremail", "tzk_approvalthresholdcents"):
        path = folder / name / "environmentvariabledefinition.xml"
        tags = [item.tag for item in parse_xml(path.read_bytes()).iter()]
        found[name] = [t for t in tags if t.lower() == "defaultvalue"]
    assert found == {
        "tzk_approveremail": [],
        "tzk_approvalthresholdcents": ["defaultvalue"],
    }


def test_every_status_text_names_the_diagram_function() -> None:
    status = read("docs/spec.md").split("\n")[2]
    assert status.startswith("Status:")
    assert "`to_mermaid`" in status
    for name in ("README.md", "CHANGELOG.md"):
        assert "`to_mermaid`" in read(name), name


def test_the_one_flow_starts_on_the_create_message() -> None:
    assert len(list((SOURCE / "Workflows").glob("*.json"))) == 1
    triggers = list(definition()["triggers"].values())
    assert triggers[0]["inputs"]["parameters"]["subscriptionRequest/message"] == 1


def test_the_flow_reads_cents_and_never_the_amount_column() -> None:
    condition = definition()["triggers"]["When_an_invoice_is_created"]["conditions"]
    assert re.findall(r"body/([a-z_]+)", str(condition)) == ["tzk_amountcents"]
    read_columns = set(re.findall(r"body/([a-z_]+)", str(load_flow())))
    assert "tzk_amount" not in read_columns


def test_the_approval_request_names_no_amount_and_no_vendor() -> None:
    step = definition()["actions"]["Wait_for_approval"]["inputs"]["parameters"]
    assert set(re.findall(r"body/([a-z_]+)", str(step))) == {
        "tzk_name",
        "tzk_enteredby",
    }


def test_every_copy_of_the_disclaimer_is_the_same_text() -> None:
    assert "assurance" in DISCLAIMER
    for name in ("README.md", "docs/spec.md", "demo/index.html", "demo/run.html"):
        assert DISCLAIMER in read(name), name
    found = []
    for path in sorted(ROOT.rglob("*")):
        inside = path.relative_to(ROOT)
        if inside.parts[0] not in ("README.md", "SECURITY.md", "docs", "demo", "src"):
            continue
        if path.suffix in (".md", ".html", ".py"):
            text = path.read_text(encoding="utf-8")
            short = text.count("Decision support only.")
            assert short == text.count(DISCLAIMER), str(inside)
            found += [str(inside)] * short
    pages = ["demo/index.html", "demo/run.html"]
    assert sorted(found) == ["README.md", *pages, "docs/spec.md"]


def test_adr_names_tests_that_exist() -> None:
    named = re.findall(r"`(test_model_[a-z_]+[a-z])`", read(ADR))
    assert len(named) == 3
    tests = Path(ROOT / "tests" / "test_flowsim.py").read_text(encoding="utf-8")
    for name in named:
        assert f"def {name}(" in tests


def test_spec_names_every_model_function() -> None:
    line = re.search(r"eleven expression functions: (.*?)\)\. ", read("docs/spec.md"))
    assert line is not None
    assert set(re.findall(r"`([A-Za-z]+)`", line.group(1))) == set(FUNCTIONS)
    assert len(FUNCTIONS) == 11
