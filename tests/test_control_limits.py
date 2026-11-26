import re
from pathlib import Path

from tools.build_demo import DISCLAIMER

from ledgerpower.flowsim import FUNCTIONS
from ledgerpower.solutioncheck import parse_xml
from tests.flow_support import definition, load_flow
from tests.solution_support import ROOT, SOURCE

ADR = "docs/adr/0004-flow-checker-and-model.md"
PLACES = ["README.md", "docs/spec.md", ADR]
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
]


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_every_limits_section_states_the_control_gaps() -> None:
    for name in PLACES:
        for sentence in LIMITS:
            assert sentence in read(name), (name, sentence)


def test_clerk_role_can_create_and_write_invoices() -> None:
    path = SOURCE / "Roles" / "Ledgerpower Clerk.xml"
    found = {p.get("name") for p in parse_xml(path.read_bytes()).iter("RolePrivilege")}
    assert {"prvCreatetzk_invoice", "prvWritetzk_invoice"} <= found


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
    for name in ("README.md", "docs/spec.md", "demo/index.html"):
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
    assert sorted(found) == ["README.md", "demo/index.html", "docs/spec.md"]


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
