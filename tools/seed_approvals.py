import argparse
import contextlib
import csv
import os
import random
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from ledgerpower.output import run_cli
from ledgerpower.pac import clean
from ledgerpower.synthmap import (
    SynthError,
    check_id,
    parse_date,
    placeholder_user,
    read_rows,
)

INVOICE_COLUMNS = ("invoice_id", "invoice_date", "created_by", "approved_by")
LABEL_COLUMNS = ("table", "row_id", "anomaly_type")
HEADER = (
    "approval_id",
    "invoice_id",
    "entered_by",
    "approver",
    "decision",
    "decided_on",
    "label",
)
MAX_SEED = 2**31 - 1
MAX_DELAY_DAYS = 5


@dataclass(frozen=True)
class Approval:
    approval_id: str
    invoice_id: str
    entered_by: str
    approver: str
    decision: str
    decided_on: str
    label: str

    def cells(self) -> list[str]:
        return [
            self.approval_id,
            self.invoice_id,
            self.entered_by,
            self.approver,
            self.decision,
            self.decided_on,
            self.label,
        ]


def build_approvals(
    invoices: list[dict[str, str]], labels: list[dict[str, str]], seed: int
) -> list[Approval]:
    marked = {
        row["row_id"].strip().casefold()
        for row in labels
        if row["table"] == "ap_invoices" and row["anomaly_type"] == "missing_approval"
    }
    seen: set[str] = set()
    result: list[Approval] = []
    for number, row in enumerate(invoices, start=1):
        invoice_id = row["invoice_id"].strip()
        if not invoice_id:
            raise SynthError(f"invoice row {number}: invoice_id is empty")
        check_id(invoice_id, f"invoice row {number}: invoice_id")
        if invoice_id.casefold() in seen:
            raise SynthError(f"invoice id {clean(invoice_id)} repeats")
        seen.add(invoice_id.casefold())
        entered = placeholder_user(row["created_by"].strip())
        what = f"invoice {clean(invoice_id)}: invoice_date"
        invoice_day = parse_date(row["invoice_date"].strip(), what)
        approver_role = row["approved_by"].strip()
        approver = placeholder_user(approver_role) if approver_role else ""
        missing = approver_role == "" or invoice_id.casefold() in marked
        if missing:
            approver = ""
        decided = ""
        if not missing:
            rng = random.Random(f"{seed}:{invoice_id}")
            try:
                decided = (
                    invoice_day + timedelta(days=rng.randint(0, MAX_DELAY_DAYS))
                ).isoformat()
            except OverflowError:
                raise SynthError(
                    f"invoice {clean(invoice_id)}: date is out of range"
                ) from None
        label = ""
        if missing:
            label = "missing_approval"
        elif approver == entered:
            label = "same_person"
        result.append(
            Approval(
                f"APR-{number:06d}",
                invoice_id,
                entered,
                approver,
                "Missing" if missing else "Approved",
                decided,
                label,
            )
        )
    return result


def write_csv(rows: list[Approval], out: Path) -> None:
    try:
        handle = open(out, "x", encoding="utf-8", newline="")
    except OSError:
        raise SynthError(
            f"{clean(out.name)}: cannot create the file (it may exist)"
        ) from None
    done = False
    try:
        with handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(HEADER)
            writer.writerows(r.cells() for r in rows)
        done = True
    except OSError:
        raise SynthError(f"{clean(out.name)}: cannot write the file") from None
    finally:
        if not done:
            with contextlib.suppress(OSError):
                os.unlink(out)


def seed_value(text: str) -> int:
    if not text.isascii() or not text.isdigit() or len(text) > 10:
        raise argparse.ArgumentTypeError(
            "seed must be a whole number from 0 to 2147483647"
        )
    value = int(text)
    if value > MAX_SEED:
        raise argparse.ArgumentTypeError(
            "seed must be a whole number from 0 to 2147483647"
        )
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="seed_approvals")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--seed", type=seed_value, default=42)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        invoices = read_rows(args.data / "ap_invoices.csv", INVOICE_COLUMNS)
        labels = read_rows(args.data / "labels.csv", LABEL_COLUMNS)
        rows = build_approvals(invoices, labels, args.seed)
        write_csv(rows, args.out)
    except SynthError as error:
        print(f"Error: {error}")
        return 1
    print(f"Wrote {len(rows)} approval rows")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main()))
