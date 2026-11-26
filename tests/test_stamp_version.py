import json
import re
import shutil
import tempfile
import tomllib
from pathlib import Path

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st
from tools.stamp_version import StampError, main, read_version, stale

import ledgerpower
from ledgerpower.files import WriteError, replace_file

ROOT = Path(__file__).resolve().parent.parent
SOLUTION = "solution/src/Other/Solution.xml"
MANIFEST = "component/AgingBuckets/ControlManifest.Input.xml"
PACKAGE = "component/package.json"
LOCK = "component/package-lock.json"
INIT = "src/ledgerpower/__init__.py"
STAMPED = [SOLUTION, MANIFEST, PACKAGE, LOCK, INIT]


def copy_repo(target: Path) -> Path:
    for name in ["VERSION", *STAMPED]:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, target / name)
    return target


def text(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8")


def test_the_shipped_files_carry_the_version() -> None:
    assert text(ROOT, "VERSION") == "0.1.0\n"
    assert stale(ROOT) == []
    assert ledgerpower.__version__ == "0.1.0"
    assert "<Version>0.1.0.0</Version>" in text(ROOT, SOLUTION)
    assert 'constructor="AgingBuckets" version="0.1.0"' in text(ROOT, MANIFEST)
    assert json.loads(text(ROOT, PACKAGE))["version"] == "0.1.0"
    lock = json.loads(text(ROOT, LOCK))
    assert lock["version"] == "0.1.0"
    assert lock["packages"][""]["version"] == "0.1.0"


def test_the_package_build_reads_the_stamped_file() -> None:
    data = tomllib.loads(text(ROOT, "pyproject.toml"))
    assert data["tool"]["hatch"]["version"]["path"] == INIT


def test_write_stamps_every_place_and_nothing_else(tmp_path: Path) -> None:
    root = copy_repo(tmp_path)
    (root / "VERSION").write_text("12.0.345\n", encoding="utf-8")
    assert stale(root) == sorted(STAMPED)
    assert main(["--write"], root) == 0
    assert stale(root) == []
    wanted = {
        SOLUTION: [("<Version>0.1.0.0<", "<Version>12.0.345.0<")],
        MANIFEST: [('version="0.1.0"', 'version="12.0.345"')],
        PACKAGE: [('"version": "0.1.0"', '"version": "12.0.345"')],
        LOCK: [('"version": "0.1.0"', '"version": "12.0.345"')],
        INIT: [('"0.1.0"', '"12.0.345"')],
    }
    for name, pairs in wanted.items():
        expected = text(ROOT, name)
        for old, new in pairs:
            count = 2 if name == LOCK else 1
            parts = expected.split(old)
            expected = new.join(parts[: count + 1]) + "".join(
                old + part for part in parts[count + 1 :]
            )
        assert text(root, name) == expected, name


@pytest.mark.parametrize("name", STAMPED)
def test_check_names_the_drifted_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    root = copy_repo(tmp_path)
    changed = text(root, name).replace("0.1.0", "0.1.9", 1)
    (root / name).write_text(changed, encoding="utf-8")
    assert main(["--check"], root) == 1
    assert capsys.readouterr().out == f"{name}: version differs from VERSION 0.1.0\n"
    assert text(root, name) == changed


def test_check_passes_and_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = copy_repo(tmp_path)
    assert main(["--check"], root) == 0
    assert capsys.readouterr().out == "version check ok: 0.1.0\n"


@pytest.mark.parametrize(
    "content",
    [
        "",
        "1.0\n",
        "1.0.0.0\n",
        "01.0.0\n",
        "1.0.00\n",
        "1.0.0\n\n",
        "1.0.0 \n",
        " 1.0.0\n",
        "v1.0.0\n",
        "10000.0.0\n",
        "1_0.0.0\n",
        "\uff11.0.0\n",
    ],
)
def test_a_bad_version_is_refused(tmp_path: Path, content: str) -> None:
    root = copy_repo(tmp_path)
    (root / "VERSION").write_text(content, encoding="utf-8")
    message = "VERSION must hold one version as number.number.number"
    with pytest.raises(StampError, match=f"^{re.escape(message)}$"):
        read_version(root)


def test_the_spec_names_the_range_of_a_number() -> None:
    spec = text(ROOT, "docs/spec.md")
    assert "three numbers, each 0 to 9999 with no leading zero" in spec


@pytest.mark.parametrize("content", ["9999.0.1\n", "0.0.0"])
def test_the_edges_of_a_version_are_accepted(tmp_path: Path, content: str) -> None:
    (tmp_path / "VERSION").write_text(content, encoding="utf-8")
    assert read_version(tmp_path) == content.strip()


@pytest.mark.parametrize("name", ["VERSION", *STAMPED])
def test_a_missing_or_linked_file_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    root = copy_repo(tmp_path)
    (root / name).unlink()
    assert main(["--check"], root) == 1
    assert capsys.readouterr().out == f"cannot read {name}\n"
    (root / name).symlink_to(ROOT / name)
    assert main(["--write"], root) == 1
    assert capsys.readouterr().out == f"cannot read {name}\n"


@pytest.mark.parametrize("name", STAMPED)
@pytest.mark.parametrize("times", [0, 2])
def test_a_version_place_must_appear_exactly_once(
    tmp_path: Path, name: str, times: int
) -> None:
    root = copy_repo(tmp_path)
    content = text(root, name)
    (root / name).write_text(content * times, encoding="utf-8")
    message = f"{name}: expected one version place, found {times}"
    with pytest.raises(StampError, match=f"^{re.escape(message)}$"):
        stale(root)


def test_a_file_that_is_not_text_is_a_clean_error(tmp_path: Path) -> None:
    root = copy_repo(tmp_path)
    (root / INIT).write_bytes(b"\xff")
    with pytest.raises(StampError, match=f"^{re.escape(INIT + ' is not UTF-8')}$"):
        stale(root)


@pytest.mark.parametrize("error", [WriteError("cannot write x"), KeyboardInterrupt()])
def test_a_failed_write_puts_the_first_files_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    root = copy_repo(tmp_path)
    (root / "VERSION").write_text("2.0.0\n", encoding="utf-8")
    before = {name: text(root, name) for name in STAMPED}
    calls: list[Path] = []

    def fail_on_third(path: Path, data: bytes) -> None:
        calls.append(path)
        if len(calls) == 3:
            raise error
        replace_file(path, data)

    monkeypatch.setattr("tools.stamp_version.replace_file", fail_on_third)
    if isinstance(error, KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt, match="^$"):
            main(["--write"], root)
    else:
        assert main(["--write"], root) == 1
    assert {name: text(root, name) for name in STAMPED} == before
    assert len(calls) == 5


@pytest.mark.parametrize("argv", [[], ["check"], ["--check", "--write"]])
def test_anything_but_one_known_flag_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    assert main(argv, ROOT) == 2
    assert capsys.readouterr().out == (
        "usage: python tools/stamp_version.py --check or --write\n"
    )


@settings(max_examples=150, deadline=None)
@given(
    st.sampled_from(["VERSION", *STAMPED]),
    st.binary(max_size=60)
    | st.sampled_from([b"<Version>", b'<control version="', b'  "version": "1"\n']),
    st.integers(0, 500),
)
def test_check_never_raises_on_random_or_cut_off_files(
    name: str, tail: bytes, cut: int
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = copy_repo(Path(folder))
        data = (root / name).read_bytes()
        (root / name).write_bytes(data[:cut] + tail)
        code = main(["--check"], root)
    event(str(code))
    assert code in (0, 1)


PART = st.integers(0, 9999)


@settings(max_examples=40, deadline=None)
@given(PART, PART, PART)
def test_any_version_survives_write_then_check(a: int, b: int, c: int) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = copy_repo(Path(folder))
        (root / "VERSION").write_text(f"{a}.{b}.{c}\n", encoding="utf-8")
        assert main(["--write"], root) == 0
        assert main(["--check"], root) == 0
        assert f"<Version>{a}.{b}.{c}.0</Version>" in text(root, SOLUTION)
