import argparse
import html
import os
import sys
import tempfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from ledgerpower.aging import Bucket, build_buckets
from ledgerpower.pac import clean
from ledgerpower.synthmap import SynthError, parse_cents, parse_date, read_rows

ROOT = Path(__file__).resolve().parent.parent
SYNTH_TAG = "v0.3.0"
SYNTH_SEED = 42
SYNTH_MONTHS = 12
SYNTH_SIZE = "small"
DEFAULT_OUT = ROOT / "demo" / "index.html"
AS_OF = (date(2025, 3, 31), date(2025, 6, 30), date(2025, 9, 30), date(2025, 12, 31))
NOTICE = (
    "All rights reserved. You may view the code and run it to evaluate it. "
    "Commercial use needs a paid license from Mehmet Tuzunkan: "
    "https://www.linkedin.com/in/mstuzunkan"
)
DISCLAIMER = (
    "Decision support only. Not legal, tax, accounting or assurance advice. "
    "No guarantee of compliance. The approval example is an illustration on "
    "synthetic data, not a control design for any real company, and its output "
    "is an analysis."
)
STYLE = """:root {
  color-scheme: light dark;
  --color-bg: #f5f7fa;
  --color-surface: #ffffff;
  --color-text: #1a1d23;
  --color-muted: #4a5160;
  --color-border: #767e8c;
  --color-bar: #0b5cad;
  --space-2: 0.5rem;
  --space-3: 0.75rem;
  --space-4: 1rem;
  --space-5: 1.5rem;
  --radius: 0.5rem;
  --font-sans: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
@media (prefers-color-scheme: dark) {
  :root {
    --color-bg: #12151b;
    --color-surface: #1b1f27;
    --color-text: #e8eaee;
    --color-muted: #aab1bf;
    --color-border: #7d8594;
    --color-bar: #7db4f0;
  }
}
*, *::before, *::after { box-sizing: border-box; }
body {
  margin: 0;
  font-family: var(--font-sans);
  line-height: 1.5;
  color: var(--color-text);
  background: var(--color-bg);
}
main { max-width: 52rem; margin: 0 auto; padding: var(--space-4); }
h1 { font-size: 1.75rem; margin: var(--space-4) 0; }
h2 { font-size: 1.25rem; margin: var(--space-5) 0 var(--space-2); }
p, li { overflow-wrap: anywhere; }
.note { color: var(--color-muted); }
section {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
  padding: var(--space-3) var(--space-4);
  margin-bottom: var(--space-4);
}
table { width: 100%; border-collapse: collapse; }
caption { text-align: left; font-weight: 600; padding-bottom: var(--space-2); }
th, td { padding: var(--space-2); border-top: 1px solid var(--color-border); }
th[scope="row"] { text-align: left; font-weight: 400; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.bar {
  display: block;
  height: 0.5rem;
  margin-top: 0.25rem;
  margin-left: auto;
  background: var(--color-bar);
  border-radius: 0.25rem;
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
"""


def format_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    whole, rest = divmod(abs(cents), 100)
    return f"{sign}{whole:,}.{rest:02d}"


def open_rows(data: Path, as_of: date) -> list[tuple[date, int]]:
    invoices = read_rows(
        data / "ap_invoices.csv",
        ("invoice_id", "invoice_date", "due_date", "amount_cents"),
    )
    payments = read_rows(
        data / "ap_payments.csv", ("invoice_id", "payment_date", "amount_cents")
    )
    paid = set()
    for number, payment in enumerate(payments, start=1):
        if not payment["invoice_id"]:
            raise SynthError(f"payment row {number}: invoice_id is empty")
        parse_cents(payment["amount_cents"], "payment amount_cents")
        if parse_date(payment["payment_date"], "payment_date") <= as_of:
            paid.add(payment["invoice_id"].casefold())
    rows = []
    seen: set[str] = set()
    for number, row in enumerate(invoices, start=1):
        key = row["invoice_id"].casefold()
        if not key:
            raise SynthError(f"invoice row {number}: invoice_id is empty")
        if key in seen:
            raise SynthError(f"invoice id {clean(row['invoice_id'])} repeats")
        seen.add(key)
        if parse_date(row["invoice_date"], "invoice_date") > as_of:
            continue
        if key in paid:
            continue
        due = parse_date(row["due_date"], "due_date")
        rows.append((due, parse_cents(row["amount_cents"], "amount_cents")))
    return rows


def section(as_of: date, buckets: list[Bucket]) -> str:
    count = sum(b.count for b in buckets)
    biggest = max(b.total_cents for b in buckets)
    lines = [
        "<section>",
        f"<h2>As of {as_of.isoformat()}</h2>",
        "<table>",
        f"<caption>{count} open invoices by age</caption>",
        "<thead><tr>"
        '<th scope="col">Age</th>'
        '<th scope="col" class="num">Invoices</th>'
        '<th scope="col" class="num">Total (USD, synthetic)</th>'
        "</tr></thead>",
        "<tbody>",
    ]
    for b in buckets:
        share = 0 if biggest == 0 else b.total_cents * 100 // biggest
        lines.append(
            f'<tr><th scope="row">{html.escape(b.label)}</th>'
            f'<td class="num">{b.count}</td>'
            f'<td class="num">{format_cents(b.total_cents)}'
            f'<span class="bar" style="width:{share}%" aria-hidden="true"></span>'
            "</td></tr>"
        )
    lines += ["</tbody>", "</table>", "</section>"]
    return "\n".join(lines)


def build_page(data: Path) -> str:
    parts = [section(d, build_buckets(open_rows(data, d), d)) for d in AS_OF]
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>ledgerpower: open invoices by age (synthetic data)</title>\n"
        f"<style>\n{STYLE}</style>\n</head>\n<body>\n<main>\n"
        "<h1>Open invoices by age</h1>\n"
        f'<p class="note">Synthetic data from synthbiz {SYNTH_TAG} (seed {SYNTH_SEED}, '
        f"{SYNTH_MONTHS} months, {SYNTH_SIZE} size). "
        "No real company, vendor or person is shown.</p>\n"
        '<p class="note">The five age groups use the same edges as the AgingBuckets '
        "component: not yet due, 1 to 30, 31 to 60, 61 to 90 and over 90 days late. "
        "The totals on this page are computed by a Python version of that logic that "
        "is checked against the same case file. The built component is not mounted "
        "on this page. An invoice counts as open on a date when it is dated on or "
        "before that date and has no payment dated on or before it. A payment closes the invoice "
        "whatever its amount, so partial and repeated payments are not modeled.</p>\n"
        + "\n".join(parts)
        + f'\n<p class="note">{html.escape(DISCLAIMER)}</p>\n'
        f'<p class="note">{html.escape(NOTICE)}</p>\n'
        "</main>\n</body>\n</html>\n"
    )


def write_page(text: str, out: Path) -> None:
    folder = out.parent
    if out.is_symlink() or folder.is_symlink() or (out.exists() and not out.is_file()):
        raise SynthError(f"{clean(out.name)}: link or not a regular file")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=folder, prefix=".demo-", suffix=".tmp")
    except OSError:
        raise SynthError(f"{clean(out.name)}: cannot create the file") from None
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(name, out)
    except OSError:
        raise SynthError(f"{clean(out.name)}: cannot write the file") from None
    finally:
        if os.path.exists(name):
            os.unlink(name)


def generated_page() -> str:
    from synthbiz.generate import Params, generate
    from synthbiz.io import write_dataset

    with tempfile.TemporaryDirectory() as folder:
        data = Path(folder)
        write_dataset(
            generate(
                Params(
                    seed=SYNTH_SEED,
                    months=SYNTH_MONTHS,
                    size=SYNTH_SIZE,
                    anomaly_rate=0.02,
                )
            ),
            data,
        )
        return build_page(data)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="build_demo")
    parser.add_argument("--data", type=Path)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    try:
        text = build_page(args.data) if args.data else generated_page()
        write_page(text, args.out)
    except SynthError as error:
        print(f"Error: {error}")
        return 1
    print(f"Wrote {clean(args.out.name)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
