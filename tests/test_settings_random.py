import json
import tempfile
from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from ledgerpower.settings import check_settings, check_settings_file
from tests.solution_support import SOURCE, copy_solution
from tests.test_settings import (
    API,
    APPROVALS,
    CUSTOM,
    DATAVERSE,
    EMAIL,
    EXPECTED,
    FOLDER,
    REFS,
    THRESHOLD,
    VARS,
    good,
)

NAMES = [THRESHOLD, EMAIL, "tzk_ghost", EMAIL.upper()]
LINKS = [APPROVALS, DATAVERSE, "tzk_ghost"]
CONNECTORS = [API + "shared_approvals", API + "shared_commondataserviceforapps"]
VARIABLE_ENTRIES = st.lists(
    st.fixed_dictionaries(
        {"SchemaName": st.sampled_from(NAMES), "Value": st.sampled_from(["", "v"])}
    ),
    max_size=6,
)
REFERENCE_ENTRIES = st.lists(
    st.fixed_dictionaries(
        {
            "LogicalName": st.sampled_from(LINKS),
            "ConnectionId": st.sampled_from(["", "c"]),
            "ConnectorId": st.sampled_from(CONNECTORS),
        }
    ),
    max_size=6,
)


def naive(variables: list[dict[str, str]], links: list[dict[str, str]]) -> list[str]:
    wanted_links = dict(zip((APPROVALS, DATAVERSE), CONNECTORS, strict=True))
    rules = []
    for entries, key, known in (
        (variables, "SchemaName", [THRESHOLD, EMAIL]),
        (links, "LogicalName", list(wanted_links)),
    ):
        names = [e[key] for e in entries]
        for index, entry in enumerate(entries):
            name = entry[key]
            if any(n.lower() == name.lower() for n in names[:index]):
                rules.append("settings-repeat")
            if name not in known:
                rules.append("settings-extra")
            if entry.get("Value"):
                rules.append("settings-value")
            if entry.get("ConnectionId"):
                rules.append("settings-connection-id")
            if name in wanted_links and entry["ConnectorId"] != wanted_links[name]:
                rules.append("settings-connector")
        rules += ["settings-missing" for n in known if n not in names]
    return sorted(rules)


@settings(max_examples=300, deadline=None)
@given(VARIABLE_ENTRIES, REFERENCE_ENTRIES)
def test_rules_equal_a_plain_second_reading(
    variables: list[dict[str, str]], links: list[dict[str, str]]
) -> None:
    got = check_settings({VARS: variables, REFS: links}, SOURCE)
    assert sorted(f.rule for f in got) == naive(variables, links)


KEYS = st.sampled_from(
    [VARS, REFS, "SchemaName", "LogicalName", "Value", "ConnectionId", "ConnectorId"]
) | st.text(max_size=5)
VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=20),
    lambda c: st.lists(c, max_size=4) | st.dictionaries(KEYS, c, max_size=4),
    max_leaves=25,
)


@settings(max_examples=200, deadline=None)
@given(VALUES | st.fixed_dictionaries({VARS: VALUES, REFS: VALUES}))
def test_check_never_raises_on_random_values(value: Any) -> None:
    result = check_settings(value, SOURCE)
    assert result and all(f.rule.startswith("settings-") for f in result)


@settings(max_examples=150, deadline=None)
@given(
    st.binary(max_size=200)
    | st.integers(0, len(json.dumps(EXPECTED))).map(
        lambda n: json.dumps(EXPECTED)[:n].encode()
    )
)
def test_check_never_raises_on_random_or_cut_off_settings(data: bytes) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "s.json"
        path.write_bytes(data)
        result = check_settings_file(path, SOURCE)
    event(result[0].rule if result else "clean")
    assert result == [] if data == json.dumps(EXPECTED).encode() else result


SOLUTION_FILES = [
    CUSTOM,
    f"{FOLDER}/{EMAIL}/environmentvariabledefinition.xml",
    f"{FOLDER}/{THRESHOLD}/environmentvariabledefinition.xml",
]


@settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    st.sampled_from(SOLUTION_FILES),
    st.integers(0, 4000),
    st.binary(max_size=30) | st.sampled_from([b"<x/>", b"<!DOCTYPE a>", b""]),
)
def test_check_never_raises_on_cut_off_solution_xml(
    name: str, cut: int, tail: bytes
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = copy_solution(Path(folder) / "src")
        data = (root / name).read_bytes()
        (root / name).write_bytes(data[:cut] + tail)
        result = check_settings(good(), root)
    event(result[0].rule if result else "clean")
    if cut < len(data) - 40 and not tail:
        assert [f.rule for f in result] != []


@settings(max_examples=60, deadline=None)
@given(
    st.sampled_from(["", "Other", FOLDER, f"{FOLDER}/{EMAIL}", *SOLUTION_FILES]),
    st.sampled_from([0, 0o100, 0o200, 0o400, 0o500, 0o600, 0o700]),
)
def test_check_never_raises_with_random_file_modes(name: str, mode: int) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = copy_solution(Path(folder) / "src")
        target = root / name
        before = target.stat().st_mode
        target.chmod(mode)
        try:
            result = check_settings(good(), root)
        finally:
            target.chmod(before)
    assert all(f.rule.startswith("settings-") for f in result)
    assert SOURCE.is_dir()
