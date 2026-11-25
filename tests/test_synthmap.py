import os
import re
import string
from datetime import date
from pathlib import Path

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from ledgerpower import synthmap
from ledgerpower.synthmap import (
    SynthError,
    check_id,
    parse_cents,
    parse_date,
    placeholder_user,
    read_rows,
)


def write(tmp_path: Path, text: str | bytes, name: str = "a.csv") -> Path:
    path = tmp_path / name
    if isinstance(text, str):
        path.write_text(text, encoding="utf-8", newline="")
    else:
        path.write_bytes(text)
    return path


def fails(path: Path, columns: tuple[str, ...], message: str) -> None:
    with pytest.raises(SynthError, match=f"^{re.escape(message)}$"):
        read_rows(path, columns)


def test_reads_rows_by_column_name(tmp_path: Path) -> None:
    path = write(tmp_path, 'id,note\n1,"a,b"\n2,\n')
    assert read_rows(path, ("id",)) == [
        {"id": "1", "note": "a,b"},
        {"id": "2", "note": ""},
    ]


def test_header_only_file_gives_no_rows(tmp_path: Path) -> None:
    assert read_rows(write(tmp_path, "id\n"), ("id",)) == []


def test_missing_file(tmp_path: Path) -> None:
    fails(tmp_path / "none.csv", ("id",), "none.csv: cannot open the file")


def test_link_is_refused(tmp_path: Path) -> None:
    real = write(tmp_path, "id\n1\n", "real.csv")
    (tmp_path / "link.csv").symlink_to(real)
    fails(tmp_path / "link.csv", ("id",), "link.csv: cannot open the file")


def test_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "dir.csv").mkdir()
    fails(tmp_path / "dir.csv", ("id",), "dir.csv: not a regular file")


def test_pipe_is_refused(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe.csv")
    fails(tmp_path / "pipe.csv", ("id",), "pipe.csv: not a regular file")


def test_size_limit_edge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(synthmap, "MAX_CSV_BYTES", 12)
    path = write(tmp_path, "id\n" + "1\n" * 4)
    assert len(path.read_bytes()) == 11
    assert len(read_rows(path, ("id",))) == 4
    path = write(tmp_path, "id\n" + "1\n" * 4 + "x")
    assert len(path.read_bytes()) == 12
    assert len(read_rows(path, ("id",))) == 5
    path = write(tmp_path, "id\n" + "1\n" * 4 + "xx")
    fails(path, ("id",), "a.csv: file is larger than 12 bytes")


def test_not_utf8(tmp_path: Path) -> None:
    fails(write(tmp_path, b"id\n\xff\n"), ("id",), "a.csv: file is not UTF-8 text")


def test_empty_file(tmp_path: Path) -> None:
    fails(write(tmp_path, ""), ("id",), "a.csv: the file has no header row")


def test_repeated_column(tmp_path: Path) -> None:
    fails(write(tmp_path, "id,id\n1,2\n"), ("id",), "a.csv: a column name repeats")


def test_missing_column(tmp_path: Path) -> None:
    fails(write(tmp_path, "id\n1\n"), ("id", "x"), "a.csv: column x is missing")


@pytest.mark.parametrize(("line", "cells"), [("1", 1), ("1,2,3", 3)])
def test_row_with_wrong_cell_count(tmp_path: Path, line: str, cells: int) -> None:
    path = write(tmp_path, f"id,x\n1,2\n{line}\n")
    fails(path, ("id",), f"a.csv: row 3 has {cells} cells")


def test_unterminated_quote(tmp_path: Path) -> None:
    fails(write(tmp_path, 'id\n"abc'), ("id",), "a.csv: CSV is not well formed")


def test_field_over_the_csv_limit(tmp_path: Path) -> None:
    path = write(tmp_path, 'id\n"' + "a" * 200_000 + '"\n')
    fails(path, ("id",), "a.csv: CSV is not well formed")


def test_hostile_file_name_is_escaped(tmp_path: Path) -> None:
    name = "bad\x1b[31m\u202e" + "x" * 200 + ".csv"
    shown = ("bad\\x1b[31m\\u202e" + "x" * 200)[:80]
    message = f"{shown}: cannot open the file"
    with pytest.raises(SynthError, match=f"^{re.escape(message)}$"):
        read_rows(tmp_path / name, ("id",))


@pytest.mark.parametrize(
    ("role", "user"),
    [
        ("AP_CLERK_1", "user-ap-clerk-1@example.invalid"),
        ("CONTROLLER_1", "user-controller-1@example.invalid"),
        ("A", "user-a@example.invalid"),
    ],
)
def test_placeholder_users_by_hand(role: str, user: str) -> None:
    assert placeholder_user(role) == user


def test_placeholder_role_length_edge() -> None:
    assert placeholder_user("A" * 64) == "user-" + "a" * 64 + "@example.invalid"
    with pytest.raises(
        SynthError,
        match=f"^{re.escape('role id ' + 'A' * 65 + ' is not a synthbiz role id')}$",
    ):
        placeholder_user("A" * 65)


@pytest.mark.parametrize(
    ("role", "shown"),
    [
        ("", ""),
        ("ap_clerk_1", "ap_clerk_1"),
        ("AP CLERK", "AP CLERK"),
        ("AP_CLERK_1\n", "AP_CLERK_1\\n"),
        ("1AP", "1AP"),
        ("AP-CLERK", "AP-CLERK"),
        ("\uff21P", "\\uff21P"),
    ],
)
def test_bad_roles(role: str, shown: str) -> None:
    message = f"role id {shown} is not a synthbiz role id"
    with pytest.raises(SynthError, match=f"^{re.escape(message)}$"):
        placeholder_user(role)


def test_bad_role_echo_is_escaped() -> None:
    message = "role id a\\x1b\\u202e is not a synthbiz role id"
    with pytest.raises(SynthError, match=f"^{re.escape(message)}$"):
        placeholder_user("a\x1b\u202e")


@settings(max_examples=80, deadline=None)
@given(st.text(max_size=200))
def test_random_text_gives_rows_or_a_clean_error(text: str) -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.csv"
        path.write_bytes(text.encode("utf-8", "surrogatepass")[:1000])
        try:
            rows = read_rows(path, ("id",))
        except SynthError as error:
            event("clean error")
            assert str(error).startswith("a.csv: ")
        else:
            event("rows")
            assert all("id" in r for r in rows)


def test_read_failure_in_the_middle_is_a_clean_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write(tmp_path, "id\n1\n")

    def fail(fd: int, size: int) -> bytes:
        raise OSError("boom")

    monkeypatch.setattr(os, "read", fail)
    fails(path, ("id",), "a.csv: cannot read the file")


def test_byte_order_mark_is_dropped(tmp_path: Path) -> None:
    path = write(tmp_path, b"\xef\xbb\xbfid,x\n1,2\n")
    assert read_rows(path, ("id",)) == [{"id": "1", "x": "2"}]


@pytest.mark.parametrize("tail", ["\n", "\n\n", "\r\n\r\n"])
def test_blank_lines_at_the_end_are_skipped(tmp_path: Path, tail: str) -> None:
    path = write(tmp_path, "id\n1\n2" + tail)
    assert read_rows(path, ("id",)) == [{"id": "1"}, {"id": "2"}]


def test_blank_line_before_a_row_is_an_error(tmp_path: Path) -> None:
    fails(write(tmp_path, "id\n1\n\n\n2\n"), ("id",), "a.csv: row 3 is blank")


def test_cells_and_header_are_stripped(tmp_path: Path) -> None:
    path = write(tmp_path, " id ,x\n AP_CLERK_1 ,\t2\n")
    assert read_rows(path, ("id",)) == [{"id": "AP_CLERK_1", "x": "2"}]


def test_dates_by_hand() -> None:
    assert parse_date("2025-01-02", "d") == date(2025, 1, 2)
    assert parse_date("0001-01-01", "d") == date(1, 1, 1)


@pytest.mark.parametrize(
    "text",
    [
        "20250102",
        "2025-W01-1",
        "2025-01-02T00:00",
        "2025-1-2",
        "2025-02-30",
        "\uff12025-01-02",
        " 2025-01-02",
        "",
    ],
)
def test_other_date_forms_are_refused(text: str) -> None:
    with pytest.raises(SynthError, match=f"^{re.escape('d is not a date')}$"):
        parse_date(text, "d")


@given(st.text(max_size=14))
def test_parse_cents_takes_only_ascii_digits_in_range(text: str) -> None:
    good = text != "" and all(c in "0123456789" for c in text) and len(text) <= 10
    if good and int(text) <= 2147483647:
        assert parse_cents(text, "x") == int(text)
    else:
        message = (
            "x is larger than 2147483647"
            if good
            else "x is not a whole number of cents"
        )
        with pytest.raises(SynthError, match=f"^{re.escape(message)}$"):
            parse_cents(text, "x")


@given(st.text(max_size=40))
def test_check_id_agrees_with_a_plain_rule(text: str) -> None:
    letters = string.ascii_letters + string.digits
    good = (
        0 < len(text) <= 32
        and text[0] in letters
        and all(c in letters + "_-" for c in text)
    )
    if good:
        assert check_id(text, "id") == text
    else:
        shown = text.encode("unicode_escape").decode("ascii")[:80]
        message = f"id {shown} is not a plain id"
        with pytest.raises(SynthError, match=f"^{re.escape(message)}$"):
            check_id(text, "id")
