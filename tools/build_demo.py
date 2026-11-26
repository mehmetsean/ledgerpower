import argparse
import html
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

from ledgerpower.aging import Bucket, build_buckets
from ledgerpower.flowcheck import to_mermaid
from ledgerpower.flowsim import ActionResult, FlowError, RunTrace, run
from ledgerpower.notice import NOTICE
from ledgerpower.output import run_cli
from ledgerpower.pac import clean
from ledgerpower.solutioncheck import XmlRefused, parse_xml
from ledgerpower.synthmap import (
    SynthError,
    parse_cents,
    parse_date,
    placeholder_user,
    read_rows,
)
from tools.flow_svg import DiagramError, render_svg

ROOT = Path(__file__).resolve().parent.parent
SYNTH_TAG = "v0.3.0"
SYNTH_SEED = 42
SYNTH_MONTHS = 12
SYNTH_SIZE = "small"
DEFAULT_OUT = ROOT / "demo" / "index.html"
RUN_PAGE = "run.html"
BUNDLE = ROOT / "component" / "out" / "controls" / "AgingBuckets" / "bundle.js"
SCRIPT = ROOT / "tools" / "demo_page.js"
LIMITS = ROOT / "docs" / "local-limits.md"
FLOW = (
    ROOT
    / "solution/src/Workflows"
    / "InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json"
)
ENTITIES = ROOT / "solution/src/Entities"
CHOICES = {"tzk_status": "tzk_invoice", "tzk_decision": "tzk_approval"}
DECISION_STEP = "Decision"
BUNDLE_NOTE = (
    "The component script in this page also holds webpack runtime code (webpack) "
    "and Babel helper code (@babel/helpers), both under the MIT License. That code "
    "keeps its own license and is excluded from the all rights reserved notice. "
    "The license texts are in THIRD_PARTY_NOTICES.md of the repository."
)
FIRST_DAY = "2025-06-30"
THRESHOLD_CENTS = 100_000
WAIT = "Wait_for_approval"
APPROVER = "AP_APPROVER_1"
LABELS = ("Ran locally", "Checked as text", "Written, not run yet")
CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "img-src data:; base-uri 'none'; form-action 'none'"
)
AS_OF = (date(2025, 3, 31), date(2025, 6, 30), date(2025, 9, 30), date(2025, 12, 31))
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
a { color: var(--color-bar); }
:focus-visible { outline: 3px solid var(--color-bar); outline-offset: 2px; }
input { font: inherit; padding: var(--space-2); max-width: 100%; }
label { display: block; font-weight: 600; margin-bottom: var(--space-2); }
.flow { display: block; width: 100%; max-width: 22rem; margin: 0 auto; }
.flow .box { fill: var(--color-surface); stroke: var(--color-border); }
.flow .line { fill: none; stroke: var(--color-border); stroke-width: 2; }
.flow text { fill: var(--color-text); text-anchor: middle; }
.flow .name { font-size: 14px; font-weight: 600; }
.flow .after { font-size: 11px; fill: var(--color-muted); }
code { overflow-wrap: anywhere; }
th code { overflow-wrap: break-word; }
thead th { text-align: left; }
.status { table-layout: fixed; }
.status th, .status td { vertical-align: top; overflow-wrap: anywhere; }
@media (prefers-reduced-motion: reduce) {
  * { animation: none !important; transition: none !important; }
}
"""


def format_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    whole, rest = divmod(abs(cents), 100)
    return f"{sign}{whole:,}.{rest:02d}"


Invoice = tuple[str, date, date, int, date | None]


def invoice_rows(data: Path) -> list[Invoice]:
    invoices = read_rows(
        data / "ap_invoices.csv",
        ("invoice_id", "invoice_date", "due_date", "amount_cents"),
    )
    payments = read_rows(
        data / "ap_payments.csv", ("invoice_id", "payment_date", "amount_cents")
    )
    paid: dict[str, date] = {}
    for number, payment in enumerate(payments, start=1):
        if not payment["invoice_id"]:
            raise SynthError(f"payment row {number}: invoice_id is empty")
        parse_cents(payment["amount_cents"], "payment amount_cents")
        day = parse_date(payment["payment_date"], "payment_date")
        key = payment["invoice_id"].casefold()
        paid[key] = min(day, paid.get(key, day))
    rows: list[Invoice] = []
    seen: set[str] = set()
    for number, row in enumerate(invoices, start=1):
        key = row["invoice_id"].casefold()
        if not key:
            raise SynthError(f"invoice row {number}: invoice_id is empty")
        if key in seen:
            raise SynthError(f"invoice id {clean(row['invoice_id'])} repeats")
        seen.add(key)
        rows.append(
            (
                row["invoice_id"],
                parse_date(row["invoice_date"], "invoice_date"),
                parse_date(row["due_date"], "due_date"),
                parse_cents(row["amount_cents"], "amount_cents"),
                paid.get(key),
            )
        )
    return rows


def open_rows(data: Path, as_of: date) -> list[tuple[date, int]]:
    return [
        (due, cents)
        for _, dated, due, cents, paid in invoice_rows(data)
        if dated <= as_of and (paid is None or paid > as_of)
    ]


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


def script_json(value: object) -> str:
    return json.dumps(value, separators=(",", ":")).replace("<", "\\u003c")


def script_text(text: str) -> str:
    if "</script" in text.casefold() or "<!--" in text:
        raise SynthError("a script holds text that would end its element")
    return f"<script>\n{text.rstrip()}\n</script>"


def status_rows(text: str) -> list[tuple[str, str]]:
    part = text.partition("## Parts of the solution")[2].partition("\n## ")[0]
    rows = []
    for line in part.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not line.startswith("|") or cells[0] in ("Part", "---"):
            continue
        if len(cells) < 3 or not cells[2].startswith(LABELS):
            raise SynthError("a status row has no label")
        rows.append((cells[0], cells[2]))
    if not rows:
        raise SynthError("the status table is empty")
    return rows


def status_table() -> str:
    lines = [
        '<table class="status">',
        "<caption>What ran, what was only read, what never ran</caption>",
        '<thead><tr><th scope="col">Part</th><th scope="col">Status</th></tr></thead>',
        "<tbody>",
    ]
    for row in status_rows(LIMITS.read_text(encoding="utf-8")):
        part, status = (html.escape(x.replace("`", "")) for x in row)
        lines.append(f'<tr><th scope="row">{part}</th><td>{status}</td></tr>')
    return "\n".join([*lines, "</tbody>", "</table>"])


def shell(title: str, body: str) -> str:
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{title}</title>\n"
        '<link rel="icon" href="data:,">\n'
        f"<style>\n{STYLE}</style>\n</head>\n<body>\n<main>\n"
        f"{body}"
        f'\n<p class="note">{html.escape(DISCLAIMER)}</p>\n'
        f'<p class="note">{html.escape(NOTICE)}</p>\n'
        '<p class="note">Not affiliated with Microsoft.</p>\n'
        "</main>\n</body>\n</html>\n"
    )


def build_page(data: Path, bundle: str) -> str:
    rows = [
        [name, dated.isoformat(), due.isoformat(), cents, str(paid or "")]
        for name, dated, due, cents, paid in invoice_rows(data)
    ]
    parts = [section(d, build_buckets(open_rows(data, d), d)) for d in AS_OF]
    first = min((str(r[1]) for r in rows), default=FIRST_DAY)
    body = (
        "<h1>Open invoices by age</h1>\n"
        f'<p class="note">Synthetic data from synthbiz {SYNTH_TAG} (seed {SYNTH_SEED}, '
        f"{SYNTH_MONTHS} months, {SYNTH_SIZE} size). "
        "No real company, vendor or person is shown. Nothing here ran in Power "
        "Platform.</p>\n"
        f'<p><a href="{RUN_PAGE}">A simulated run of the approval flow</a></p>\n'
        "<section>\n<h2>The built component</h2>\n"
        '<p class="note">This table is drawn by the built AgingBuckets bundle, '
        "mounted on this page with a fake context. A fake context is not a Power "
        "Platform app.</p>\n"
        '<label for="asof">As-of date</label>\n'
        f'<input type="date" id="asof" value="{FIRST_DAY}" min="{first}" '
        'max="2025-12-31">\n'
        '<p id="shown" role="status">This part needs JavaScript.</p>\n'
        '<div id="component"></div>\n'
        f'<p class="note">{html.escape(BUNDLE_NOTE)}</p>\n</section>\n'
        "<h2>The same totals computed in Python</h2>\n"
        '<p class="note">A Python version of the bucket logic computed these four '
        "dates. A test compares them with what the component draws. An invoice "
        "counts as open on a date when it is dated on or before that date and has "
        "no payment dated on or before it. A payment closes the invoice whatever "
        "its amount, so partial and repeated payments are not modeled.</p>\n"
        + "\n".join(parts)
        + "\n<section>\n<h2>The approval flow file</h2>\n"
        '<p class="note">Drawn from the Mermaid text of the flow file. The flow '
        "was never imported or run.</p>\n"
        + render_svg(to_mermaid(FLOW))
        + "\n</section>\n<section>\n<h2>Status</h2>\n"
        + status_table()
        + "\n</section>\n"
        f'<script type="application/json" id="rows">{script_json(rows)}</script>\n'
        + script_text(bundle)
        + "\n"
        + script_text(SCRIPT.read_text(encoding="utf-8"))
    )
    return shell("ledgerpower: open invoices by age (synthetic data)", body)


def simulated_run(data: Path) -> tuple[str, int, RunTrace]:
    rows = read_rows(
        data / "ap_invoices.csv", ("invoice_id", "amount_cents", "created_by")
    )
    for row in rows:
        cents = parse_cents(row["amount_cents"], "amount_cents")
        if cents >= THRESHOLD_CENTS:
            break
    else:
        raise SynthError("no invoice reaches the threshold")
    definition = json.loads(FLOW.read_text(encoding="utf-8"))
    invoice = {
        "tzk_invoiceid": row["invoice_id"],
        "tzk_name": row["invoice_id"],
        "tzk_amountcents": cents,
        "tzk_enteredby": placeholder_user(row["created_by"]),
    }
    answer = {
        "outcome": "Approve",
        "responses": [
            {
                "responder": {"email": placeholder_user(APPROVER)},
                "responseDate": FIRST_DAY,
            }
        ],
    }
    trace = run(
        definition["properties"]["definition"],
        invoice,
        {WAIT: ActionResult("Succeeded", answer)},
    )
    return row["invoice_id"], cents, trace


def choice_labels(entities: Path = ENTITIES) -> dict[str, dict[str, str]]:
    result = {}
    for column, table in CHOICES.items():
        try:
            root = parse_xml((entities / table / "Entity.xml").read_bytes())
        except (OSError, XmlRefused, ElementTree.ParseError):
            raise SynthError(f"{table}: cannot read the choices") from None
        found = {}
        for attribute in root.iter("attribute"):
            if attribute.get("PhysicalName") != column:
                continue
            for option in attribute.iter("option"):
                label = option.find("labels/label")
                if label is not None:
                    found[option.get("value", "")] = label.get("description", "")
        if not found:
            raise SynthError(f"{table}: no choices for {column}")
        result[column] = found
    return result


def named(column: str, value: object, labels: dict[str, dict[str, str]]) -> str:
    label = labels.get(column, {}).get(str(value))
    return f"{value} ({label})" if label else f"{value}"


def written(step: str, inputs: object, labels: dict[str, dict[str, str]]) -> str:
    if inputs is None:
        return "nothing"
    if not isinstance(inputs, dict):
        column = "tzk_decision" if step == DECISION_STEP else ""
        return f"value {named(column, inputs, labels)}"
    found = inputs.get("parameters")
    if not isinstance(found, dict):
        return "nothing"
    items = [
        f"{k[5:]} = {named(k[5:], v, labels)}"
        for k, v in found.items()
        if k.startswith("item/")
    ]
    return "; ".join(items) or "an approval request (simulated, nothing is sent)"


def build_run_page(data: Path) -> str:
    name, cents, trace = simulated_run(data)
    labels = choice_labels()
    lines = [
        "<table>",
        "<caption>Steps of the run, simulated locally, not a flow run</caption>",
        '<thead><tr><th scope="col">Step and result</th>'
        '<th scope="col">What the step sets</th></tr></thead>',
        "<tbody>",
    ]
    for step in trace.steps:
        name_html = html.escape(step.name).replace("_", "_<wbr>")
        lines.append(
            f'<tr><th scope="row"><code>{name_html}</code><br>'
            f"{step.status}</th>"
            "<td><code>"
            f"{html.escape(written(step.name, step.inputs, labels))}</code></td></tr>"
        )
    lines += ["</tbody>", "</table>"]
    body = (
        "<h1>Approval run: simulated locally, not a flow run</h1>\n"
        '<p class="note">A small Python model read the flow file and ran it for one '
        "invoice of the synthetic data. It shows what the model does with the file, "
        "not what Power Automate does.</p>\n"
        '<p><a href="index.html">Back to the open invoices</a></p>\n'
        f"<section>\n<h2>Input</h2>\n<p>Invoice {html.escape(name)} of "
        f"{format_cents(cents)} USD (synthetic data). The threshold is "
        f"{format_cents(THRESHOLD_CENTS)} USD. The answer is Approve from "
        f"<code>{placeholder_user(APPROVER)}</code>, a placeholder address.</p>\n"
        "</section>\n<section>\n<h2>Steps</h2>\n" + "\n".join(lines) + "\n</section>"
    )
    return shell("ledgerpower: simulated approval run (synthetic data)", body)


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


def build_pages(data: Path, bundle: str) -> dict[str, str]:
    return {
        "index.html": build_page(data, bundle),
        RUN_PAGE: build_run_page(data),
    }


def generated_pages(bundle: str) -> dict[str, str]:
    from synthbiz.generate import Params, generate
    from synthbiz.io import write_dataset

    try:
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
            return build_pages(data, bundle)
    except OSError:
        raise SynthError("cannot use a temp folder") from None


def read_bundle(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise SynthError("no component bundle; run make node-build") from None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="build_demo")
    parser.add_argument("--data", type=Path)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT.parent)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        bundle = read_bundle(args.bundle)
        pages = build_pages(args.data, bundle) if args.data else generated_pages(bundle)
        if args.check:
            old = [
                name
                for name, text in pages.items()
                if not (args.out / name).is_file()
                or (args.out / name).read_bytes() != text.encode("utf-8")
            ]
            if old:
                print(f"Out of date: {', '.join(old)}; run make demo")
                return 1
            print("demo check ok")
            return 0
        for name, text in pages.items():
            write_page(text, args.out / name)
    except (SynthError, FlowError, DiagramError) as error:
        print(f"Error: {error}")
        return 1
    print(f"Wrote {', '.join(pages)}")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main()))
