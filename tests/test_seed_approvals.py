import csv
import re
import tempfile
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from tools.seed_approvals import HEADER, Approval, build_approvals, main, write_csv

from ledgerpower.money import MAX_CENTS
from ledgerpower.synthmap import SynthError, read_rows


def invoice(
    number: int,
    created: str = "AP_CLERK_1",
    approved: str = "AP_SUPERVISOR_1",
    day: str = "2025-03-10",
) -> dict[str, str]:
    return {
        "invoice_id": f"API-{number:06d}",
        "invoice_date": day,
        "created_by": created,
        "approved_by": approved,
    }


def label(table: str, row_id: str, kind: str) -> dict[str, str]:
    return {"table": table, "row_id": row_id, "anomaly_type": kind}


def fails(invoices: list[dict[str, str]], message: str) -> None:
    with pytest.raises(SynthError, match=f"^{re.escape(message)}$"):
        build_approvals(invoices, [], 1)


def test_one_approved_invoice_by_hand() -> None:
    rows = build_approvals([invoice(7)], [], 5)
    assert len(rows) == 1
    row = rows[0]
    assert row.approval_id == "APR-000001"
    assert row.invoice_id == "API-000007"
    assert row.entered_by == "user-ap-clerk-1@example.invalid"
    assert row.approver == "user-ap-supervisor-1@example.invalid"
    assert row.decision == "Approved"
    assert row.label == ""
    assert date(2025, 3, 10) <= date.fromisoformat(row.decided_on) <= date(2025, 3, 15)


def test_empty_approver_is_a_missing_approval() -> None:
    row = build_approvals([invoice(1, approved="")], [], 5)[0]
    assert (row.approver, row.decision, row.decided_on, row.label) == (
        "",
        "Missing",
        "",
        "missing_approval",
    )


def test_label_on_an_invoice_wins_over_an_approver() -> None:
    labels = [label("ap_invoices", "API-000002", "missing_approval")]
    rows = build_approvals([invoice(1), invoice(2)], labels, 5)
    assert [r.decision for r in rows] == ["Approved", "Missing"]
    assert rows[1].approver == ""
    assert rows[1].label == "missing_approval"


def test_other_labels_do_not_mark_an_invoice() -> None:
    labels = [
        label("journal_lines", "API-000001", "missing_approval"),
        label("ap_invoices", "API-000001", "split_invoice"),
    ]
    assert build_approvals([invoice(1)], labels, 5)[0].decision == "Approved"


def test_same_person_is_labeled_but_still_approved() -> None:
    row = build_approvals([invoice(1, "AP_CLERK_1", "AP_CLERK_1")], [], 5)[0]
    assert (row.decision, row.label) == ("Approved", "same_person")


def test_ids_run_in_file_order() -> None:
    rows = build_approvals([invoice(9), invoice(3), invoice(5)], [], 5)
    assert [(r.approval_id, r.invoice_id) for r in rows] == [
        ("APR-000001", "API-000009"),
        ("APR-000002", "API-000003"),
        ("APR-000003", "API-000005"),
    ]


def test_no_invoices_gives_no_rows() -> None:
    assert build_approvals([], [], 5) == []


def test_same_seed_same_rows_and_other_seed_other_dates_only() -> None:
    invoices = [invoice(n) for n in range(1, 60)]
    labels = [label("ap_invoices", "API-000004", "missing_approval")]
    first = build_approvals(invoices, labels, 1)
    assert build_approvals(invoices, labels, 1) == first
    other = build_approvals(invoices, labels, 2)
    assert [r.decided_on for r in other] != [r.decided_on for r in first]
    keep = [(r.invoice_id, r.approver, r.decision, r.label) for r in first]
    assert keep == [(r.invoice_id, r.approver, r.decision, r.label) for r in other]


@settings(max_examples=60, deadline=None)
@given(
    st.integers(min_value=2, max_value=30),
    st.data(),
    st.integers(min_value=0, max_value=1000),
)
def test_flipping_one_label_keeps_every_other_date(
    count: int, data: st.DataObject, seed: int
) -> None:
    invoices = [invoice(n) for n in range(1, count + 1)]
    flip = data.draw(st.integers(min_value=1, max_value=count))
    labels = [label("ap_invoices", f"API-{flip:06d}", "missing_approval")]
    plain = build_approvals(invoices, [], seed)
    marked = build_approvals(invoices, labels, seed)
    assert marked[flip - 1].decided_on == ""
    assert plain[flip - 1].decided_on != ""
    for before, after in zip(plain, marked, strict=True):
        if before.invoice_id != f"API-{flip:06d}":
            assert after.decided_on == before.decided_on


def test_empty_approver_keeps_every_other_date() -> None:
    invoices = [invoice(n) for n in range(1, 40)]
    plain = build_approvals(invoices, [], 7)
    invoices[0] = invoice(1, approved="")
    changed = build_approvals(invoices, [], 7)
    assert changed[0].decided_on == ""
    assert [r.decided_on for r in changed[1:]] == [r.decided_on for r in plain[1:]]


def test_date_does_not_depend_on_other_rows_or_order() -> None:
    invoices = [invoice(n) for n in range(1, 40)]
    full = {r.invoice_id: r.decided_on for r in build_approvals(invoices, [], 9)}
    turned = build_approvals(list(reversed(invoices)), [], 9)
    assert {r.invoice_id: r.decided_on for r in turned} == full
    alone = build_approvals([invoice(20)], [], 9)[0]
    assert alone.decided_on == full["API-000020"]


def test_delay_reaches_both_ends_of_the_range() -> None:
    rows = build_approvals([invoice(n) for n in range(1, 200)], [], 3)
    delays = {(date.fromisoformat(r.decided_on) - date(2025, 3, 10)).days for r in rows}
    assert delays == {0, 1, 2, 3, 4, 5}


def test_repeated_invoice_id() -> None:
    fails([invoice(1), invoice(1)], "invoice id API-000001 repeats")


def test_bad_date() -> None:
    fails(
        [invoice(1, day="2025-02-30")], "invoice API-000001: invoice_date is not a date"
    )


def test_compact_date_is_refused() -> None:
    fails(
        [invoice(1, day="20250310")], "invoice API-000001: invoice_date is not a date"
    )


def test_spaces_around_ids_are_stripped_the_same_way() -> None:
    row = invoice(1, " AP_CLERK_1 ", " AP_CLERK_1 ", " 2025-03-10 ")
    row["invoice_id"] = " API-000001 "
    labels = [label("ap_invoices", " API-000002 ", "missing_approval")]
    second = invoice(2)
    first, other = build_approvals([row, second], labels, 5)
    assert first.invoice_id == "API-000001"
    assert first.entered_by == "user-ap-clerk-1@example.invalid"
    assert (first.decision, first.label) == ("Approved", "same_person")
    assert other.decision == "Missing"


def test_repeated_invoice_id_after_the_strip() -> None:
    second = invoice(1)
    second["invoice_id"] = "API-000001 "
    fails([invoice(1), second], "invoice id API-000001 repeats")


@pytest.mark.parametrize("value", ["", "  "])
def test_empty_invoice_id(value: str) -> None:
    second = invoice(2)
    second["invoice_id"] = value
    fails([invoice(1), second], "invoice row 2: invoice_id is empty")


def test_lower_case_role_id_is_refused() -> None:
    fails(
        [invoice(1, created="ap_clerk_1")],
        "role id ap_clerk_1 is not a synthbiz role id",
    )


def test_bad_roles() -> None:
    fails([invoice(1, created="")], "role id  is not a synthbiz role id")
    fails(
        [invoice(1, approved="bad role")], "role id bad role is not a synthbiz role id"
    )


@pytest.mark.parametrize(
    "value",
    [
        "=1+1",
        "+1",
        "-1",
        "@sum",
        "_a",
        "API 1",
        "API-1,2",
        "API\x001",
        "API\n1",
        "\u00e9-1",
        "a" * 33,
    ],
)
def test_unsafe_invoice_id_is_refused(value: str) -> None:
    row = invoice(1)
    row["invoice_id"] = value
    shown = value.encode("unicode_escape").decode("ascii")[:80]
    fails([row], f"invoice row 1: invoice_id {shown} is not a plain id")


def test_longest_plain_id_is_kept() -> None:
    row = invoice(1)
    row["invoice_id"] = "a" * 32
    assert build_approvals([row], [], 1)[0].invoice_id == "a" * 32


def test_ids_that_differ_only_in_case_repeat() -> None:
    second = invoice(1)
    second["invoice_id"] = "api-000001"
    fails([invoice(1), second], "invoice id api-000001 repeats")


def test_label_matches_an_id_in_another_case() -> None:
    labels = [label("ap_invoices", "api-000001", "missing_approval")]
    assert build_approvals([invoice(1)], labels, 1)[0].decision == "Missing"


def test_bad_approver_fails_even_when_the_invoice_is_marked_missing() -> None:
    labels = [label("ap_invoices", "API-000001", "missing_approval")]
    with pytest.raises(
        SynthError,
        match=f"^{re.escape('role id bad role is not a synthbiz role id')}$",
    ):
        build_approvals([invoice(1, approved="bad role")], labels, 1)


def test_date_overflow() -> None:
    plain = build_approvals([invoice(n) for n in range(1, 30)], [], 1)
    late = [r.invoice_id for r in plain if r.decided_on != "2025-03-10"]
    assert late
    rows = [invoice(n, day="9999-12-31") for n in range(1, 30)]
    with pytest.raises(
        SynthError, match=re.escape(f"invoice {late[0]}: date is out of range")
    ):
        build_approvals(rows, [], 1)


def test_missing_approvals_do_not_overflow_at_the_last_day() -> None:
    rows = [invoice(n, approved="", day="9999-12-31") for n in range(1, 5)]
    assert len(build_approvals(rows, [], 1)) == 4


def test_write_and_read_back(tmp_path: Path) -> None:
    rows = build_approvals([invoice(1), invoice(2, approved="")], [], 5)
    out = tmp_path / "a.csv"
    write_csv(rows, out)
    text = out.read_text(encoding="utf-8")
    assert text.splitlines()[0] == ",".join(HEADER)
    assert len(text.splitlines()) == 3
    back = read_rows(out, HEADER)
    assert [Approval(*[r[h] for h in HEADER]) for r in back] == rows


def test_write_refuses_an_existing_file(tmp_path: Path) -> None:
    out = tmp_path / "a.csv"
    out.write_text("keep", encoding="utf-8")
    with pytest.raises(
        SynthError, match=re.escape("a.csv: cannot create the file (it may exist)")
    ):
        write_csv([], out)
    assert out.read_text(encoding="utf-8") == "keep"


def test_write_refuses_a_link(tmp_path: Path) -> None:
    target = tmp_path / "t.csv"
    target.write_text("keep", encoding="utf-8")
    (tmp_path / "a.csv").symlink_to(target)
    with pytest.raises(
        SynthError, match=re.escape("a.csv: cannot create the file (it may exist)")
    ):
        write_csv([], tmp_path / "a.csv")
    assert target.read_text(encoding="utf-8") == "keep"


class Failing:
    def __init__(self, error: BaseException) -> None:
        self.error = error

    def writerow(self, row: object) -> None:
        raise self.error

    def writerows(self, rows: object) -> None:
        raise self.error


@pytest.mark.parametrize(
    ("error", "kind", "text"),
    [
        (OSError("disk"), SynthError, "a.csv: cannot write the file"),
        (KeyboardInterrupt("stop"), KeyboardInterrupt, "stop"),
    ],
)
def test_failed_write_leaves_no_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: BaseException,
    kind: type[BaseException],
    text: str,
) -> None:
    monkeypatch.setattr(csv, "writer", lambda *a, **k: Failing(error))
    out = tmp_path / "a.csv"
    with pytest.raises(kind, match=f"^{re.escape(text)}$"):
        write_csv([], out)
    assert not out.exists()


def make_data(folder: Path, invoices: str, labels: str) -> Path:
    folder.mkdir()
    (folder / "ap_invoices.csv").write_text(invoices, encoding="utf-8")
    (folder / "labels.csv").write_text(labels, encoding="utf-8")
    return folder


HEAD = "invoice_id,invoice_date,created_by,approved_by\n"
LABELS = "table,row_id,anomaly_type,details\n"


def test_main_on_a_small_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = make_data(
        tmp_path / "d", HEAD + "A1,2025-01-02,AP_CLERK_1,AP_MANAGER_1\n", LABELS
    )
    out = tmp_path / "out.csv"
    assert main(["--data", str(data), "--out", str(out)]) == 0
    assert capsys.readouterr().out == "Wrote 1 approval rows\n"
    assert len(out.read_text(encoding="utf-8").splitlines()) == 2


def test_main_reports_a_missing_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--data", str(tmp_path / "none"), "--out", str(tmp_path / "o.csv")])
    assert code == 1
    assert capsys.readouterr().out == "Error: ap_invoices.csv: cannot open the file\n"
    assert not (tmp_path / "o.csv").exists()


def test_main_reports_a_bad_label_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = make_data(tmp_path / "d", HEAD, "table,row_id\n")
    assert main(["--data", str(data), "--out", str(tmp_path / "o.csv")]) == 1
    assert (
        capsys.readouterr().out == "Error: labels.csv: column anomaly_type is missing\n"
    )


def test_main_keeps_an_existing_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = make_data(tmp_path / "d", HEAD, LABELS)
    out = tmp_path / "o.csv"
    out.write_text("keep", encoding="utf-8")
    assert main(["--data", str(data), "--out", str(out)]) == 1
    assert "cannot create the file" in capsys.readouterr().out
    assert out.read_text(encoding="utf-8") == "keep"


@pytest.mark.parametrize(
    "seed", ["x", "-1", "2147483648", "", "1_0", "\uff11", "1" * 11]
)
def test_bad_seeds_are_usage_errors(tmp_path: Path, seed: str) -> None:
    with pytest.raises(SystemExit, match=f"^{re.escape('2')}$") as info:
        main(["--data", str(tmp_path), "--out", str(tmp_path / "o"), "--seed", seed])
    assert info.value.code == 2


@pytest.mark.parametrize("seed", ["0", "2147483647"])
def test_seed_edges_are_accepted(tmp_path: Path, seed: str) -> None:
    data = make_data(tmp_path / "d", HEAD, LABELS)
    args = ["--data", str(data), "--out", str(tmp_path / "o.csv"), "--seed", seed]
    assert main(args) == 0


def test_unknown_option_is_a_usage_error() -> None:
    with pytest.raises(SystemExit, match=f"^{re.escape('2')}$") as info:
        main(["--nope"])
    assert info.value.code == 2


def rows_of(folder: Path, name: str) -> Iterator[list[str]]:
    with open(folder / name, encoding="utf-8", newline="") as handle:
        yield from csv.reader(handle)


def test_real_synthbiz_output(synth_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "approvals.csv"
    assert main(["--data", str(synth_dir), "--out", str(out)]) == 0
    invoice_ids = [r[0] for r in list(rows_of(synth_dir, "ap_invoices.csv"))[1:]]
    approvals = read_rows(out, HEADER)
    assert len(invoice_ids) > 100
    assert [a["invoice_id"] for a in approvals] == invoice_ids
    assert {a["decision"] for a in approvals} == {"Approved"}
    assert all(a["entered_by"] != a["approver"] for a in approvals)
    assert all(a["label"] == "" for a in approvals)


def test_pinned_tag_marks_missing_approval_on_journal_lines_only(
    synth_dir_many: Path, tmp_path: Path
) -> None:
    labels = read_rows(synth_dir_many / "labels.csv", ("table", "anomaly_type"))
    tables = {r["table"] for r in labels if r["anomaly_type"] == "missing_approval"}
    assert tables == {"journal_lines"}
    out = tmp_path / "a.csv"
    assert main(["--data", str(synth_dir_many), "--out", str(out)]) == 0
    assert {r["decision"] for r in read_rows(out, HEADER)} == {"Approved"}


def test_every_invoice_amount_fits_the_integer_column(synth_dir: Path) -> None:
    rows = read_rows(synth_dir / "ap_invoices.csv", ("amount_cents",))
    amounts = [int(r["amount_cents"]) for r in rows]
    assert len(amounts) > 100
    assert 0 < max(amounts) <= MAX_CENTS
    assert min(amounts) >= 0


ROLE = st.sampled_from(["AP_CLERK_1", "AP_CLERK_2", "AP_MANAGER_1", "CONTROLLER_1", ""])


@settings(max_examples=60, deadline=None)
@given(
    st.lists(st.tuples(ROLE.filter(bool), ROLE), max_size=20),
    st.lists(st.integers(min_value=0, max_value=25), max_size=8),
    st.integers(min_value=0, max_value=1000),
)
def test_decisions_follow_a_plain_rule(
    pairs: list[tuple[str, str]], marked: list[int], seed: int
) -> None:
    invoices = [invoice(n, c, a) for n, (c, a) in enumerate(pairs)]
    labels = [label("ap_invoices", f"API-{n:06d}", "missing_approval") for n in marked]
    rows = build_approvals(invoices, labels, seed)
    names = {f"API-{n:06d}" for n in marked}
    assert len(rows) == len(pairs)
    for source, row in zip(invoices, rows, strict=True):
        gone = source["approved_by"] == "" or source["invoice_id"] in names
        assert (row.decision == "Missing") == gone
        assert (row.approver == "") == gone
        assert (row.decided_on == "") == gone


@settings(max_examples=30, deadline=None)
@given(st.text(max_size=80))
def test_random_text_in_the_data_folder_gives_a_clean_error(text: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        data = Path(folder) / "d"
        data.mkdir()
        (data / "ap_invoices.csv").write_bytes(text.encode("utf-8", "surrogatepass"))
        (data / "labels.csv").write_text(LABELS, encoding="utf-8")
        code = main(["--data", str(data), "--out", str(Path(folder) / "o.csv")])
    assert code in (0, 1)


def test_byte_order_mark_and_blank_end_through_the_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = make_data(
        tmp_path / "d",
        "\ufeff" + HEAD + "A1,2025-01-02,AP_CLERK_1 ,AP_MANAGER_1\r\n\r\n",
        LABELS + "\n",
    )
    out = tmp_path / "o.csv"
    assert main(["--data", str(data), "--out", str(out)]) == 0
    assert capsys.readouterr().out == "Wrote 1 approval rows\n"
    rows = read_rows(out, HEADER)
    assert [(r["invoice_id"], r["entered_by"]) for r in rows] == [
        ("A1", "user-ap-clerk-1@example.invalid")
    ]


def test_planted_same_person_row_through_the_cli(tmp_path: Path) -> None:
    data = make_data(
        tmp_path / "d",
        HEAD
        + "A1,2025-01-02,AP_CLERK_1,AP_CLERK_1\n"
        + "A2,2025-01-02,AP_CLERK_1,AP_MANAGER_1\n",
        LABELS,
    )
    out = tmp_path / "o.csv"
    assert main(["--data", str(data), "--out", str(out)]) == 0
    rows = read_rows(out, HEADER)
    assert [(r["invoice_id"], r["decision"], r["label"]) for r in rows] == [
        ("A1", "Approved", "same_person"),
        ("A2", "Approved", ""),
    ]
