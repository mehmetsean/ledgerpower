import re
import shutil
import tempfile
from pathlib import Path

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from ledgerpower.mutate import COPIED, MutateError, Planted, plant
from tests.solution_support import ROOT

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
    "column-type-changed",
    "site-map-names-unknown-table",
]
ARTICLES = "https://learn.microsoft.com/troubleshoot/power-platform/dataverse/"


def files(root: Path) -> dict[str, bytes]:
    found = {}
    for item in COPIED:
        start = root / item
        for path in [start] if start.is_file() else sorted(start.rglob("*")):
            if path.is_file():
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
        assert len(planted) == 26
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


def copy_root(target: Path) -> Path:
    shutil.copytree(ROOT / "solution" / "src", target / "solution" / "src")
    shutil.copy(
        ROOT / "solution" / "deployment-settings.json",
        target / "solution" / "deployment-settings.json",
    )
    shutil.copytree(ROOT / "connector", target / "connector")
    return target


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
