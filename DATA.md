# Data

All data in this repo is synthetic. No data file from synthbiz is stored in the repo: the tests, the seed tool and the demo build generate it at run time. The demo page `demo/index.html` holds totals computed from that data, and carries the same all rights reserved notice as the code.

Used: synthbiz (https://github.com/mehmetsean/synthbiz, tag v0.3.0, commit 5ce1ee1e0b555e52c168f271303bb99308a3eaa7), installed with `make setup`. The synthbiz LICENSE file at that commit reads: Copyright (c) 2026 Mehmet Tuzunkan. All rights reserved. Check: `gh api "repos/mehmetsean/synthbiz/contents/LICENSE?ref=5ce1ee1e0b555e52c168f271303bb99308a3eaa7" --jq .content | base64 -d | head -1`

Check the tag: `gh api repos/mehmetsean/synthbiz/git/refs/tags/v0.3.0 -q '.object.type + " " + .object.sha'` prints `commit 5ce1ee1e0b555e52c168f271303bb99308a3eaa7`, so the tag points at the commit directly.

Check the pin: `tests/test_data_docs.py` compares the commit in this file with `pyproject.toml`, the `Makefile` and the installed synthbiz. By hand: `grep synthbiz pyproject.toml Makefile` shows the same commit hash.

Generate command used by the demo and the tests (seed 42, 12 months, size small, anomaly rate 0.02 for the demo): `synthbiz generate --seed 42 --months 12 --size small --anomaly-rate 0.02 --out <folder>`.

Tables read: `vendors`, `ap_invoices`, `ap_payments` and `labels`. Column names come from `synthbiz.schema` at the pinned commit. Check: `gh api "repos/mehmetsean/synthbiz/contents/src/synthbiz/schema.py?ref=5ce1ee1e0b555e52c168f271303bb99308a3eaa7" --jq .content | base64 -d | grep -n "created_by\|approved_by"`.

Money columns are integer cents. Dataverse gets a Currency column `tzk_amount` with two decimals and the integer `tzk_amountcents` beside it. `src/ledgerpower/money.py` converts both ways, and `tests/test_money.py` shows that no cent is lost for every value from 0 to the column maximum of 2147483647 cents (a property test and the exact maximum).

Role ids: `created_by` and `approved_by` hold synthbiz role ids such as `AP_CLERK_1`. `src/ledgerpower/synthmap.py` maps each to a placeholder user such as `user-ap-clerk-1@example.invalid`. The domain `example.invalid` cannot be a real mailbox.

Approvals: synthbiz has no table of approval decisions. `tools/seed_approvals.py` writes one, seeded, with one row per invoice. A row is `Approved` when `approved_by` is not empty and the invoice is not named in `labels.csv` as `missing_approval`; otherwise it is `Missing` with no approver and the label `missing_approval`. A row where the entering and approving placeholder user are the same gets the label `same_person`. The decision date is the invoice date plus 0 to 5 days, drawn from the seed; it does not depend on any label.

Labels at the pinned commit: the anomaly type `missing_approval` is only written for rows of `journal_lines`, not for `ap_invoices`. Check: `gh api "repos/mehmetsean/synthbiz/contents/src/synthbiz/anomalies.py?ref=5ce1ee1e0b555e52c168f271303bb99308a3eaa7" --jq .content | base64 -d | grep -n 'missing_approval\|b.label("journal_lines"'` prints the type at line 177 and the label call for journal lines at line 192. `tests/test_seed_approvals.py` checks it on generated data. So at this commit no invoice row is marked, and every invoice row with an approver is `Approved`; the `Missing` path is tested on hand-made rows only.

No real ledger, bank or company data is used or stored.
