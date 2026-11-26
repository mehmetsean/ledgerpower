import os
import re
import stat
from pathlib import Path

import pytest

from ledgerpower.files import WriteError, replace_file


def test_replaces_the_content_and_keeps_the_mode(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_bytes(b"old")
    path.chmod(0o640)
    replace_file(path, b"new")
    assert path.read_bytes() == b"new"
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert os.listdir(tmp_path) == ["a.txt"]


@pytest.mark.parametrize("kind", ["link", "folder", "pipe"])
def test_refuses_anything_but_a_regular_file(tmp_path: Path, kind: str) -> None:
    target = tmp_path / "target"
    target.write_bytes(b"keep")
    path = tmp_path / "a"
    if kind == "link":
        path.symlink_to(target)
    elif kind == "folder":
        path.mkdir()
    else:
        os.mkfifo(path)
    with pytest.raises(WriteError, match=f"^{re.escape('a is not a regular file')}$"):
        replace_file(path, b"new")
    assert target.read_bytes() == b"keep"


def test_a_missing_file_is_not_created(tmp_path: Path) -> None:
    path = tmp_path / "none"
    with pytest.raises(WriteError, match=f"^{re.escape('cannot write none')}$"):
        replace_file(path, b"new")
    assert os.listdir(tmp_path) == []


def test_refuses_a_file_in_a_linked_folder(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "a").write_bytes(b"keep")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    message = "the folder of a is a link"
    with pytest.raises(WriteError, match=f"^{re.escape(message)}$"):
        replace_file(tmp_path / "link" / "a", b"new")
    assert (tmp_path / "real" / "a").read_bytes() == b"keep"


@pytest.mark.parametrize("error", [OSError("full"), KeyboardInterrupt()])
def test_a_failed_move_leaves_the_old_file_and_no_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    path = tmp_path / "a.txt"
    path.write_bytes(b"old")

    def fail(source: str, target: str) -> None:
        raise error

    monkeypatch.setattr(os, "replace", fail)
    expected = WriteError if isinstance(error, OSError) else KeyboardInterrupt
    message = "cannot write a.txt" if isinstance(error, OSError) else ""
    with pytest.raises(expected, match=f"^{re.escape(message)}$"):
        replace_file(path, b"new")
    assert path.read_bytes() == b"old"
    assert os.listdir(tmp_path) == ["a.txt"]
