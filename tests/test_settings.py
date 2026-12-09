import ast
import copy
import json
import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ledgerpower.settings import (
    SettingsError,
    build_settings,
    check_settings,
    check_settings_file,
    main,
)
from ledgerpower.solutioncheck import MAX_BYTES, Finding
from tests.solution_support import ROOT, SOURCE, copy_solution, edit

COMMITTED = ROOT / "solution" / "deployment-settings.json"
CUSTOM = "Other/Customizations.xml"
FOLDER = "environmentvariabledefinitions"
THRESHOLD = "tzk_approvalthresholdcents"
EMAIL = "tzk_approveremail"
APPROVALS = "tzk_ledgerpower_approvals"
DATAVERSE = "tzk_ledgerpower_dataverse"
API = "/providers/Microsoft.PowerApps/apis/"
VARS = "EnvironmentVariables"
REFS = "ConnectionReferences"
TOP = (
    "the top level needs exactly the keys EnvironmentVariables and ConnectionReferences"
)
EXPECTED: dict[str, Any] = {
    VARS: [
        {"SchemaName": THRESHOLD, "Value": ""},
        {"SchemaName": EMAIL, "Value": ""},
    ],
    REFS: [
        {
            "LogicalName": APPROVALS,
            "ConnectionId": "",
            "ConnectorId": API + "shared_approvals",
        },
        {
            "LogicalName": DATAVERSE,
            "ConnectionId": "",
            "ConnectorId": API + "shared_commondataserviceforapps",
        },
    ],
}


def good() -> dict[str, Any]:
    return copy.deepcopy(EXPECTED)


def found(value: Any, root: Path = SOURCE) -> list[tuple[str, str]]:
    return [(f.rule, f.message) for f in check_settings(value, root)]


def test_built_settings_are_the_hand_written_ones() -> None:
    assert build_settings(SOURCE) == EXPECTED


def test_committed_file_is_the_built_settings() -> None:
    text = COMMITTED.read_text(encoding="utf-8")
    assert text == json.dumps(build_settings(SOURCE), indent=2) + "\n"
    assert check_settings_file(COMMITTED, SOURCE) == []


def test_committed_file_has_no_connection_id_and_no_value() -> None:
    data = json.loads(COMMITTED.read_text(encoding="utf-8"))
    assert len(data[REFS]) == 2 and len(data[VARS]) == 2
    assert [r["ConnectionId"] for r in data[REFS]] == ["", ""]
    assert [v["Value"] for v in data[VARS]] == ["", ""]


def test_order_of_entries_does_not_matter() -> None:
    value = good()
    value[VARS].reverse()
    value[REFS].reverse()
    assert check_settings(value, SOURCE) == []


Change = Callable[[dict[str, Any]], object]
CASES: list[tuple[str, Change, list[tuple[str, str]]]] = [
    (
        "missing variable",
        lambda d: d[VARS].pop(0),
        [("settings-missing", f"variable {THRESHOLD} is not in the file")],
    ),
    (
        "missing reference",
        lambda d: d[REFS].pop(1),
        [("settings-missing", f"connection reference {DATAVERSE} is not in the file")],
    ),
    (
        "extra variable",
        lambda d: d[VARS].append({"SchemaName": "tzk_ghost", "Value": ""}),
        [("settings-extra", "variable tzk_ghost is not in the solution")],
    ),
    (
        "extra reference",
        lambda d: d[REFS].append(
            {"LogicalName": "tzk_ghost", "ConnectionId": "", "ConnectorId": "x"}
        ),
        [("settings-extra", "connection reference tzk_ghost is not in the solution")],
    ),
    (
        "variable name in other case",
        lambda d: d[VARS][1].update(SchemaName=EMAIL.upper()),
        [
            ("settings-extra", f"variable {EMAIL.upper()} is not in the solution"),
            ("settings-missing", f"variable {EMAIL} is not in the file"),
        ],
    ),
    (
        "repeated variable",
        lambda d: d[VARS].append(dict(d[VARS][0])),
        [("settings-repeat", f"variable {THRESHOLD} appears more than once")],
    ),
    (
        "repeated reference",
        lambda d: d[REFS].append(dict(d[REFS][0])),
        [
            (
                "settings-repeat",
                f"connection reference {APPROVALS} appears more than once",
            )
        ],
    ),
    (
        "connection id filled in",
        lambda d: d[REFS][0].update(ConnectionId="abc123"),
        [("settings-connection-id", f"{APPROVALS} has a connection id")],
    ),
    (
        "connection id of one space",
        lambda d: d[REFS][1].update(ConnectionId=" "),
        [("settings-connection-id", f"{DATAVERSE} has a connection id")],
    ),
    (
        "value filled in",
        lambda d: d[VARS][1].update(Value="someone"),
        [("settings-value", f"{EMAIL} has a value")],
    ),
    (
        "other connector",
        lambda d: d[REFS][0].update(ConnectorId=API + "shared_other"),
        [
            (
                "settings-connector",
                f"{APPROVALS} has another connector than the solution",
            )
        ],
    ),
    (
        "extra top key",
        lambda d: d.update(CopilotAgents=[]),
        [("settings-shape", TOP)],
    ),
    (
        "missing section",
        lambda d: d.pop(VARS),
        [
            ("settings-shape", TOP),
            ("settings-shape", "EnvironmentVariables is not a list"),
            ("settings-missing", f"variable {THRESHOLD} is not in the file"),
            ("settings-missing", f"variable {EMAIL} is not in the file"),
        ],
    ),
    (
        "section that is not a list",
        lambda d: d.update(ConnectionReferences={}),
        [
            ("settings-shape", "ConnectionReferences is not a list"),
            (
                "settings-missing",
                f"connection reference {APPROVALS} is not in the file",
            ),
            (
                "settings-missing",
                f"connection reference {DATAVERSE} is not in the file",
            ),
        ],
    ),
    (
        "entry that is not an object",
        lambda d: d[VARS].append(3),
        [("settings-shape", "entry 3 of EnvironmentVariables has a bad shape")],
    ),
    (
        "extra entry key",
        lambda d: d[VARS][0].update(DefaultValue="1"),
        [("settings-shape", "entry 1 of EnvironmentVariables has a bad shape")],
    ),
    (
        "missing entry key",
        lambda d: d[REFS][0].pop("ConnectionId"),
        [("settings-shape", "entry 1 of ConnectionReferences has a bad shape")],
    ),
    (
        "value that is null",
        lambda d: d[VARS][1].update(Value=None),
        [("settings-shape", "entry 2 of EnvironmentVariables has a bad shape")],
    ),
    (
        "name that is a number",
        lambda d: d[VARS][1].update(SchemaName=3),
        [
            ("settings-shape", "entry 2 of EnvironmentVariables has a bad shape"),
            ("settings-missing", f"variable {EMAIL} is not in the file"),
        ],
    ),
]


@pytest.mark.parametrize(
    ("change", "wanted"), [c[1:] for c in CASES], ids=[c[0] for c in CASES]
)
def test_each_rule_has_a_broken_case(
    change: Change, wanted: list[tuple[str, str]]
) -> None:
    value = good()
    change(value)
    assert found(value) == wanted


def test_rule_names_match_the_cases_and_the_spec() -> None:
    source = (ROOT / "src" / "ledgerpower" / "settings.py").read_text(encoding="utf-8")
    used = {
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.fullmatch(r"settings-[a-z-]+", node.value)
    }
    in_cases = {rule for case in CASES for rule, _ in case[2]}
    file_rules = {"settings-file", "settings-json", "settings-solution"}
    assert used == in_cases | file_rules
    spec = (ROOT / "docs" / "spec.md").read_text(encoding="utf-8")
    line = re.search(r"The settings rule names are (.*?)\. ", spec)
    assert line is not None
    assert set(re.findall(r"`([a-z-]+)`", line.group(1))) == used
    assert f"(once, no link, up to {MAX_BYTES} bytes, UTF-8 JSON" in spec


def test_findings_do_not_print_the_filled_in_texts() -> None:
    value = good()
    value[REFS][0]["ConnectionId"] = "private-connection"
    value[VARS][0]["Value"] = "private-value"
    text = " ".join(f.message for f in check_settings(value, SOURCE))
    assert "private" not in text
    assert len(check_settings(value, SOURCE)) == 2


def test_a_hostile_name_is_escaped_and_cut() -> None:
    value = good()
    value[VARS].append({"SchemaName": "\x1b\u202e" + "a" * 500, "Value": ""})
    message = check_settings(value, SOURCE)[0].message
    assert message.isascii() and message.isprintable()
    assert len(message) < 130


@pytest.mark.parametrize("value", [None, 3, "text", [], [1]])
def test_settings_that_are_not_an_object_are_a_finding(value: Any) -> None:
    assert check_settings(value, SOURCE) == [
        Finding("settings", "settings-shape", "the settings are not an object")
    ]


BROKEN = [
    (CUSTOM, b"<a>", "cannot read Other/Customizations.xml"),
    (CUSTOM, b"\xff\xfe", "cannot read Other/Customizations.xml"),
    (CUSTOM, b"<a />", "Other/Customizations.xml has another root element"),
    (
        f"{FOLDER}/{EMAIL}/environmentvariabledefinition.xml",
        b"<environmentvariabledefinition",
        f"cannot read {FOLDER}/{EMAIL}/environmentvariabledefinition.xml",
    ),
    (
        f"{FOLDER}/{EMAIL}/environmentvariabledefinition.xml",
        b'<other schemaname="tzk_approveremail" />',
        f"variable folder {EMAIL} has no matching definition",
    ),
    (
        f"{FOLDER}/{EMAIL}/environmentvariabledefinition.xml",
        b'<environmentvariabledefinition schemaname="tzk_other" />',
        f"variable folder {EMAIL} has no matching definition",
    ),
]


@pytest.mark.parametrize(("name", "data", "message"), BROKEN)
def test_a_broken_solution_file_is_a_finding_and_a_build_error(
    tmp_path: Path, name: str, data: bytes, message: str
) -> None:
    root = copy_solution(tmp_path / "src")
    (root / name).write_bytes(data)
    with pytest.raises(SettingsError, match=f"^{re.escape(message)}$"):
        build_settings(root)
    assert check_settings(good(), root) == [
        Finding("solution", "settings-solution", message)
    ]


REFERENCE = f'connectionreferencelogicalname="{APPROVALS}"'


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            REFERENCE,
            'connectionreferencelogicalname=" "',
            "a connection reference has no name or no connector",
        ),
        (
            f"<connectorid>{API}shared_approvals</connectorid>",
            "<connectorid> </connectorid>",
            "a connection reference has no name or no connector",
        ),
        (
            REFERENCE,
            f'connectionreferencelogicalname="{DATAVERSE.upper()}"',
            f"connection reference {DATAVERSE} repeats",
        ),
    ],
)
def test_a_bad_connection_reference_is_a_finding(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    root = copy_solution(tmp_path / "src")
    edit(root, CUSTOM, old, new)
    assert found(good(), root) == [("settings-solution", message)]


def test_a_stray_file_in_the_variable_folder_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    (root / FOLDER / "note.txt").write_text("x", encoding="utf-8")
    assert found(good(), root) == [
        ("settings-solution", f"{FOLDER}/note.txt is not a folder")
    ]


def test_a_finder_file_in_the_variable_folder_is_skipped(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    (root / FOLDER / ".DS_Store").write_bytes(b"x")
    assert found(good(), root) == []


def test_a_linked_finder_file_in_the_variable_folder_is_refused(
    tmp_path: Path,
) -> None:
    root = copy_solution(tmp_path / "src")
    (root / FOLDER / ".DS_Store").symlink_to(root / CUSTOM)
    assert found(good(), root) == [
        ("settings-solution", f"{FOLDER}/.DS_Store is not a folder")
    ]


def test_a_variable_folder_without_a_definition_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    (root / FOLDER / "tzk_empty").mkdir()
    name = f"{FOLDER}/tzk_empty/environmentvariabledefinition.xml"
    assert found(good(), root) == [("settings-solution", f"cannot read {name}")]


def test_a_variable_folder_that_is_a_link_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    (root / FOLDER / "tzk_linked").symlink_to(root / FOLDER / EMAIL)
    assert found(good(), root) == [
        ("settings-solution", f"{FOLDER}/tzk_linked is not a folder")
    ]


def test_no_variable_folder_means_no_variables(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    shutil.rmtree(root / FOLDER)
    assert build_settings(root)[VARS] == []
    assert found(good(), root) == [
        ("settings-extra", f"variable {THRESHOLD} is not in the solution"),
        ("settings-extra", f"variable {EMAIL} is not in the solution"),
    ]


def test_a_variable_folder_that_is_a_file_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "src")
    shutil.rmtree(root / FOLDER)
    (root / FOLDER).write_text("x", encoding="utf-8")
    assert found(good(), root) == [
        ("settings-solution", f"cannot read the folder {FOLDER}")
    ]


@pytest.mark.parametrize("name", [FOLDER, "Other"])
def test_a_linked_solution_folder_inside_is_refused(tmp_path: Path, name: str) -> None:
    root = copy_solution(tmp_path / "src")
    (root / name).rename(tmp_path / "moved")
    (root / name).symlink_to(tmp_path / "moved")
    assert found(good(), root) == [("settings-solution", f"{name} is a link")]


def test_a_missing_or_linked_solution_root_is_refused(tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(SOURCE)
    for root in (tmp_path / "none", link):
        assert found(good(), root) == [
            ("settings-solution", "solution folder not found or a link")
        ]


@pytest.mark.parametrize(
    ("name", "mode", "message"),
    [
        (FOLDER, 0, f"cannot read the folder {FOLDER}"),
        ("", 0, "the solution folder cannot be read"),
    ],
)
@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any folder")
def test_an_unreadable_folder_is_refused(
    tmp_path: Path, name: str, mode: int, message: str
) -> None:
    root = copy_solution(tmp_path / "src")
    (root / name).chmod(mode)
    try:
        assert found(good(), root) == [("settings-solution", message)]
    finally:
        (root / name).chmod(0o755)


@pytest.mark.parametrize(
    ("data", "rule", "message"),
    [
        (b"{", "settings-json", "the file is not well formed UTF-8 JSON"),
        (b"\xff", "settings-json", "the file is not well formed UTF-8 JSON"),
        (b'{"a": NaN}', "settings-json", "the file is not well formed UTF-8 JSON"),
        (b'{"a": 1, "a": 2}', "settings-json", "key a repeats"),
        (b"[]", "settings-shape", "the top level is not an object"),
    ],
)
def test_a_bad_settings_file_is_a_finding(
    tmp_path: Path, data: bytes, rule: str, message: str
) -> None:
    path = tmp_path / "s.json"
    path.write_bytes(data)
    assert check_settings_file(path, SOURCE) == [Finding("s.json", rule, message)]


def test_a_missing_linked_or_pipe_settings_file_is_a_finding(tmp_path: Path) -> None:
    link = tmp_path / "link.json"
    link.symlink_to(COMMITTED)
    pipe = tmp_path / "pipe.json"
    os.mkfifo(pipe)
    for path in (tmp_path / "none.json", link, pipe, tmp_path):
        assert [f.rule for f in check_settings_file(path, SOURCE)] == ["settings-file"]


def test_main_prints_ok_findings_and_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(COMMITTED), str(SOURCE)]) == 0
    assert capsys.readouterr().out == "settings check ok\n"
    value = good()
    value[VARS].pop()
    path = tmp_path / "s.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    assert main([str(path), str(SOURCE)]) == 1
    assert capsys.readouterr().out == (
        f"s.json: settings-missing: variable {EMAIL} is not in the file\n"
    )
    assert main([str(COMMITTED)]) == 2
    assert capsys.readouterr().out == (
        "usage: python -m ledgerpower.settings <settings file> <solution/src>\n"
    )
