# ledgerpower

A small Power Platform solution for accounts payable, kept as text in source control: a code component, a custom connector, an approval flow, Dataverse tables and Power Fx formulas. The aim is to run every part that a free local tool can run, and to label every part that needs a live environment as not run.

Status: nothing has been imported into a Power Platform environment, and no test or workflow signs in anywhere. Built so far:

- A solution project made by `pac solution init` (`solution/`), with the CLI pinned as a local .NET tool.
- A pack and unpack round trip test with a defined normalization (`tests/test_roundtrip_cli.py`).
- A code component for a dataset (`component/AgingBuckets`, TypeScript): it groups open invoices into five age buckets. Its tests ran locally in Node (jsdom) on a fake context: unit, property and accessibility. It was never loaded in a Power Platform app. A case file for the bucket edges is in `tests/aging-cases.json`.
- Dataverse tables `tzk_vendor`, `tzk_invoice` and `tzk_approval`, two relationships and three roles (clerk, approver, reader) as solution files. A script writes them (`tools/gen_entities.py`) and a checker reads them (`src/ledgerpower/solutioncheck.py`, run by `make solution`). The design is in [ADR 9](docs/adr/0009-dataverse-tables-and-cents.md). Nothing in an environment has read these files.
- A minimal model-driven app with a site map and an invoice view that binds the component. A test ties the view to the table files and the component manifest. Whether an environment accepts the binding is not known.
- The component is referenced by the solution project, and `make pack` builds the solution zip and checks it against the source folders (`src/ledgerpower/zipcheck.py`): no entry name repeats, the table, role and component names match, the app module and site map entries are there with the root elements `AppModule` and `AppModuleSiteMap`, and the app module and site map are root components. It also checks that the flow names in `customizations.xml`, the connection reference names and the flow and variable root components match the source, that each flow file in the zip has the same bytes as the source file, and that each variable definition file is there with its root element. It checks that the solution version and the component version in the zip are those of the file `VERSION` (the solution version with `.0` added) and that the solution description is the license notice. In the folders `AppModules`, `AppModuleSiteMaps`, `environmentvariabledefinitions` and `Workflows` of the zip, an entry that the source does not call for is a problem, and so is any entry whose name holds `\`, starts with `/` or has an empty, `.` or `..` part. Apart from the two versions, the description and the flow files, it compares names and root elements only, not the content of the files.
- Synthetic data tools: `tools/seed_approvals.py` writes a seeded approvals file from synthbiz output, with role ids mapped to placeholder users. [DATA.md](DATA.md) names the synthbiz commit, its license and the checks.
- A small read-only API over the synthetic CSV files (`src/ledgerpower/api/`): invoices with filters and paging, one invoice, one vendor and open invoices by age, behind an API key. It is a hand-written ASGI app on the standard library with a loopback server. It ran locally.
- A hand-written Swagger 2.0 file and a connector properties file (`connector/`), checked as text by `src/ledgerpower/connectorcheck.py` (`make connector`) and by contract tests against the API. No connector was created in any environment. The choice is in [ADR 3](docs/adr/0003-hand-written-swagger.md).
- An approval cloud flow as a solution file (`solution/src/Workflows/`) with two environment variable definitions and two connection references. It is written to start when an invoice at or above a threshold is created, ask one approver, refuse an answer sent from the address stored as the person who entered the invoice, and record the decision. It was never imported or run.
- Flow checks: a pinned copy of a workflow definition schema, extended here with two action types, and a checker with its own rules (`make flow`, rules in [docs/spec.md](docs/spec.md)). A function in the checker (`to_mermaid`) writes the flow as Mermaid diagram text (`tests/test_flowmermaid.py`). A small model (`src/ledgerpower/flowsim.py`) simulates the part of the flow language the flow uses; it is our reading, not the service. The design and limits are in [ADR 4](docs/adr/0004-flow-checker-and-model.md).
- Four Power Fx formulas as text (`formulas/`): days past due, bucket label, needs approval and a same-person check. A .NET test project (`powerfx/`) runs them on the open-source interpreter (`make fx`). The interpreter is not the runtime of an app, and no formula was used in one. The tests of the days and label formulas, of the component code and of the Python code read the case file `tests/aging-cases.json`. See [ADR 5](docs/adr/0005-powerfx-open-interpreter.md).
- A deployment settings file (`solution/deployment-settings.json`) that names the two environment variables and the two connection references of the solution, with empty values and connection ids. `src/ledgerpower/settings.py` builds and checks it (`make settings`). No import has read it.
- One version, in the file `VERSION`, stamped by `tools/stamp_version.py` (`make stamp`) into the solution file, the component manifest, `component/package.json`, its lock file and the Python package. `make version` fails when one of them differs. The solution description holds the license notice, and `make pack` checks that the zip carries the version and the notice. `info.version` in the Swagger file and `contentVersion` in the flow definition are separate API and flow versions: `make stamp` does not write them and `make version` does not check them.
- A planted defect benchmark (`benchmarks/planted.py`, `src/ledgerpower/mutate.py`, results in [docs/benchmark.md](docs/benchmark.md)).
- A first demo page, `demo/index.html`: synthetic open invoices in the five age buckets on four dates, no script, no outside request. It is built by `tools/build_demo.py` (`make demo`) from a Python version of the bucket logic (`src/ledgerpower/aging.py`). The built component is not mounted on it.
- [docs/local-limits.md](docs/local-limits.md): what each CLI command did offline on this setup.

Everything else in [docs/spec.md](docs/spec.md) is planned and not built.

Three labels are used in every doc, so a reader can see what was checked:

- Ran locally: the code ran on this machine.
- Checked as text: a parser or a rule checker read the file and nothing executed it.
- Written, not run yet: no local tool can run it.

## Planted defects

Rule coverage, not import coverage: on 22 defects that we planted to match the rules, the validators found 22 and the baseline (well formed files plus a successful pack) found 2; its pack never reads connector/ or the settings file, where 6 of the 22 were planted. On 2 more defects taken from documented solution import errors, the validators found 1 and the baseline found 0. The defects, the sources and the limits are in [docs/benchmark.md](docs/benchmark.md); `make bench` runs it again.

## Check it yourself

1. Install .NET SDK 11.0.100 or a later patch of the 11.0.1xx band (see `global.json`; roll forward is `latestPatch`) and uv. Install Node 22.12 or later with npm, plus git and perl (the `dashes` check uses both).
2. Install: `make setup` (it checks the Node version against `engines` in `component/package.json` first, then restores the CLI from NuGet, turns its telemetry off and checks that, then installs the npm packages into the component folder). Check the size with `du -sh component/node_modules`.
3. Run all checks: `make check`

`make check` runs ruff, `mypy --strict` on `src`, `tests`, `tools` and `benchmarks`, a check for dash characters, pytest with coverage (at least 90 percent, branch coverage on, for `src/ledgerpower`, `tools` and `benchmarks`), `make solution` (the table and role files are equal to a fresh run of the script, and the checker finds nothing), `make connector` (the two connector files give no finding), `make flow` (the flow file gives no finding), `make settings` (the deployment settings file gives no finding), `make version` (every stamped version equals the file `VERSION`), `make fx` (a locked NuGet restore, a `dotnet format` check and the Power Fx tests), the component checks (`make node-lint`, `make node-types`, `make node-test` and `make node-build`: ESLint, `tsc --noEmit`, vitest with a 90 percent coverage floor, and the component build), `make pack` (`dotnet build` of the solution project, then a check of the zip) and `make bench` (the planted defect benchmark again, with one pack for each planted copy, compared with the committed numbers). `make pack` needs network access to NuGet the first time, and the build runs npm inside `dotnet build` (`npm install` in `component/`). `make test` sets `CI=true`, so the round trip tests fail instead of skipping when dotnet is missing. Without `CI=true` they skip. The CI workflow runs `make node-version`, `setup`, `lint`, `types`, `dashes`, `test`, `solution`, `connector`, `flow`, `settings`, `version`, `fx`, `node-lint`, `node-types`, `node-test`, `node-build`, `pack` and `bench`. On a push to `main` of a public repository, the last step of the workflow uploads the packed zip as a build artifact; pull requests and a private repository skip that step, and the step has not run yet. `make setup` also installs synthbiz from its GitHub repository, so it needs network access and read access there; the tests that need it fail when `CI` is `true` and skip otherwise. `make fx` needs network access to nuget.org the first time. The check needs network access once, to restore the CLI, the NuGet packages and synthbiz. `make demo` rewrites `demo/index.html`; it is not part of `make check`, and `tests/test_demo.py` fails when the committed page differs from a fresh run.

All business data in this repo is synthetic and comes from synthbiz. The only file in the repo with values computed from it is the demo page, which holds totals. One third-party file, a schema, is stored with its own license. See [DATA.md](DATA.md).

## Check the flow on the model

After `make setup`, from the repo root, run `.venv/bin/pytest tests/test_flowsim.py --no-cov`. The tests run the flow file on the model for an invoice below, at and above the threshold, for approve, reject and timeout, for a failed Dataverse step and for an answer from the entering user. They show what the model does with the file, not what Power Automate does.

## Run the API on your machine

After `make setup`, from the repo root. The key is any text of 16 to 128 visible ASCII characters. Replace the placeholder in step 2 with your own text: the server refuses to start with the placeholder.

1. Write the synthetic data: `.venv/bin/synthbiz generate --seed 42 --months 12 --size small --anomaly-rate 0.02 --out data/csv`
2. Set the key: `export LEDGERPOWER_API_KEY=choose-your-own-long-key`
3. Start the server: `.venv/bin/python -m ledgerpower.api.serve --data data/csv`
4. In a second terminal, run the command of step 2 again.
5. In that terminal, ask for the open invoices by age: `curl -H "X-API-Key: $LEDGERPOWER_API_KEY" "http://127.0.0.1:8000/aging?as_of=2025-06-30"`

If port 8000 is taken, add `--port 0` to step 3 and use the address it prints. The server listens on 127.0.0.1 only and has no TLS. It holds a limited number of connections and cuts off slow ones (see [SECURITY.md](SECURITY.md)). A request line that the server cannot parse, a line that is too long, or 100 or more header lines get 400, 414, 431 or 505 with the error shape and the code `bad_request`; these answers are not listed in the Swagger file. A request line that is empty or holds only whitespace is closed with no answer. The server does not use a request body; SECURITY.md gives the size it reads and drops. The access log shows the method, the path and the status, without the query string.

## Limits

- A zip that packs can still fail on import. Nothing here has been imported.
- No connector was created. The Swagger file was not checked against the Swagger 2.0 specification by any tool, Spectral included, and its host is a placeholder.
- The connector files are not part of the solution zip. See ADR 3.
- The table, relationship, role, app, view, flow and variable files are written by a script or by hand. The round trip covers every file in `solution/src`, and the component is added to the zip by the project file at build time, so it is not part of the round trip.
- The flow was never imported, turned on or run. A passing check does not show that Power Automate accepts the file: the schema was extended here, and several names in the file were not checked against any source (ADR 4).
- The same-person rule compares the responder email with the text column `tzk_enteredby`, which a person with write on invoices can change.
- The approval is not a real control. The clerk role has create and write on `tzk_invoice` ([ADR 9](docs/adr/0009-dataverse-tables-and-cents.md)), and the flow is written to start only when a row is created. So the role files let a person with that role create an invoice below the threshold and raise the amount later with no approval, set the status to Approved by hand with no approval row, and raise the amount while an approval is pending, or after it, and still leave the invoice Approved. An invoice that the flow sets back to Open (for example after a timeout, an answer from the entering user or a failed step) gets no new approval from this flow. The condition reads only `tzk_amountcents`: `tzk_amount` is a separate column and nothing in these files keeps the two equal. The approver role has write on `tzk_invoice` and create and write on `tzk_approval`, so a person with that role can set the status by hand and add or change approval rows. The rows are not proof of an approval.
- The flow puts no amount column and no vendor column into the approval request. Its title is the invoice name, and its details are the entering user and one fixed sentence, so the request text does not show the approver the amount or the vendor.
- Text that a user types (`tzk_name`, `tzk_enteredby`) goes into the approval title and details, so a clerk could put misleading text or links in front of the approver (rendering not verified).
- The flow compares the responder only with `tzk_enteredby`, never with the approver address variable (`tzk_approveremail`), so an answer from another responder counts.
- The element that binds the component to the invoice view was written from our reading of the format. No tool reads it.
- `pac solution pack` and `dotnet build` print a warning that the app module, the site map and the two environment variables are root components "not defined in customizations". Their files are in the zip and the round trip keeps them; what the warning means for an import is not known.
- The Power Fx formulas ran on the open-source interpreter only. It is not the runtime of an app. The test project sets the time zone to UTC and the culture to invariant; in tests, the zone `America/New_York` changed a day count and the culture `tr-TR` changed a text comparison (ADR 5). `SamePersonCheck` compares text and is not a control.
- The demo page uses a Python version of the bucket logic. The built component is not mounted in a page or in an app.
- The CLI rows in docs/local-limits.md marked "observed once, not reproduced by a script" were typed by hand once.
- The CI branch that runs on `ubuntu-latest` (setup-uv, setup-dotnet, setup-node and the upload of the zip) has never run. See [docs/local-limits.md](docs/local-limits.md).
- The CLI was tried on one machine only, with one version. See [docs/local-limits.md](docs/local-limits.md).

Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance. The approval example is an illustration on synthetic data, not a control design for any real company, and its output is an analysis.

Not affiliated with Microsoft. Third-party tools keep their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Outside code contributions are not accepted. Bug reports by issue are fine.
