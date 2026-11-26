import csv
import html
import os
import re
import tempfile
from datetime import date
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tools.build_demo import (
    AS_OF,
    DEFAULT_OUT,
    LABELS,
    build_page,
    build_run_page,
    choice_labels,
    format_cents,
    invoice_rows,
    main,
    open_rows,
    script_text,
    section,
    simulated_run,
    status_rows,
    status_table,
    write_page,
)

from ledgerpower.aging import Bucket
from ledgerpower.money import MAX_CENTS
from ledgerpower.synthmap import SynthError

FOLDER = DEFAULT_OUT.parent
BUNDLE_TEXT = "var Tzk = {};"


def committed_bundle() -> str:
    page = DEFAULT_OUT.read_text(encoding="utf-8")
    return page.split("<script>\n")[1].split("\n</script>")[0]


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


def pages(data: Path) -> list[str]:
    return [build_page(data, committed_bundle()), build_run_page(data)]


def test_page_has_the_structure_a_reader_needs(synth_dir: Path) -> None:
    page = build_page(synth_dir, BUNDLE_TEXT)
    assert page.startswith("<!DOCTYPE html>\n")
    assert page.count("<table>") == len(AS_OF) == 4
    assert page.count('<table class="status">') == 1
    assert page.count("<caption>") == 5
    assert page.count('<th scope="row"') == 20 + len(status_rows(local_limits()))
    assert '<label for="asof">' in page and '<input type="date" id="asof"' in page
    assert '<div id="component"></div>' in page
    assert '<svg class="flow"' in page and 'role="img"' in page


def test_both_pages_share_the_frame(synth_dir: Path) -> None:
    for page in pages(synth_dir):
        assert '<html lang="en">' in page
        assert (
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            in page
        )
        assert page.count("<h1>") == 1
        assert "synthetic data" in page.lower()
        assert "Decision support only." in page
        assert "All rights reserved." in page
        assert "Not affiliated with Microsoft." in page
        assert "prefers-reduced-motion: reduce" in page
        assert "default-src 'none'" in page
        assert "connect-src" not in page


def test_pages_load_nothing_from_outside(synth_dir: Path) -> None:
    for page in pages(synth_dir):
        for word in ("<img", "<iframe", "src=", "@import", "url("):
            assert word not in page.replace(committed_bundle(), "")
        links = re.findall(r'href="([^"]*)"', page)
        assert set(links) <= {"data:,", "index.html", "run.html"}
        assert page.count("<link") == 1
        urls = re.findall(r"https?://[^\s<\"]+", page)
        assert urls == ["https://www.linkedin.com/in/mstuzunkan"]
    for word in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "import("):
        assert word not in pages(synth_dir)[0]


def test_the_run_page_is_labeled_and_has_no_script(synth_dir: Path) -> None:
    page = build_run_page(synth_dir)
    assert page.count("simulated locally, not a flow run") == 2
    assert "<script" not in page
    assert '<a href="index.html">' in page


def test_the_simulated_invoice_is_above_the_threshold(synth_dir: Path) -> None:
    name, cents, trace = simulated_run(synth_dir)
    rows = {r[0]: r[3] for r in invoice_rows(synth_dir)}
    assert rows[name] == cents >= 100_000
    assert trace.fired
    got = [(s.name, s.status) for s in trace.steps]
    assert got == [
        ("Mark_pending", "Succeeded"),
        ("Wait_for_approval", "Succeeded"),
        ("Decision", "Succeeded"),
        ("Update_invoice_status", "Succeeded"),
        ("Record_decision", "Succeeded"),
        ("Reopen_invoice", "Skipped"),
        ("Record_failure", "Skipped"),
    ]
    page = build_run_page(synth_dir)
    assert "tzk_status = 512900002 (Approved)" in page
    assert "tzk_decision = 512900000 (Approved)" in page
    assert "tzk_status = 512900001 (Pending)" in page
    assert "value 512900000 (Approved)" in page
    codes = re.findall(r"512900[0-9]{3}(?! \()", page)
    assert codes == []


def test_no_invoice_above_the_threshold_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "ap_invoices.csv").write_text(
        "invoice_id,amount_cents,created_by\nA,99999,AP_CLERK_1\n", encoding="utf-8"
    )
    with pytest.raises(SynthError, match=exact("no invoice reaches the threshold")):
        simulated_run(tmp_path)


def local_limits() -> str:
    return (FOLDER.parent / "docs" / "local-limits.md").read_text(encoding="utf-8")


def test_status_rows_by_hand() -> None:
    text = (
        "## Parts of the solution\n\n| Part | Built | Local status | Checked |\n"
        "| --- | --- | --- | --- |\n| A | yes | Ran locally here | x |\n"
        "| B | no | Written, not run yet | y |\n\n## Next\n| C | yes | no | z |\n"
    )
    assert status_rows(text) == [("A", "Ran locally here"), ("B", LABELS[2])]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "the status table is empty"),
        (
            "## Parts of the solution\n| A | yes | Never run | x |\n",
            "a status row has no label",
        ),
        ("## Parts of the solution\n| A | yes |\n", "a status row has no label"),
    ],
)
def test_a_bad_status_table_is_an_error(text: str, message: str) -> None:
    with pytest.raises(SynthError, match=exact(message)):
        status_rows(text)


@given(st.text(max_size=80))
def test_any_status_text_is_read_or_refused(text: str) -> None:
    for page in (text, f"## Parts of the solution\n|{text}|\n"):
        try:
            assert status_rows(page)
        except SynthError as error:
            assert str(error) in (
                "the status table is empty",
                "a status row has no label",
            )


@pytest.mark.parametrize("text", ["a</script>b", "a</SCRIPT >", "<!--"])
def test_a_script_cannot_end_its_element(text: str) -> None:
    message = "a script holds text that would end its element"
    with pytest.raises(SynthError, match=exact(message)):
        script_text(text)


def test_embedded_rows_cannot_end_their_element(tmp_path: Path) -> None:
    data = folder(tmp_path, "</script><b>,2025-01-01,2025-02-01,1\n", "")
    page = build_page(data, BUNDLE_TEXT)
    assert "</script><b>" not in page
    assert "\\u003c/script>\\u003cb>" in page


def page_counts(page: str) -> list[list[int]]:
    result = []
    for block in page.split("<section>\n<h2>As of ")[1:]:
        block = block.split("</section>")[0]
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
    page = build_page(synth_dir, BUNDLE_TEXT)
    got = page_counts(page)
    want = [naive_counts(synth_dir, d) for d in AS_OF]
    assert got == want
    assert all(sum(c) > 0 for c in got)
    assert any(sum(c[1:]) > 0 for c in got)


def fresh(folder: Path, extra: list[str]) -> Path:
    bundle = folder / "bundle.js"
    bundle.write_text(committed_bundle(), encoding="utf-8")
    out = folder / "demo"
    assert main(["--out", str(out), "--bundle", str(bundle), *extra]) == 0
    return out


def test_committed_pages_equal_a_fresh_run(synth_dir: Path, tmp_path: Path) -> None:
    out = fresh(tmp_path, ["--data", str(synth_dir)])
    for name in ("index.html", "run.html"):
        assert (out / name).read_bytes() == (FOLDER / name).read_bytes()


def test_default_run_generates_its_own_data(tmp_path: Path) -> None:
    from tests.conftest import need_synthbiz

    need_synthbiz()
    out = fresh(tmp_path, [])
    for name in ("index.html", "run.html"):
        assert (out / name).read_bytes() == (FOLDER / name).read_bytes()


def test_check_mode_names_the_old_page(
    synth_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = fresh(tmp_path, ["--data", str(synth_dir)])
    args = ["--out", str(out), "--bundle", str(tmp_path / "bundle.js")]
    args += ["--data", str(synth_dir), "--check"]
    assert main(args) == 0
    (out / "run.html").write_text("old", encoding="utf-8")
    capsys.readouterr()
    assert main(args) == 1
    assert capsys.readouterr().out == "Out of date: run.html; run make demo\n"
    assert (out / "run.html").read_text(encoding="utf-8") == "old"


def test_a_missing_bundle_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--bundle", str(tmp_path / "none.js"), "--out", str(tmp_path)]) == 1
    assert capsys.readouterr().out == (
        "Error: no component bundle; run make node-build\n"
    )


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
    bundle = tmp_path / "b.js"
    bundle.write_text("x", encoding="utf-8")
    args = ["--data", str(tmp_path / "none"), "--out", str(tmp_path / "demo")]
    assert main([*args, "--bundle", str(bundle)]) == 1
    assert capsys.readouterr().out == "Error: ap_invoices.csv: cannot open the file\n"
    assert not (tmp_path / "demo").exists()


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
    page = build_page(synth_dir, BUNDLE_TEXT)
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
        in build_page(synth_dir, BUNDLE_TEXT)
    )


def test_five_invoices_by_hand_beside_the_golden_totals(tmp_path: Path) -> None:
    from ledgerpower.aging import build_buckets

    data = folder(
        tmp_path,
        "A,2025-06-01,2025-06-30,100\n"
        "B,2025-05-01,2025-05-31,200\n"
        "C,2025-04-01,2025-05-01,400\n"
        "D,2025-03-01,2025-04-01,800\n"
        "E,2025-01-01,2025-03-31,1600\n",
        "",
    )
    day = date(2025, 6, 30)
    got = [(b.count, b.total_cents) for b in build_buckets(open_rows(data, day), day)]
    assert got == [(1, 100), (1, 200), (1, 400), (1, 800), (1, 1600)]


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
    out = tmp_path / "demo"
    bundle = tmp_path / "b.js"
    bundle.write_text("x", encoding="utf-8")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "none"))
    assert main(["--out", str(out), "--bundle", str(bundle)]) == 1
    assert capsys.readouterr().out == "Error: cannot use a temp folder\n"
    assert not out.exists()


def test_choice_labels_by_hand() -> None:
    labels = choice_labels()
    assert labels["tzk_status"] == {
        "512900000": "Open",
        "512900001": "Pending",
        "512900002": "Approved",
        "512900003": "Rejected",
    }
    assert labels["tzk_decision"]["512900002"] == "TimedOut"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (None, "tzk_invoice: cannot read the choices"),
        ("<Entity>", "tzk_invoice: cannot read the choices"),
        ("<!DOCTYPE x><Entity />", "tzk_invoice: cannot read the choices"),
        ("<Entity />", "tzk_invoice: no choices for tzk_status"),
    ],
)
def test_unreadable_choices_are_a_clean_error(
    tmp_path: Path, text: str | None, message: str
) -> None:
    if text is not None:
        (tmp_path / "tzk_invoice").mkdir()
        (tmp_path / "tzk_invoice" / "Entity.xml").write_text(text, encoding="utf-8")
    with pytest.raises(SynthError, match=exact(message)):
        choice_labels(tmp_path)


def test_the_status_table_keeps_every_qualifier() -> None:
    table = status_table()
    rows = status_rows(local_limits())
    for _, status in rows:
        assert f"<td>{html.escape(status.replace('`', ''))}</td>" in table
    proof = next(r for r in rows if r[0].startswith("Proof script"))
    assert proof[0].endswith("dry run and fake runner only")
    assert "Never run against an environment" in proof[1]


def test_the_page_points_to_the_licenses_of_the_bundle_code(synth_dir: Path) -> None:
    page = build_page(synth_dir, BUNDLE_TEXT)
    for words in (
        "webpack runtime code",
        "Babel helper code (@babel/helpers), both under the MIT License",
        "excluded from the all rights reserved notice",
        "THIRD_PARTY_NOTICES.md",
    ):
        assert words in page
    notices = (FOLDER.parent / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    flat = " ".join(notices.split())
    assert "Copyright JS Foundation and other contributors" in flat
    assert "Copyright (c) 2014-present Sebastian McKenzie" in flat
    assert flat.count("Permission is hereby granted, free of charge") == 2
    assert flat.count("The above copyright notice and this permission notice") == 2


def test_no_status_cell_points_somewhere_else_on_the_page() -> None:
    for _, status in status_rows(local_limits()):
        assert re.search(r"(?i)\b(see|above|below)\b", status) is None, status
