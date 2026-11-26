import json
import random
import re
import shutil
import tempfile
from pathlib import Path

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from ledgerpower.flowcheck import check_workflows
from ledgerpower.mutate import COPIED, Copy, MutateError, Planted, copy_parts, plant
from ledgerpower.solutioncheck import finder_names
from tests.mutate_support import EXPECTED
from tests.solution_support import ROOT, copy_solution

RULES = [
    "broken-role-xml",
    "broken-flow-json",
    "column-without-prefix",
    "role-with-delete",
    "clerk-writes-approval",
    "reader-writes",
    "lookup-to-unknown-table",
    "money-limit-changed",
    "cascade-delete",
    "app-without-table",
    "dangling-run-after",
    "missing-connection-reference",
    "unknown-flow-column",
    "approval-without-failure-path",
    "literal-email-in-flow",
    "missing-variable-definition",
    "missing-x-ms-summary",
    "repeated-operation-id",
    "swagger-version-3",
    "setting-missing",
    "connection-id-filled",
    "setting-extra",
]
DOCUMENTED = [
    "primary-name-column-removed",
    "element-outside-the-schema",
]
ARTICLES = "https://learn.microsoft.com/troubleshoot/power-platform/dataverse/"


def files(root: Path) -> dict[str, bytes]:
    found = {}
    for item in COPIED:
        start = root / item
        for path in [start] if start.is_file() else sorted(start.rglob("*")):
            if path.is_file() and path.name != ".DS_Store":
                found[path.relative_to(root).as_posix()] = path.read_bytes()
    return found


def remove(planted: list[Planted]) -> None:
    shutil.rmtree(planted[0].folder.parent)


def changed(item: Planted) -> list[str]:
    before, after = files(ROOT), files(item.folder)
    names = set(before) | set(after)
    return sorted(n for n in names if before.get(n) != after.get(n))


def test_the_defects_are_the_listed_ones() -> None:
    planted = plant(ROOT, 42)
    try:
        assert [p.name for p in planted if p.group == "rule"] == RULES
        assert [p.name for p in planted if p.group == "documented"] == DOCUMENTED
        assert len(planted) == 24
    finally:
        remove(planted)


@pytest.mark.parametrize("seed", [0, 7, 42])
def test_each_copy_differs_from_the_source_in_its_one_file(seed: int) -> None:
    before = files(ROOT)
    planted = plant(ROOT, seed)
    try:
        assert len({p.folder for p in planted}) == len(RULES) + len(DOCUMENTED)
        for item in planted:
            assert changed(item) == [item.file], item.name
            assert not item.folder.is_relative_to(ROOT)
    finally:
        remove(planted)
    assert files(ROOT) == before


def test_every_defect_has_a_hand_written_change() -> None:
    assert list(EXPECTED) == RULES + DOCUMENTED


def test_each_defect_makes_exactly_the_written_change() -> None:
    planted = plant(ROOT, 42)
    try:
        assert planted
        for item in planted:
            file, old, new = EXPECTED[item.name]
            assert item.file == file, item.name
            before = (ROOT / file).read_bytes().decode("utf-8")
            target = item.folder / file
            if new is None:
                assert old == "" and not target.exists(), item.name
                continue
            assert before.count(old) == 1, item.name
            after = target.read_bytes().decode("utf-8")
            assert after == before.replace(old, new), item.name
    finally:
        remove(planted)


@pytest.mark.parametrize("flow_has_the_step", [True, False])
def test_an_edit_that_changes_nothing_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flow_has_the_step: bool
) -> None:
    root = copy_root(tmp_path / "root")
    flow = next((root / "solution" / "src" / "Workflows").glob("*.json"))
    value = json.loads(flow.read_text(encoding="utf-8"))
    actions = value["properties"]["definition"]["actions"]
    changed = 0
    for step in actions.values():
        after = step["runAfter"]
        if "Wait_for_approval" in after:
            changed += 1
            if flow_has_the_step:
                after["Wait_for_approval"] = ["Succeeded"]
            else:
                after["Mark_pending"] = after.pop("Wait_for_approval")
    assert changed > 0
    flow.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    message = "approval-without-failure-path: nothing to change in the folder"
    with pytest.raises(MutateError, match=f"^{re.escape(message)}$"):
        plant(root, 42)
    assert list(temp.iterdir()) == []


def test_a_text_edit_that_changes_nothing_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_bytes(b"abc")
    copy = Copy(tmp_path, random.Random(1))
    with pytest.raises(ValueError, match=f"^{re.escape('no change')}$"):
        copy.replace("a.txt", "b", lambda m: "b")
    assert (tmp_path / "a.txt").read_bytes() == b"abc"


def test_a_json_edit_that_changes_nothing_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "a.json").write_bytes(b'{"a":1}')
    copy = Copy(tmp_path, random.Random(1))
    with pytest.raises(ValueError, match=f"^{re.escape('no change')}$"):
        copy.edit_json("a.json", lambda data: "nothing")
    assert (tmp_path / "a.json").read_bytes() == b'{"a":1}'


def test_documented_defects_cite_an_article_and_expect_no_rule() -> None:
    planted = plant(ROOT, 42)
    try:
        assert [p.group for p in planted].count("documented") == len(DOCUMENTED)
        for item in planted:
            if item.group == "documented":
                assert item.source.startswith(ARTICLES), item.name
                assert item.expected == ""
            else:
                assert item.source == "" and item.expected, item.name
    finally:
        remove(planted)


def test_the_same_seed_plants_the_same_bytes() -> None:
    first, second = plant(ROOT, 5), plant(ROOT, 5)
    try:
        for a, b in zip(first, second, strict=True):
            assert files(a.folder) == files(b.folder), a.name
    finally:
        remove(first)
        remove(second)


def test_seeds_pick_different_targets() -> None:
    picked: set[tuple[str, str]] = set()
    for seed in range(8):
        planted = plant(ROOT, seed)
        picked |= {(p.name, p.description) for p in planted}
        remove(planted)
    names = [n for n, _ in picked]
    for name in ("column-without-prefix", "role-with-delete", "dangling-run-after"):
        assert names.count(name) > 1, name


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("connector", "cannot copy the folder to plant defects in"),
        (
            "solution/deployment-settings.json",
            "cannot copy the folder to plant defects in",
        ),
        ("solution/src/Roles", "broken-role-xml: nothing to change in the folder"),
    ],
)
def test_a_missing_part_is_a_clean_error_and_leaves_no_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, message: str
) -> None:
    root = copy_root(tmp_path / "root")
    target = root / name
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    with pytest.raises(MutateError, match=f"^{re.escape(message)}$"):
        plant(root, 1)
    assert list(temp.iterdir()) == []


def test_a_link_inside_the_folder_is_refused(tmp_path: Path) -> None:
    root = copy_root(tmp_path / "root")
    (root / "connector" / "link").symlink_to(root / "VERSION")
    message = "cannot copy the folder to plant defects in"
    with pytest.raises(MutateError, match=f"^{re.escape(message)}$"):
        plant(root, 1)


@pytest.mark.parametrize("name", ["solution", "solution/src/Roles"])
def test_a_linked_folder_inside_the_root_is_refused(tmp_path: Path, name: str) -> None:
    root = copy_root(tmp_path / "root")
    (root / name).rename(tmp_path / "moved")
    (root / name).symlink_to(tmp_path / "moved")
    message = "cannot copy the folder to plant defects in"
    with pytest.raises(MutateError, match=f"^{re.escape(message)}$"):
        plant(root, 1)


def test_no_temp_folder_is_a_clean_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "none"))
    message = "cannot make a temp folder to plant defects in"
    with pytest.raises(MutateError, match=f"^{re.escape(message)}$"):
        plant(ROOT, 1)


def copy_root(target: Path) -> Path:
    copy_solution(target / "solution" / "src")
    shutil.copy(
        ROOT / "solution" / "deployment-settings.json",
        target / "solution" / "deployment-settings.json",
    )
    shutil.copytree(ROOT / "connector", target / "connector", ignore=finder_names)
    return target


def test_finder_files_are_not_copied_or_picked(tmp_path: Path) -> None:
    root = copy_root(tmp_path / "root")
    for folder in (root / "solution" / "src").rglob("*"):
        if folder.is_dir():
            (folder / ".DS_Store").write_bytes(b"x")
    for seed in range(8):
        planted = plant(root, seed)
        try:
            assert not list(planted[0].folder.parent.rglob(".DS_Store"))
            assert not any("DS_Store" in p.description for p in planted)
        finally:
            remove(planted)


def test_a_folder_named_like_a_finder_file_is_copied(tmp_path: Path) -> None:
    root = copy_root(tmp_path / "root")
    inner = root / "solution" / "src" / "Workflows" / ".DS_Store"
    inner.mkdir()
    (inner / "kept.txt").write_bytes(b"x")
    copy_parts(root, tmp_path / "copy")
    copied = tmp_path / "copy" / "solution" / "src" / "Workflows" / ".DS_Store"
    assert (copied / "kept.txt").read_bytes() == b"x"
    assert [f.file for f in check_workflows(tmp_path / "copy" / "solution" / "src")]


@pytest.mark.parametrize("target", ["file", "folder", "nothing"])
def test_a_link_named_like_a_finder_file_is_refused(
    tmp_path: Path, target: str
) -> None:
    root = copy_root(tmp_path / "root")
    (tmp_path / "file").write_bytes(b"x")
    (tmp_path / "folder").mkdir()
    folder = root / "solution" / "src" / "Workflows"
    (folder / ".DS_Store").symlink_to(tmp_path / target)
    assert check_workflows(root / "solution" / "src")
    with pytest.raises(
        MutateError, match="^cannot copy the folder to plant defects in$"
    ):
        copy_parts(root, tmp_path / "copy")


@settings(max_examples=25, deadline=None)
@given(
    st.sampled_from(sorted(files(ROOT))),
    st.integers(0, 3000),
    st.binary(max_size=20),
)
def test_a_cut_off_source_gives_only_the_clean_error(
    name: str, cut: int, tail: bytes
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = copy_root(Path(folder))
        (root / name).write_bytes((root / name).read_bytes()[:cut] + tail)
        try:
            planted = plant(root, 3)
        except MutateError:
            event("refused")
        else:
            event("planted")
            remove(planted)
