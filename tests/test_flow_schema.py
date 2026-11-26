import hashlib
import json
import os
import socket
import subprocess
import sys
from collections.abc import Callable
from typing import Any, NoReturn

import pytest

from ledgerpower.flowschema import MAX_VALUES, SCHEMAS, load_schema, schema_errors
from tests.flow_support import definition
from tests.solution_support import ROOT

VENDORED = SCHEMAS / "workflowdefinition-2016-06-01.json"
SHA256 = "9bec9b01fe411b616bfd56f287aed9d770ed4c9fc3db1fa7801f8901f1832737"


def test_vendored_schema_is_the_pinned_file() -> None:
    assert hashlib.sha256(VENDORED.read_bytes()).hexdigest() == SHA256
    readme = (SCHEMAS / "README.md").read_text(encoding="utf-8")
    assert SHA256 in readme


def test_vendored_license_is_the_mit_text() -> None:
    text = (SCHEMAS / "LICENSE-workflowdefinition.txt").read_text(encoding="utf-8")
    assert text.startswith("MIT License")
    assert "Copyright (c) 2026 Microsoft Corporation" in text
    assert "The above copyright notice and this permission notice" in text


def references(value: object) -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "$ref":
                found.append(item)
            found += references(item)
    elif isinstance(value, list):
        for item in value:
            found += references(item)
    return found


def test_every_schema_reference_stays_in_the_file() -> None:
    found = references(load_schema())
    assert len(found) > 50
    assert all(item.startswith("#/") for item in found)


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> NoReturn:
        raise AssertionError("network use")

    for name in ("connect", "connect_ex", "sendto", "sendmsg"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def test_shipped_flow_passes_the_schema_with_no_network(no_network: None) -> None:
    assert schema_errors(definition()) == []


def test_vendored_file_alone_refuses_the_shipped_flow() -> None:
    base = json.loads(VENDORED.read_text(encoding="utf-8"))
    kinds = base["properties"]["actions"]["additionalProperties"]["allOf"][1]
    names = kinds["properties"]["type"]["enum"]
    assert "ApiConnection" in names
    assert "OpenApiConnection" not in names
    assert "OpenApiConnectionWebhook" not in names


Change = Callable[[Any], object]
TRIGGER = "When_an_invoice_is_created"


def trigger(doc: Any) -> Any:
    return doc["triggers"][TRIGGER]


BROKEN: list[tuple[Change, str]] = [
    (lambda d: d.pop("contentVersion"), "(root) fails required"),
    (lambda d: d.update(contentVersion=1), "contentVersion fails type"),
    (lambda d: d.update(actions=[]), "actions fails type"),
    (
        lambda d: d["actions"]["Decision"].update(type="Nothing"),
        "actions/Decision",
    ),
    (
        lambda d: d["actions"]["Decision"].update(runAfter={"x": ["Done"]}),
        "actions/Decision/runAfter/x/0 fails enum",
    ),
    (
        lambda d: d["actions"]["Mark_pending"]["inputs"].pop("host"),
        "actions/Mark_pending",
    ),
    (
        lambda d: d["actions"]["Mark_pending"]["inputs"].update(extra=1),
        "actions/Mark_pending",
    ),
    (lambda d: trigger(d).update(type="Nothing"), f"triggers/{TRIGGER}"),
    (lambda d: trigger(d)["inputs"]["host"].pop("apiId"), f"triggers/{TRIGGER}"),
    (lambda d: d["parameters"]["$connections"].update(type="x"), "parameters/"),
]


@pytest.mark.parametrize(("change", "start"), BROKEN)
def test_schema_finds_a_broken_definition(
    change: Change, start: str, no_network: None
) -> None:
    doc = definition()
    change(doc)
    errors = schema_errors(doc)
    assert errors
    assert any(error.startswith(start) for error in errors), errors


def test_schema_errors_are_escaped_cut_and_capped() -> None:
    doc = definition()
    name = "\u202e" + "a" * 500
    doc["actions"] = {f"{name}{n}": {"type": 1} for n in range(40)}
    errors = schema_errors(doc)
    assert len(errors) == 20
    assert all(error.startswith("actions/\\u202eaaa") for error in errors)
    assert all(len(error) < 120 for error in errors)


SEEDED = """
import json
from ledgerpower.flowschema import schema_errors
from tests.flow_support import definition
doc = definition()
doc["actions"] = {f"a{n:02}": {"type": 1} for n in range(40)}
print(json.dumps(schema_errors(doc)))
"""


def test_reported_errors_do_not_depend_on_the_hash_seed() -> None:
    outputs = set()
    for seed in ("0", "1", "2", "3"):
        done = subprocess.run(
            [sys.executable, "-c", SEEDED],
            cwd=ROOT,
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        outputs.add(done.stdout)
    assert len(outputs) == 1
    errors = json.loads(outputs.pop())
    assert len(errors) == 20
    assert errors == sorted(errors)
    assert errors[0].startswith("actions/a00")


def test_schema_error_path_hides_a_literal() -> None:
    doc = definition()
    doc["actions"] = {"secret@host.invalid": {"type": 1}}
    errors = schema_errors(doc)
    assert errors
    assert all(error.startswith("actions/(hidden)") for error in errors)


def test_deep_value_is_an_error_not_a_crash() -> None:
    value: object = 1
    for _ in range(MAX_VALUES - 10):
        value = [value]
    assert schema_errors({"actions": value}) == [
        "(root) nests too deep for the schema check"
    ]


TOO_LARGE = ["(root) is too large for the schema check"]


def test_section_entry_limit() -> None:
    doc = definition()
    doc["actions"] = {f"a{n}": {} for n in range(1000)}
    errors = schema_errors(doc)
    assert len(errors) == 20
    assert errors != TOO_LARGE
    doc["actions"]["one_more"] = {}
    assert schema_errors(doc) == TOO_LARGE


def test_value_limit() -> None:
    assert schema_errors([0] * 99_999) == ["(root) fails type"]
    assert schema_errors([0] * 100_000) == TOO_LARGE
