# Data

All business data in this repo is synthetic. No data file from synthbiz is stored in the repo: the tests, the seed tool, the demo build and the README check (`scripts/reproduce_readme.py`) generate it at run time. The demo page `demo/index.html` holds values computed from that data: totals, and one row per synthetic invoice (id, invoice date, due date, amount in cents and first payment date) for the component on the page. `demo/run.html` shows one of those invoices with placeholder users. Both pages carry the same all rights reserved notice as the code (`tests/test_demo.py`).

Used: synthbiz (https://github.com/mehmetsean/synthbiz, tag v0.3.0, commit 5ce1ee1e0b555e52c168f271303bb99308a3eaa7), installed with `make setup`. The synthbiz LICENSE file at that commit reads: Copyright (c) 2026 Mehmet Tuzunkan. All rights reserved. Check: `gh api "repos/mehmetsean/synthbiz/contents/LICENSE?ref=5ce1ee1e0b555e52c168f271303bb99308a3eaa7" --jq .content | base64 -d | head -1`

Check the tag: `gh api repos/mehmetsean/synthbiz/git/refs/tags/v0.3.0 -q '.object.type + " " + .object.sha'` prints `commit 5ce1ee1e0b555e52c168f271303bb99308a3eaa7`, so the tag points at the commit directly.

Check the pin: `tests/test_data_docs.py` compares the commit in this file with `pyproject.toml`, the `Makefile` and the installed synthbiz. By hand: `grep synthbiz pyproject.toml Makefile` shows the same commit hash.

Generate command used by the demo and the tests (seed 42, 12 months, size small, anomaly rate 0.02 for the demo): `synthbiz generate --seed 42 --months 12 --size small --anomaly-rate 0.02 --out <folder>`.

Tables read: `vendors`, `ap_invoices`, `ap_payments` and `labels`. Column names come from `synthbiz.schema` at the pinned commit. Check: `gh api "repos/mehmetsean/synthbiz/contents/src/synthbiz/schema.py?ref=5ce1ee1e0b555e52c168f271303bb99308a3eaa7" --jq .content | base64 -d | grep -n "created_by\|approved_by"`.

Money columns are integer cents. Dataverse gets a Currency column `tzk_amount` with two decimals (0 to 21474836.47) and the integer `tzk_amountcents` beside it (0 to 2147483647), so both columns have the same limit. `src/ledgerpower/money.py` converts both ways, and `tests/test_money.py` shows that no cent is lost on a sample: a hypothesis test over random values from 0 to the column maximum of 2147483647 cents, and the hand-derived pairs 0, 1, 99, 100, 12345 and 2147483647.

Role ids: `created_by` and `approved_by` hold synthbiz role ids such as `AP_CLERK_1`. `src/ledgerpower/synthmap.py` maps each to a placeholder user such as `user-ap-clerk-1@example.invalid`. The domain `example.invalid` cannot be a real mailbox. Role ids must be upper case letters, digits and `_`, as synthbiz writes them; a lower case id such as `ap_clerk_1` is refused, not changed.

Reading the CSV files (`src/ledgerpower/synthmap.py`): a UTF-8 byte order mark at the start is dropped, blank lines at the end are skipped, and every cell is stripped of spaces at both ends, so `created_by`, `approved_by` and invoice ids are compared after the strip. A blank line before a data row is an error. Dates must be `YYYY-MM-DD`; other forms that Python's `date.fromisoformat` accepts, such as `20250102`, are refused. An empty invoice id is an error. `tools/seed_approvals.py` copies invoice ids into its CSV file, so it takes only 1 to 32 letters, digits, `_` or `-`, starting with a letter or digit (no formula character, space or control character), and two ids that differ only in case count as a repeat. A bad `approved_by` is an error even when the invoice is marked missing. Payment rows match invoice ids without regard to case, in the demo page tool and in the API. The demo page tool refuses an empty invoice id in either file, a repeated invoice id and a payment amount that is not a whole number of cents from 0 to 2147483647, a negative one included. `tests/test_synthmap.py`, `tests/test_seed_approvals.py` and `tests/test_demo.py` have cases.

Approvals: synthbiz has no table of approval decisions. `tools/seed_approvals.py` writes one, seeded, with one row per invoice. A row is `Approved` when `approved_by` is not empty and the invoice is not named in `labels.csv` as `missing_approval`; otherwise it is `Missing` with no approver and the label `missing_approval`. A row where the entering and approving placeholder user are the same gets the label `same_person`. The decision date is the invoice date plus 0 to 5 days, drawn from a generator seeded with the seed and the invoice id, so the date of a row does not depend on other rows, on labels of other rows or on row order. A row that is `Missing` has no date. `tests/test_seed_approvals.py` flips one row to `Missing` and checks that no other row's date changes. At seed 42 no invoice is entered and approved by the same placeholder user, so no row has the label `same_person`; `tests/test_seed_approvals.py` plants such a row and runs the tool on it.

Labels at the pinned commit: the anomaly type `missing_approval` is only written for rows of `journal_lines`, not for `ap_invoices`. Check: `gh api "repos/mehmetsean/synthbiz/contents/src/synthbiz/anomalies.py?ref=5ce1ee1e0b555e52c168f271303bb99308a3eaa7" --jq .content | base64 -d | grep -n 'missing_approval\|b.label("journal_lines"'` prints the type at line 177 and the label call for journal lines at line 192. `tests/test_seed_approvals.py` checks it on generated data. So at this commit no invoice row is marked, and every invoice row with an approver is `Approved`; the `Missing` path is tested on hand-made rows only.

The cases in `formulas/*.fx.yaml` and `tests/aging-cases.json` are hand-written synthetic values. The addresses in them use the domain `example.invalid`.

No real ledger, bank or company data is used or stored.

One third-party data file is stored in the repo: the workflow definition schema `src/ledgerpower/schemas/workflowdefinition-2016-06-01.json` (MIT License, Copyright (c) 2026 Microsoft Corporation, not covered by the license of this repo). Its source commit, SHA256 and check command are in `src/ledgerpower/schemas/README.md`; see also [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

The pin is a commit hash in a git URL. `uv pip install` does not check a content hash for it, so the pin relies on git's own commit id and on the tag check above.

The API (`src/ledgerpower/api/data.py`) reads `vendors`, `ap_invoices` and `ap_payments`. An invoice is `paid` when any payment row names it and `open` otherwise; `/aging` uses the demo open rule below. Ids must be 1 to 32 letters, digits, `_` or `-`, starting with a letter or digit.

Demo open rule: an invoice is open on a date when it is dated on or before the date and has no payment dated on or before it. Any payment closes the invoice whatever its amount. Seed 42 has one invoice with two payments (`API-000145`); partial payments are not modeled.
