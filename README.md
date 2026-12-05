# ledgerpower

A small Power Platform solution for accounts payable, kept as text in source control, with local checks for each part and a plain label on what never ran.

Status: nothing has been imported into a Power Platform environment, and no test or workflow signs in anywhere. Not affiliated with Microsoft.

![Demo page on a desktop screen: a table of the steps of one approval run, labeled simulated locally, not a flow run, on synthetic data](docs/screenshots/simulated-run-desktop.png)

<img src="docs/screenshots/simulated-run-phone.png" alt="The same simulated run page on a phone screen, with the input invoice and the result of each step" width="260">

## The problem

A Power Platform solution kept as text can look fine and still be broken: well formed files and a successful pack do not catch a file that breaks a rule, and the pack never reads the connector or the settings file. Without an environment, a reader also cannot tell which parts ever ran. This repo holds one small accounts payable solution and checkers for its files, and labels each part as Ran locally, Checked as text, or Written, not run yet. `make bench` shows it: the baseline finds none of the connector and settings defects in docs/benchmark.md.

## What was measured

- Planted defects: copies of the solution, each with one defect, run through the validators and through a baseline (well formed files plus a successful pack). Command: `make bench`; results in [docs/benchmark.md](docs/benchmark.md).
- Whether the age-bucket code gives the same totals as a plain filter per bucket, and the size of the production bundle of the component. Commands: `make node-bench` and `make readme`.
- The open invoices and their total on one day in the synthetic data. Command: `make readme`.

## The result

`make readme` recomputes the numbers in this README and fails on a difference or on an unchecked number with digits (code blocks, code spans, link addresses, ADR labels, the src and width attributes of images, and list numbers are not read).

- Rule coverage, not import coverage: on 22 defects that we planted to match the rules, the validators found 22 and the baseline (well formed files plus a successful pack) found 2; its pack never reads connector/ or the settings file, where 6 of the 22 were planted. On 2 more defects taken from documented solution import errors, the validators found 1 and the baseline found 0. The rule defects were written to hit a rule, so a high count is expected by construction. The documented changes were written by us from the pages, and whether the service reports those errors for them was never run. The pages are linked in docs/benchmark.md.
- The production bundle of the component is 5418 bytes.
- `buildBuckets` and a filter per bucket give the same totals on 1000, 10000 and 100000 synthetic rows. Times are recorded in [docs/benchmark.md](docs/benchmark.md) and are not checked again.
- In the synthetic data (seed 42), 23 invoices are open on 2025-06-30, with a total of 70,353.22 USD. The demo page uses the same open-invoice rule, so `make readme` shows that this README matches the code, not that the rule is right.
- Not shown: whether Power Platform imports or rejects any of these files. Nothing here has been imported.

## What is in the repo

- A code component, `AgingBuckets` (TypeScript), that groups open invoices into 5 age groups.
- Dataverse files for 3 tables, 2 relationships and 3 security roles, with a small model-driven app.
- A custom connector (Swagger 2.0) with a read-only API over synthetic data.
- An approval cloud flow with 2 environment variables and 2 connection references.
- 4 Power Fx formulas as text, with test cases.
- Checkers for these files, a packed solution zip, and a [proof script](docs/proof.md) for a real environment that has never been run against one.

It is meant for developers and BI engineers who want a compact layout for a solution in source control, and for trainers who need an example with synthetic data and a list of what was not run.

## Quickstart

No install and no sign-in. You need git and Python 3.12 or later. Open the file `demo/index.html` in a browser, then run these from the repo root:

```
PYTHONPATH=src python3 -m ledgerpower.proof.run --dry-run
PYTHONPATH=src python3 -m ledgerpower.solutioncheck solution/src
PYTHONPATH=src python3 -m ledgerpower.connectorcheck connector/apiDefinition.swagger.json connector/apiProperties.json
```

The first prints every command the proof script would run, with sample values, and runs none of them. The other two read the solution and connector files.

## What was checked

| Label | Meaning | Parts |
| --- | --- | --- |
| Ran locally | The code ran on this machine | Solution pack and unpack, the zip build, the component in Node (jsdom) and on the demo page, the API on a loopback socket, the Power Fx formulas on the open-source interpreter, the checkers, the flow model, the benchmarks, the proof script as a dry run and with fakes |
| Checked as text | A parser or a rule checker read the file and nothing executed it | Table, role, app and view files, the Swagger and connector properties files, the flow file, environment variable definitions, connection references, the deployment settings file |
| Written, not run yet | Never run; no local tool can run it | Import and publish, the component inside an app, role enforcement, the connector in an environment, a flow run and its approval, the proof script against an environment |

[docs/local-limits.md](docs/local-limits.md) has one row per part and the result of each CLI command tried.

## How to check

1. Install .NET SDK 11.0.100 or a later patch (see `global.json`), uv, Node 22.12 or later with npm, git and perl. [docs/setup.md](docs/setup.md) has the details.
2. Run `make setup`. It needs network access to nuget.org, PyPI, the npm registry and GitHub.
3. Run `make check`.

`make check` runs ruff, `mypy --strict` on `src`, `tests`, `tools`, `benchmarks` and `scripts`, a check for dash characters, pytest with coverage (at least 90 percent, for `src/ledgerpower`, `tools`, `benchmarks` and `scripts`), the file checkers, the Power Fx tests, the component lint, types, tests and build, the demo check, both benchmarks, the zip build with its check, and the README numbers. The CI workflow runs `make node-version`, `setup`, `lint`, `types`, `dashes`, `test`, `solution`, `connector`, `flow`, `settings`, `version`, `fx`, `node-lint`, `node-types`, `node-test`, `node-build`, `demo-check`, `node-bench`, `pack`, `bench` and `readme`. These checks ran on one macOS machine. The setup steps of the workflow for a public repository have not run yet.

## Design

[docs/design.md](docs/design.md) has the problem, the options, the trade-offs and the complexity. Decisions are in [docs/adr](docs/adr/). The full plan and the checker rules are in [docs/spec.md](docs/spec.md).

## Limits

- A zip that packs can still fail on import. Nothing here has been imported.
- No connector was created. No tool checked the Swagger file against the Swagger 2.0 specification, and its host is a placeholder. The connector files are not part of the solution zip ([ADR 3](docs/adr/0003-hand-written-swagger.md)).
- The solution files are written by a script or by hand, not exported from an environment. The element that binds the component to the invoice view was written from our reading of the format.
- The flow was never imported, turned on or run. The flow model and the function that writes its diagram text (`to_mermaid`) are our reading of the format, not the service.
- The same-person rule compares the responder email with the text column `tzk_enteredby`, which a person with write on invoices can change.
- The approval is not a real control. The clerk role has create and write on `tzk_invoice` ([ADR 9](docs/adr/0009-dataverse-tables-and-cents.md)), and the flow is written to start only when a row is created. So the role files let a person with that role create an invoice below the threshold and raise the amount later with no approval, set the status to Approved by hand with no approval row, and raise the amount while an approval is pending, or after it, and still leave the invoice Approved. An invoice that the flow sets back to Open (for example after a timeout, an answer from the entering user or a failed step) gets no new approval from this flow. The condition reads only `tzk_amountcents`: `tzk_amount` is a separate column and nothing in these files keeps the two equal. The approver role has write on `tzk_invoice` and create and write on `tzk_approval`, so a person with that role can set the status by hand and add or change approval rows. The rows are not proof of an approval.
- The flow puts no amount column and no vendor column into the approval request. Its title is the invoice name, and its details are the entering user and one fixed sentence, so the request text does not show the approver the amount or the vendor.
- Text that a user types (`tzk_name`, `tzk_enteredby`) goes into the approval title and details, so a clerk could put misleading text or links in front of the approver (rendering not verified).
- The flow compares the responder only with `tzk_enteredby`, never with the approver address variable (`tzk_approveremail`), so an answer from another responder counts.
- The Power Fx formulas ran on the open-source interpreter only, which is not the runtime of an app. `SamePersonCheck` compares text and is not a control.
- The component was not tested inside an app host. The demo page uses a fake context.
- `info.version` in the Swagger file and `contentVersion` in the flow definition are separate API and flow versions: `make stamp` does not write them and `make version` does not check them.
- The CLI was tried on one machine only, with one version.

All business data is synthetic and comes from synthbiz; see [DATA.md](DATA.md). One third-party schema file is stored with its own license.

Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance. The approval example is an illustration on synthetic data, not a control design for any real company, and its output is an analysis.

Third-party tools keep their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Report security problems as [SECURITY.md](SECURITY.md) says.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Outside code contributions are not accepted. Bug reports by issue are fine.
