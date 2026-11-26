import csv
import os
import re
import tempfile
from datetime import date
from pathlib import Path

import pytest
from tools.build_demo import (
    AS_OF,
    DEFAULT_OUT,
    build_page,
    format_cents,
    main,
    open_rows,
    section,
    write_page,
)

from ledgerpower.aging import Bucket
from ledgerpower.money import MAX_CENTS
from ledgerpower.synthmap import SynthError


def exact(message: str) -> str:
    return f"^{re.escape(message)}$"


INVOICES = "invoice_id,invoice_date,due_date,amount_cents\n"
PAYMENTS = "invoice_id,payment_date,amount_cents\n"


def folder(tmp_path: Path, invoices: str, payments: str, amount: str = "1") -> Path:
    data = tmp_path / "d"
    data.mkdir()
    (data / "ap_invoices.csv").write_text(INVOICES + invoices, encoding="utf-8")
    rows = "".join(f"{line},{amount}\n" for line in payments.splitlines())
    (data / "ap_payments.csv").write_text(PAYMENTS + rows, encoding="utf-8")
    return data


@pytest.mark.parametrize(
    ("cents", "text"),
    [
        (0, "0.00"),
        (5, "0.05"),
        (100, "1.00"),
        (123_456, "1,234.56"),
        (123_456_789_012, "1,234,567,890.12"),
        (-250, "-2.50"),
    ],
)
def test_format_cents_by_hand(cents: int, text: str) -> None:
    assert format_cents(cents) == text


def test_open_rule_by_hand(tmp_path: Path) -> None:
    data = folder(
        tmp_path,
        "A,2025-01-01,2025-02-01,100\n"
        "B,2025-01-02,2025-02-02,200\n"
        "C,2025-01-03,2025-02-03,400\n"
        "D,2025-03-01,2025-04-01,800\n"
        "E,2025-01-04,2025-02-04,1600\n",
        "A,2025-01-31\nB,2025-02-01\nC,2025-02-02\n",
    )
    rows = open_rows(data, date(2025, 2, 1))
    assert sorted(rows) == [
        (date(2025, 2, 3), 400),
        (date(2025, 2, 4), 1600),
    ]


def test_open_rule_paid_on_the_day_is_closed_and_later_is_open(tmp_path: Path) -> None:
    data = folder(tmp_path, "A,2025-01-01,2025-02-01,100\n", "A,2025-02-01\n")
    assert open_rows(data, date(2025, 1, 31)) == [(date(2025, 2, 1), 100)]
    assert open_rows(data, date(2025, 2, 1)) == []


def test_invoice_dated_after_the_day_is_not_open(tmp_path: Path) -> None:
    data = folder(tmp_path, "A,2025-02-02,2025-03-01,100\n", "")
    assert open_rows(data, date(2025, 2, 1)) == []
    assert open_rows(data, date(2025, 2, 2)) == [(date(2025, 3, 1), 100)]


@pytest.mark.parametrize(
    ("invoices", "payments", "message"),
    [
        ("A,2025-13-01,2025-02-01,1\n", "", "invoice_date is not a date"),
        ("A,2025-01-01,nope,1\n", "", "due_date is not a date"),
        ("A,2025-01-01,20250201,1\n", "", "due_date is not a date"),
        (
            "A,2025-01-01,2025-02-01,-5\n",
            "",
            "amount_cents is not a whole number of cents",
        ),
        (
            "A,2025-01-01,2025-02-01,1.5\n",
            "",
            "amount_cents is not a whole number of cents",
        ),
        (
            "A,2025-01-01,2025-02-01,\uff11\n",
            "",
            "amount_cents is not a whole number of cents",
        ),
        (
            "A,2025-01-01,2025-02-01," + "1" * 13 + "\n",
            "",
            "amount_cents is not a whole number of cents",
        ),
        ("A,2025-01-01,2025-02-01,1\n", "A,xx\n", "payment_date is not a date"),
    ],
)
def test_bad_values_are_clean_errors(
    tmp_path: Path, invoices: str, payments: str, message: str
) -> None:
    data = folder(tmp_path, invoices, payments)
    with pytest.raises(SynthError, match=exact(message)):
        open_rows(data, date(2025, 12, 31))


@pytest.mark.parametrize(
    ("invoices", "payments", "amount", "message"),
    [
        (
            "A,2025-01-01,2025-02-01,1\n",
            ",2025-01-02\n",
            "1",
            "payment row 1: invoice_id is empty",
        ),
        (
            "A,2025-01-01,2025-02-01,1\n",
            "A,2025-01-02\n",
            "-5",
            "payment amount_cents is not a whole number of cents",
        ),
        (
            "A,2025-01-01,2025-02-01,1\n",
            "A,2025-01-02\n",
            "",
            "payment amount_cents is not a whole number of cents",
        ),
        (
            "A,2025-01-01,2025-02-01,1\n",
            "A,2026-01-02\n",
            "-5",
            "payment amount_cents is not a whole number of cents",
        ),
        (
            ",2025-01-01,2025-02-01,1\n",
            "",
            "1",
            "invoice row 1: invoice_id is empty",
        ),
    ],
)
def test_blank_ids_and_bad_payment_amounts_are_refused(
    tmp_path: Path, invoices: str, payments: str, amount: str, message: str
) -> None:
    data = folder(tmp_path, invoices, payments, amount)
    with pytest.raises(SynthError, match=exact(message)):
        open_rows(data, date(2025, 12, 31))


@pytest.mark.parametrize("second", ["A", "a"])
def test_repeated_invoice_id_is_refused(tmp_path: Path, second: str) -> None:
    rows = f"A,2025-01-01,2025-02-01,1\n{second},2025-01-01,2025-02-01,1\n"
    data = folder(tmp_path, rows, "")
    with pytest.raises(SynthError, match=exact(f"invoice id {second} repeats")):
        open_rows(data, date(2025, 12, 31))


def test_payment_matches_an_invoice_id_in_another_case(tmp_path: Path) -> None:
    data = folder(tmp_path, "A,2025-01-01,2025-02-01,1\n", "a,2025-01-02\n")
    assert open_rows(data, date(2025, 12, 31)) == []


def test_payment_file_without_amounts_is_refused(tmp_path: Path) -> None:
    data = folder(tmp_path, "A,2025-01-01,2025-02-01,1\n", "")
    (data / "ap_payments.csv").write_text("invoice_id,payment_date\n", encoding="utf-8")
    message = "ap_payments.csv: column amount_cents is missing"
    with pytest.raises(SynthError, match=exact(message)):
        open_rows(data, date(2025, 12, 31))


def test_cents_stop_at_the_column_maximum(tmp_path: Path) -> None:
    (tmp_path / "b").mkdir()
    (tmp_path / "c").mkdir()
    data = folder(tmp_path, f"A,2025-01-01,2025-02-01,{MAX_CENTS}\n", "")
    assert open_rows(data, date(2025, 1, 2)) == [(date(2025, 2, 1), 2147483647)]
    data = folder(tmp_path / "b", f"A,2025-01-01,2025-02-01,{MAX_CENTS + 1}\n", "")
    with pytest.raises(
        SynthError, match=exact("amount_cents is larger than 2147483647")
    ):
        open_rows(data, date(2025, 1, 2))
    data = folder(tmp_path / "c", "A,2025-01-01,2025-02-01,99999999999\n", "")
    with pytest.raises(
        SynthError, match=exact("amount_cents is not a whole number of cents")
    ):
        open_rows(data, date(2025, 1, 2))


def test_section_by_hand() -> None:
    buckets = [
        Bucket("current", "Not yet due", 2, 20_000),
        Bucket("d1_30", "1 to 30 days late", 1, 5_000),
        Bucket("d31_60", "31 to 60 days late", 0, 0),
        Bucket("d61_90", "61 to 90 days late", 0, 0),
        Bucket("d91_plus", "Over 90 days late", 1, 2_550),
    ]
    text = section(date(2025, 3, 31), buckets)
    assert "<h2>As of 2025-03-31</h2>" in text
    assert "<caption>4 open invoices by age</caption>" in text
    assert (
        '<tr><th scope="row">1 to 30 days late</th><td class="num">1</td>'
        '<td class="num">50.00<span class="bar" style="width:25%" '
        'aria-hidden="true"></span></td></tr>'
    ) in text
    assert 'style="width:100%"' in text
    assert 'style="width:12%"' in text


def test_section_with_no_invoices_has_no_bars() -> None:
    empty = [Bucket(k, k, 0, 0) for k in ("a", "b", "c", "d", "e")]
    text = section(date(2025, 3, 31), empty)
    assert "<caption>0 open invoices by age</caption>" in text
    assert text.count('style="width:0%"') == 5


def test_page_has_the_structure_a_reader_needs(synth_dir: Path) -> None:
    page = build_page(synth_dir)
    assert page.startswith("<!DOCTYPE html>\n")
    assert '<html lang="en">' in page
    assert (
        '<meta name="viewport" content="width=device-width, initial-scale=1">' in page
    )
    assert page.count("<h1>") == 1
    assert page.count("<table>") == len(AS_OF) == 4
    assert page.count("<caption>") == 4
    assert page.count('<th scope="col"') == 12
    assert page.count('<th scope="row"') == 20
    assert "synthetic" in page.lower()
    assert "Decision support only." in page
    assert "All rights reserved." in page


def test_page_loads_nothing_and_runs_nothing(synth_dir: Path) -> None:
    page = build_page(synth_dir)
    for word in (
        "<script",
        "<link",
        "<img",
        "<iframe",
        "src=",
        "href=",
        "@import",
        "url(",
    ):
        assert word not in page
    urls = re.findall(r"https?://[^\s<]+", page)
    assert urls == ["https://www.linkedin.com/in/mstuzunkan"]


def page_counts(page: str) -> list[list[int]]:
    result = []
    for block in page.split("<section>")[1:]:
        counts = re.findall(r'<td class="num">(\d+)</td>', block)
        assert len(counts) == 5
        result.append([int(c) for c in counts])
    return result


def naive_counts(data: Path, as_of: date) -> list[int]:
    with open(data / "ap_payments.csv", encoding="utf-8", newline="") as handle:
        paid = {
            r["invoice_id"]
            for r in csv.DictReader(handle)
            if date.fromisoformat(r["payment_date"]) <= as_of
        }
    counts = [0, 0, 0, 0, 0]
    with open(data / "ap_invoices.csv", encoding="utf-8", newline="") as handle:
        for r in csv.DictReader(handle):
            if date.fromisoformat(r["invoice_date"]) > as_of or r["invoice_id"] in paid:
                continue
            late = (as_of - date.fromisoformat(r["due_date"])).days
            counts[
                0
                if late <= 0
                else 1
                if late <= 30
                else 2
                if late <= 60
                else 3
                if late <= 90
                else 4
            ] += 1
    return counts


def test_page_counts_match_a_plain_loop_over_the_files(synth_dir: Path) -> None:
    page = build_page(synth_dir)
    got = page_counts(page)
    want = [naive_counts(synth_dir, d) for d in AS_OF]
    assert got == want
    assert all(sum(c) > 0 for c in got)
    assert any(sum(c[1:]) > 0 for c in got)


def test_committed_page_equals_a_fresh_run(synth_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "index.html"
    assert main(["--data", str(synth_dir), "--out", str(out)]) == 0
    assert out.read_bytes() == DEFAULT_OUT.read_bytes()


def test_default_run_generates_its_own_data(tmp_path: Path) -> None:
    from tests.conftest import need_synthbiz

    need_synthbiz()
    out = tmp_path / "index.html"
    assert main(["--out", str(out)]) == 0
    assert out.read_bytes() == DEFAULT_OUT.read_bytes()


def test_write_replaces_a_file_and_leaves_no_temp_file(tmp_path: Path) -> None:
    out = tmp_path / "a.html"
    out.write_text("old", encoding="utf-8")
    write_page("new", out)
    assert out.read_text(encoding="utf-8") == "new"
    assert [p.name for p in tmp_path.iterdir()] == ["a.html"]


def test_write_makes_a_missing_folder(tmp_path: Path) -> None:
    write_page("x", tmp_path / "sub" / "a.html")
    assert (tmp_path / "sub" / "a.html").read_text(encoding="utf-8") == "x"


def test_write_refuses_links_and_folders(tmp_path: Path) -> None:
    target = tmp_path / "t.html"
    target.write_text("keep", encoding="utf-8")
    (tmp_path / "link.html").symlink_to(target)
    with pytest.raises(
        SynthError, match=exact("link.html: link or not a regular file")
    ):
        write_page("x", tmp_path / "link.html")
    (tmp_path / "dir.html").mkdir()
    with pytest.raises(SynthError, match=exact("dir.html: link or not a regular file")):
        write_page("x", tmp_path / "dir.html")
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "linked").symlink_to(real)
    with pytest.raises(SynthError, match=exact("a.html: link or not a regular file")):
        write_page("x", tmp_path / "linked" / "a.html")
    assert target.read_text(encoding="utf-8") == "keep"
    assert list(real.iterdir()) == []


def test_failed_move_keeps_the_old_file_and_leaves_no_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "a.html"
    out.write_text("old", encoding="utf-8")

    def refuse(*args: object, **kwargs: object) -> None:
        raise OSError("no")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(SynthError, match=exact("a.html: cannot write the file")):
        write_page("new", out)
    assert out.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["a.html"]


def test_unwritable_folder_is_a_clean_error(tmp_path: Path) -> None:
    (tmp_path / "ro").mkdir()
    (tmp_path / "ro").chmod(0o500)
    try:
        if os.access(tmp_path / "ro", os.W_OK):
            pytest.skip("folder permissions are not enforced")
        with pytest.raises(SynthError, match=exact("a.html: cannot create the file")):
            write_page("x", tmp_path / "ro" / "a.html")
    finally:
        (tmp_path / "ro").chmod(0o700)


def test_main_reports_a_missing_data_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(["--data", str(tmp_path / "none"), "--out", str(tmp_path / "a.html")]) == 1
    )
    assert capsys.readouterr().out == "Error: ap_invoices.csv: cannot open the file\n"
    assert not (tmp_path / "a.html").exists()


def test_partial_and_repeated_payments_close_an_invoice(tmp_path: Path) -> None:
    data = tmp_path / "d"
    data.mkdir()
    (data / "ap_invoices.csv").write_text(
        INVOICES + "A,2025-01-01,2025-02-01,1000\nB,2025-01-01,2025-02-01,2000\n",
        encoding="utf-8",
    )
    (data / "ap_payments.csv").write_text(
        "invoice_id,payment_date,amount_cents\nA,2025-01-10,1\nB,2025-01-11,500\nB,2025-01-12,500\n",
        encoding="utf-8",
    )
    assert open_rows(data, date(2025, 1, 31)) == []


def test_page_says_that_partial_payments_are_not_modeled(synth_dir: Path) -> None:
    page = build_page(synth_dir)
    rule = (
        "An invoice counts as open on a date when it is dated on or before that date "
        "and has no payment dated on or before it. "
        "A payment closes the invoice whatever its amount"
    )
    assert rule in page
    assert "has any payment" not in page
    assert "partial and repeated payments are not modeled" in page


def test_page_names_the_data_tag_that_data_md_pins(synth_dir: Path) -> None:
    from tools.build_demo import SYNTH_MONTHS, SYNTH_SEED, SYNTH_TAG

    data_md = (DEFAULT_OUT.parent.parent / "DATA.md").read_text(encoding="utf-8")
    assert f"tag {SYNTH_TAG}," in data_md
    assert f"--seed {SYNTH_SEED} --months {SYNTH_MONTHS}" in data_md
    assert (
        f"synthbiz {SYNTH_TAG} (seed {SYNTH_SEED}, {SYNTH_MONTHS} months"
        in build_page(synth_dir)
    )


def test_golden_totals_for_seed_42_on_30_june(synth_dir: Path) -> None:
    rows = open_rows(synth_dir, date(2025, 6, 30))
    from ledgerpower.aging import build_buckets

    got = [(b.count, b.total_cents) for b in build_buckets(rows, date(2025, 6, 30))]
    assert got == [(20, 6_158_164), (1, 75_776), (1, 386_607), (0, 0), (1, 414_775)]


def test_no_temp_folder_is_a_clean_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pytest.importorskip("synthbiz")
    out = tmp_path / "page.html"
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "none"))
    assert main(["--out", str(out)]) == 1
    assert capsys.readouterr().out == "Error: cannot use a temp folder\n"
    assert not out.exists()
