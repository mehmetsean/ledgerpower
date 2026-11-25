# Changelog

## Unreleased

- Scaffold: pinned Python stack, license fields, local check and workflow.
- Power Platform CLI 2.16.1 pinned as a local .NET tool, .NET SDK pinned in `global.json`. Python packages installed with hashes, NuGet sources limited to nuget.org, CLI package signer checked.
- Solution project from `pac solution init`, with the NuGet package versions in the project file fixed.
- Pack and unpack round trip test with a defined normalization, and docs/local-limits.md with the result of each CLI command tried.
- ADR 1 (XML solution layout) and ADR 7 (CLI pinned as a local tool).
- Code component `AgingBuckets` (dataset template from `pac pcf init`): `aging.ts`, `view.ts`, `index.ts`, a fake context, unit, fast-check property and jsdom axe tests, ESLint, `tsc`, and the node targets in the Makefile wired into `make check` and the CI workflow. One bucket edge table in `tests/aging-cases.json`, checked in both languages.
- Docs: more detail on round trip normalization and on the order of the error text built in pac.py; git and perl in the prerequisites; npm package notices.
- Dataverse tables `tzk_vendor`, `tzk_invoice` and `tzk_approval`, two relationships and three security roles as solution files, written by `tools/gen_entities.py`. Currency column `tzk_amount` with integer `tzk_amountcents` beside it (`src/ledgerpower/money.py`). ADR 9.
- `ledgerpower.solutioncheck`: the first rule set for names, primary names, lookups, relationships and role rights, with one negative fixture per rule, a differential test and never-raises property tests. `make solution` runs it.
- A minimal model-driven app, site map and an invoice view that binds the component. The solution project references the component, and `make pack` builds the zip and checks it (`ledgerpower.zipcheck`).
- `tools/seed_approvals.py`, `ledgerpower.synthmap` (guarded CSV reader, placeholder users) and DATA.md with the pinned synthbiz commit.
- `ledgerpower.aging`, a Python version of the age buckets checked against `tests/aging-cases.json`, and a first demo page, `demo/index.html`, built by `tools/build_demo.py`.
- The license line in `component/package-lock.json` now matches `component/package.json`.
- CI and `make check` run `make solution` and `make pack`. `make pack` builds the solution zip with `dotnet build`, so it needs NuGet network access and runs npm inside the build.
- Fixes: exact decimal check in `money.py`, app module checks in `zipcheck.py`, repeated role privileges are a finding, build output paths are skipped by the doc path test, demo text names the payment rule and the data tag.
- Checker and data fixes: the Currency column maximum is 21474836.47, the same amount as the cents column. New checker rules for role kind, delete at any level, column type, repeated option values, cascade delete, app tables and app role ids. The zip check refuses repeated entry names, checks the app and site map root elements and the site map root component. The CSV reader drops a byte order mark, skips blank lines at the end and strips cells; dates must be `YYYY-MM-DD`; the demo refuses cents above the column maximum.
- A read-only API over the synthetic CSV files (`src/ledgerpower/api/`): a hand-written ASGI app with an API key, filters, paging and a plain JSON error shape, and a loopback server to run it.
- A hand-written Swagger 2.0 file and connector properties file in `connector/`, contract tests against the API, `ledgerpower.connectorcheck` with `make connector`, and ADR 3. No connector was created in any environment.
- The XML checkers read UTF-8 only, so a UTF-16 document type can no longer pass. New findings for an empty or repeated role id, a table the app leaves out, wrong money limits, option values compared as numbers, and cascade assignment.
- `tools/seed_approvals.py` refuses unsafe invoice ids, ids that differ only in case and a bad approver on an invoice marked missing. `tools/build_demo.py` refuses empty ids and bad or negative payment amounts.
- The connector checker reports references that point to nothing, keys beside `$ref`, paths without an operation or with unknown keys, missing or wrongly shaped responses and schema parts, blank publisher or stack owner, a `clearText` other than false and a `required` other than true. `required` may be the boolean true or the text "true"; the properties file keeps the text form that the CLI template writes.
- The loopback server caps open connections and the total time of a connection, closes quietly when a client leaves, sends no body for a HEAD request it cannot parse and leaves the query string out of its log. The app refuses the placeholder key from the README, and the data loader refuses an invoice whose vendor is not in the vendors file.
- The contract tests pin the base path, operations, parameters, status codes and response schemas of the Swagger file to the app, and the test validator refuses schema keys it cannot check. The round trip reads XML with the same UTF-8 only reader as the solution checker.
