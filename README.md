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

1. Install .NET SDK 11.0.100 or a later patch (see `global.json`), uv, Node 22.22.2 or later with npm, git and perl. [docs/setup.md](docs/setup.md) has the details.
2. Run `make setup`. It needs network access to nuget.org, PyPI, the npm registry and GitHub.
3. Run `make check`.

`make check` runs ruff, `mypy --strict` on `src`, `tests`, `tools`, `benchmarks` and `scripts`, a check for dash characters, pytest with coverage (at least 90 percent, for `src/ledgerpower`, `tools`, `benchmarks` and `scripts`), the file checkers, the Power Fx tests, the component lint, types, tests and build, the demo check, both benchmarks, the zip build with its check, and the README numbers. The CI workflow runs `make node-version`, `setup`, `lint`, `types`, `dashes`, `test`, `solution`, `connector`, `flow`, `settings`, `version`, `fx`, `node-lint`, `node-types`, `node-test`, `node-build`, `demo-check`, `node-bench`, `pack`, `bench` and `readme`. These checks ran once on one macOS machine (no log in the repo; repeat with `make check`) and in the workflow, which runs on `ubuntu-latest` only (check: `gh run list --workflow ci --limit 5`).

## Design

[docs/design.md](docs/design.md) has the problem, the options, the trade-offs and the complexity. Decisions are in [docs/adr](docs/adr/). The full plan and the checker rules are in [docs/spec.md](docs/spec.md).

## Limits

[docs/local-limits.md](docs/local-limits.md) has the detail of each line under "Limits in detail".

- Nothing here has been imported, and a zip that packs can still fail on import. Check: `grep -n import Makefile` prints nothing, so no make target imports the zip.
- No connector was created, and no tool checked the Swagger file against its specification. Check: `grep -rln 'connector create' src tests` lists only the proof script and its tests.
- The solution files were written by a script or by hand, not exported from an environment. Check: `make solution` runs `tools/gen_entities.py --check` and then `ledgerpower.solutioncheck`.
- The flow never ran. The flow model and `to_mermaid` are our reading of the format. Check: `.venv/bin/pytest tests/test_flowsim.py --no-cov` runs the flow file on the local model only.
- The approval is not a real control: the roles let a person change amounts, statuses and approval rows around it. Check: `.venv/bin/pytest tests/test_control_limits.py --no-cov -k role`.
- The approval request shows no amount and no vendor, and it carries text that a user typed. Check: `.venv/bin/pytest tests/test_control_limits.py --no-cov -k "approval_request or typed_columns"`.
- The same-person rule compares text that a writer can change, and an answer from any other responder counts. Check: `.venv/bin/pytest tests/test_control_limits.py --no-cov -k another_responder`.
- The Power Fx formulas ran on the open-source interpreter only, not in an app. Check: `make fx` runs them on `Microsoft.PowerFx.Interpreter`.
- The component was not tested inside an app host. Check: `cd component && npm test` runs every component test in jsdom, none in an app host.
- `make version` does not check the API version in the Swagger file or the flow version. Check: `.venv/bin/pytest tests/test_stamp_version.py --no-cov -k not_stamped`.
- The CLI was tried on one machine with one version. Check: `dotnet tool list` prints the one pinned CLI version. The machine is described in docs/local-limits.md, and no script checks it.

All business data is synthetic and comes from synthbiz; see [DATA.md](DATA.md). One third-party schema file is stored with its own license.

Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance. The approval example is an illustration on synthetic data, not a control design for any real company, and its output is an analysis.

Third-party tools keep their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Report security problems as [SECURITY.md](SECURITY.md) says.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Outside code contributions are not accepted. Bug reports by issue are fine.
