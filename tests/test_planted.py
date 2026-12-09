import json
import os
import re
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

import pytest
from benchmarks import planted
from benchmarks.planted import (
    BenchError,
    Row,
    baseline,
    block,
    counts,
    headline,
    main,
    measure,
    pack_succeeds,
    results_block,
    well_formed,
)
from hypothesis import event, given
from hypothesis import strategies as st

from ledgerpower.mutate import DOCUMENTED_EDITS, RULE_EDITS, copy_parts
from ledgerpower.pac import PacError
from tests.solution_support import ROOT

DOC = "docs/benchmark.md"
BROKEN_ROLE = "broken-role-xml"


PIECES = ["<!-- results start -->\n", "<!-- results end -->\n", "row\n"]


def fake_pack(copy: Path) -> bool:
    return BROKEN_ROLE != copy.name


@pytest.fixture(scope="module")
def rows() -> list[Row]:
    return measure(ROOT, fake_pack)


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def copy_root(target: Path) -> Path:
    copy_parts(ROOT, target)
    for name in (DOC, "README.md"):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target / name)
    return target


def test_the_rule_group_is_found_for_the_expected_rule(rows: list[Row]) -> None:
    chosen = [r for r in rows if r.planted.group == "rule"]
    assert len(chosen) == 22
    for row in chosen:
        assert row.planted.expected in row.rules, row.planted.name


def test_the_documented_group_has_one_defect_the_rules_see(rows: list[Row]) -> None:
    found = {r.planted.name: r.rules for r in rows if r.planted.group == "documented"}
    assert found == {
        "primary-name-column-removed": ("flow-column", "primary-name"),
        "element-outside-the-schema": (),
    }


def test_the_baseline_sees_broken_files_without_a_pack(rows: list[Row]) -> None:
    found = {r.planted.name: r.baseline for r in rows if r.baseline}
    assert found == {
        BROKEN_ROLE: "found: not well formed, pack failed",
        "broken-flow-json": "found: not well formed",
    }
    assert counts(rows, "rule") == (22, 2, 22)
    assert counts(rows, "documented") == (2, 0, 1)


def test_the_headline_is_the_hand_written_sentence(rows: list[Row]) -> None:
    assert headline(rows) == (
        "Rule coverage, not import coverage: on 22 defects that we planted to "
        "match the rules, the validators found 22 and the baseline (well formed "
        "files plus a successful pack) found 2; its pack never reads connector/ "
        "or the settings file, where 6 of the 22 were planted. On 2 more defects "
        "taken from documented solution import errors, the validators found 1 and "
        "the baseline found 0."
    )


def test_the_headline_count_matches_the_changed_files(rows: list[Row]) -> None:
    files = [r.planted.file for r in rows if r.planted.group == "rule"]
    assert sum(f.startswith("connector/") for f in files) == 3
    assert files.count("solution/deployment-settings.json") == 3
    assert sum(f.startswith("solution/src/") for f in files) == 16


def test_the_pack_is_given_only_the_source_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def keep(args: Sequence[str], root: Path) -> str:
        calls.append(list(args))
        return ""

    monkeypatch.setattr(planted, "run_pac", keep)
    assert pack_succeeds(tmp_path)
    assert calls == [
        [
            "solution",
            "pack",
            "--zipfile",
            str(tmp_path / "packed.zip"),
            "--folder",
            str(tmp_path / "solution" / "src"),
            "--packagetype",
            "Unmanaged",
        ]
    ]


def test_the_committed_results_equal_a_run_with_the_same_pack_answers(
    rows: list[Row],
) -> None:
    assert planted.compare(ROOT, rows) == []
    assert headline(rows) in read("README.md")
    assert block(read(DOC), "results")[1] == results_block(rows)


def test_the_numbers_in_the_text_of_the_doc_are_the_code_numbers() -> None:
    text = read(DOC)
    prose = text.split("<!-- machine start -->")[0] + text.split("## Limits")[1]
    assert (len(RULE_EDITS), len(DOCUMENTED_EDITS)) == (22, 2)
    for phrase in (
        f"The seed ({planted.SEED}) picks",
        f"{len(RULE_EDITS)} defects that we wrote",
        f"{len(DOCUMENTED_EDITS)} changes that follow",
        f"{len(DOCUMENTED_EDITS)} errors whose cause",
        f"with at most {planted.WORKERS} workers",
        f"{len(RULE_EDITS) + len(DOCUMENTED_EDITS)} defects, one seed",
    ):
        assert phrase in prose, phrase


def test_the_machine_line_names_the_pinned_cli() -> None:
    tools = json.loads(read(".config/dotnet-tools.json"))["tools"]
    version = tools["microsoft.powerapps.cli.tool"]["version"]
    line = block(read(DOC), "machine")[1]
    assert line.startswith("Machine of the last write: ")
    assert line.endswith(f"Power Platform CLI {version}.\n")
    assert (
        "`make bench` does not check it, and `tests/test_planted.py` checks only "
        "that it names the pinned CLI version."
    ) in read(DOC)


def test_check_passes_on_a_copy_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = copy_root(tmp_path)
    before = (root / DOC).read_bytes()
    assert main(["--check"], root, fake_pack) == 0
    assert capsys.readouterr().out.endswith("benchmark check ok\n")
    assert (root / DOC).read_bytes() == before


@pytest.mark.parametrize(
    ("name", "old", "new", "line"),
    [
        (
            DOC,
            "| From a documented import error | 2 | 0 | 1 |",
            "| From a documented import error | 2 | 0 | 2 |",
            f"{DOC}: the results differ from this run",
        ),
        (
            "README.md",
            "the validators found 22",
            "the validators found 23",
            "README.md: the headline sentence differs from this run",
        ),
    ],
)
def test_check_fails_on_a_changed_number(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    old: str,
    new: str,
    line: str,
) -> None:
    root = copy_root(tmp_path)
    text = (root / name).read_text(encoding="utf-8")
    assert text.count(old) == 1
    (root / name).write_text(text.replace(old, new), encoding="utf-8")
    assert main(["--check"], root, fake_pack) == 1
    assert capsys.readouterr().out.endswith(line + "\n")


def test_write_restores_the_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = copy_root(tmp_path)
    head, _, tail = block(read(DOC), "results")
    (root / DOC).write_text(head + "old\n" + tail, encoding="utf-8")
    monkeypatch.setattr(planted, "machine_line", lambda: "Machine of the test.\n")
    assert main(["--write"], root, fake_pack) == 0
    text = (root / DOC).read_text(encoding="utf-8")
    assert block(text, "results")[1] == block(read(DOC), "results")[1]
    assert block(text, "machine")[1] == "Machine of the test.\n"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("none", "the results markers must appear once"),
        (
            "<!-- results start -->\n" * 2 + "<!-- results end -->\n",
            "the results markers must appear once",
        ),
        (
            "<!-- results end -->\n<!-- results start -->\n",
            "the results markers are out of order",
        ),
    ],
)
def test_bad_markers_are_a_clean_error(text: str, message: str) -> None:
    with pytest.raises(BenchError, match=f"^{re.escape(f'{DOC}: {message}')}$"):
        block(text, "results")


@given(st.lists(st.sampled_from(PIECES) | st.text(max_size=10), max_size=8))
def test_the_marker_reader_gives_only_the_clean_error(parts: list[str]) -> None:
    text = "".join(parts)
    try:
        head, inside, tail = block(text, "results")
    except BenchError:
        event("refused")
    else:
        event("read")
        assert head + inside + tail == text


@pytest.mark.parametrize("content", [b"{", b"[]", b"{}", b"\xff"])
def test_a_bad_tool_file_is_a_clean_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: bytes
) -> None:
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "dotnet-tools.json").write_bytes(content)
    monkeypatch.setattr(planted, "ROOT", tmp_path)
    wanted = (
        "cannot read .config/dotnet-tools.json"
        if content == b"\xff"
        else "cannot read the pinned CLI version"
    )
    with pytest.raises(BenchError, match=f"^{re.escape(wanted)}$"):
        planted.machine_line()


def test_a_missing_doc_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = copy_root(tmp_path)
    (root / DOC).unlink()
    assert main(["--check"], root, fake_pack) == 1
    assert capsys.readouterr().out == f"cannot read {DOC}\n"


@pytest.mark.parametrize("argv", [[], ["--run"], ["--check", "--write"]])
def test_anything_but_one_known_flag_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], argv: Sequence[str]
) -> None:
    assert main(argv) == 2
    assert capsys.readouterr().out == (
        "usage: python -m benchmarks.planted --check or --write\n"
    )


def test_a_baseline_that_fails_on_the_clean_copy_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    message = "the baseline fails on the clean solution"
    with pytest.raises(BenchError, match=f"^{re.escape(message)}$"):
        measure(ROOT, lambda copy: False)
    assert list(tmp_path.iterdir()) == []


def test_a_finding_on_the_clean_copy_stops_the_run(tmp_path: Path) -> None:
    root = copy_root(tmp_path)
    path = root / "solution" / "deployment-settings.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    value["ConnectionReferences"][0]["ConnectionId"] = "x"
    path.write_text(json.dumps(value), encoding="utf-8")
    message = (
        "the clean solution has findings, first settings-connection-id in "
        "deployment-settings.json"
    )
    with pytest.raises(BenchError, match=f"^{re.escape(message)}$"):
        measure(root, fake_pack)


def test_the_baseline_names_each_way(tmp_path: Path) -> None:
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "b.xml").write_text("<a />", encoding="utf-8")
    assert well_formed(tmp_path)
    assert baseline(tmp_path, lambda c: True) == ""
    assert baseline(tmp_path, lambda c: False) == "found: pack failed"
    (tmp_path / "b.xml").write_text("<a>", encoding="utf-8")
    assert baseline(tmp_path, lambda c: True) == "found: not well formed"


@pytest.mark.parametrize(
    ("error", "wanted"),
    [
        ("command failed with exit code 1: no", False),
        ("command timed out after 300 s", None),
        ("command could not start: no", None),
    ],
)
def test_only_a_refused_pack_counts_as_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: str, wanted: bool | None
) -> None:
    def fail(args: Sequence[str], root: Path) -> str:
        raise PacError(error)

    monkeypatch.setattr(planted, "run_pac", fail)
    if wanted is None:
        message = f"the pack did not run: {error}"
        with pytest.raises(BenchError, match=f"^{re.escape(message)}$"):
            pack_succeeds(tmp_path)
    else:
        assert pack_succeeds(tmp_path) is wanted


def test_a_pack_that_ends_well_counts_as_packed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(planted, "run_pac", lambda args, root: "")
    assert pack_succeeds(tmp_path)


def test_the_machine_line_is_built_from_the_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(planted, "run_command", lambda args, cwd: "11.0.100\n")
    line = planted.machine_line()
    assert ".NET SDK 11.0.100, Power Platform CLI 2.16.1." in line


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("deep.json", b"[" * 100_000),
        ("latin.json", b'"\xff"'),
        ("wide.json", "{}".encode("utf-16")),
    ],
)
def test_json_that_cannot_be_read_is_not_well_formed(
    tmp_path: Path, name: str, data: bytes
) -> None:
    (tmp_path / name).write_bytes(data)
    assert not well_formed(tmp_path)


def test_a_recursion_error_means_not_well_formed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.json").write_bytes(b"{}")

    def fail(text: str) -> None:
        raise RecursionError

    monkeypatch.setattr(json, "loads", fail)
    assert not well_formed(tmp_path)


@pytest.mark.parametrize("suffix", [".json", ".xml"])
@pytest.mark.parametrize("kind", ["folder", "locked", "link", "pipe"])
def test_a_file_that_cannot_be_read_is_a_clean_error(
    tmp_path: Path, suffix: str, kind: str
) -> None:
    if kind == "locked" and os.geteuid() == 0:
        pytest.skip("root can read any file")
    path = tmp_path / f"a{suffix}"
    if kind == "folder":
        path.mkdir()
    elif kind == "locked":
        path.write_bytes(b"{}")
        path.chmod(0)
    elif kind == "link":
        path.symlink_to(ROOT / "global.json")
    else:
        os.mkfifo(path)
    message = f"cannot read a{suffix}"
    with pytest.raises(BenchError, match=f"^{re.escape(message)}$"):
        well_formed(tmp_path)


@pytest.mark.parametrize("name", ["connector/a.json", "connector/a.xml"])
def test_a_folder_with_a_file_suffix_ends_the_run_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    root = copy_root(tmp_path)
    (root / name).mkdir()
    assert main(["--check"], root, fake_pack) == 1
    assert capsys.readouterr().out == f"cannot read {name}\n"
