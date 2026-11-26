# ledgerpower spec (v0.1)

Status: v0.1 is in progress. Built: the repository scaffold, the approval cloud flow file with two environment variable definitions and two connection references, a check of the flow against a workflow definition schema, the flow file checker, a model that simulates the part of the flow language the flow uses, the pinned Power Platform CLI as a local .NET tool, `pac solution init`, the pack and unpack round trip test, docs/local-limits.md, the `AgingBuckets` code component, the Dataverse tables, relationships and roles with the script that writes them, a minimal model-driven app with an invoice view that binds the component, the solution file checker, the packed zip check, the seeded approvals tool, a Python version of the age buckets, the read-only API with a loopback server, the Swagger 2.0 file and connector properties file, the connector file checker, and a first demo page that uses a Python port of the bucket logic, not the mounted component bundle. No connector was created and no flow ran in any environment. Every other part named here is planned and not built, and a sentence in the present tense about such a part describes the plan. Facts about third-party tools were read on 2026-11-25 and are dated where they appear.

## Problem

Most Power Platform work lives in a browser designer, so most example projects are screenshots plus an exported zip. A reader cannot see how the parts fit, cannot run a test, and cannot tell what was ever checked. ledgerpower is planned to keep every part as text in source control, so a reader can see how the parts fit, run a test, and tell what was checked.

ledgerpower is planned to be a small Power Platform solution for accounts payable, kept as text in source control: a code component, a custom connector with its API, an approval flow, Dataverse tables and security roles, Power Fx formulas, and the files a release needs. Every part that a free local tool can build or test is planned to be built and tested on a laptop. Every part that needs a live environment is planned to be written, checked as text and labeled.

Three labels are used everywhere in this repo:

- "Ran locally": the code ran on this machine. The README is planned to say on what (Node, a browser, the open-source Power Fx interpreter, a local web server). Today the .NET CLI, the component tests (Node, jsdom), the Python checkers and tools, the flow model, and the API on a loopback socket ran.
- "Checked as text": a parser or a rule checker read the file. Nothing executed it.
- "Written, not run yet": no local tool can run it.

The first section of the README says that nothing has been imported into a Power Platform environment yet. That line is planned to change only after the proof run below.

## User

- Developers and BI engineers who want a compact, checkable layout for a solution in source control.
- Trainers who need an example with known synthetic data and an honest list of what was not run.
- Teams who want to use the pattern commercially (license section below).

## Business case used in the example

Vendor invoices at or above a threshold need a second person to approve them before payment. The person who entered an invoice may not approve it. Open invoices are shown by age. The files in this repo do not enforce this rule as a control (see Honest limits).

## Scope (v0.1)

1. A solution project that the Power Platform CLI packs into a zip and unpacks again on macOS, with a round trip test.
2. A code component in TypeScript, `AgingBuckets`: a dataset component that groups open invoices into Current, 1 to 30, 31 to 60, 61 to 90 and over 90 days past due, with a total per bucket, and a table a keyboard and a screen reader can use.
3. Dataverse tables as solution files: `tzk_vendor`, `tzk_invoice`, `tzk_approval`, one to many relationships, one choice column for status, three security roles (clerk, approver, reader), and a minimal model-driven app with one view that binds the component (plain XML under AppModules, AppModuleSiteMaps and Entities).
4. A custom connector: a Swagger 2.0 definition and a properties file for a small read-only API over the synthetic data. Built: the two files in `connector/` and the API in `src/ledgerpower/api/` with tests. No connector was created from them.
5. A Power Automate cloud flow definition: when an invoice row is created at or above the threshold, start an approval, write the decision to `tzk_approval`, update the invoice status, and take a failure path when a step fails. Built: the flow file in `solution/src/Workflows/`, which was never imported or run (ADR 4).
6. Power Fx formulas kept as text with test cases, run by the open-source interpreter.
7. Release files: environment variable definitions, connection references, a deployment settings file, version stamping, and CI that packs the solution and keeps the zip as a build artifact. Built: the two variable definitions and two connection references that the flow needs, and the packing step in CI. The rest is planned.
8. A proof script and a click list that the repo owner can run once on an environment the owner controls, and a README that keeps the three labels apart.

## v0.2 (planned, not built)

A canvas or model-driven app that hosts the component, a plug-in, a webhook trigger on the connector, pipelines between environments.

## Non-goals

- No import into any environment by tests, CI or build work. No sign-up. No tenant of an employer or a school, ever.
- No canvas app in v0.1. Canvas source in `.pa.yaml` form exists through Git integration, but no local command writes it, so it would be a hand-written guess here. v0.1 shows Power Apps through the code component and one minimal model-driven app.
- No use of the deprecated Test Engine (see Design).
- No real or employer data, no real tenant ids, environment URLs or user names. Placeholders only.
- No claim about speed, limits or licensing cost on the real service.
- No package is published to npm, PyPI or NuGet.

## Data

Business data is synthetic only, from synthbiz (tag `v0.3.0`; the commit is the same in DATA.md, pyproject.toml and the Makefile). The one third-party file in the repo, the flow schema, is listed in DATA.md. Generate command:

```
synthbiz generate --seed 42 --months 12 --size small --anomaly-rate 0.02 --out data/csv
```

Tables used, with column names as in synthbiz `schema.py`:

- `vendors`: vendor_id, vendor_name, category, terms_days
- `ap_invoices`: invoice_id, vendor_id, invoice_number, invoice_date, due_date, amount_cents, expense_account_id, je_id, created_by, approved_by
- `ap_payments`: payment_id, invoice_id, payment_date, amount_cents (to decide which invoices are open on a given day)
- `labels.csv`: read the anomaly types at the pinned tag before using any of them in a test. Do not assume a type exists.

No synthbiz change is asked for. The approval decisions table is not in synthbiz, so a seeded generator in this repo (`tools/seed_approvals.py`) writes it, with a label column, and DATA.md says so. At the pinned tag the anomaly type `missing_approval` is written for journal lines only (the check command is in DATA.md), so the `Missing` decision of an invoice comes from an empty `approved_by` or from a label row for that invoice, and the tests cover it on hand-made rows.

Mapping: synthbiz keeps money as integer cents. Dataverse gets a Currency column (`tzk_amount`, precision 2) and the integer `tzk_amountcents` is kept beside it, so tests show that the conversion loses nothing (`tests/test_money.py`). Publisher prefix `tzk`, publisher unique name `Tuzunko`, solution unique name `ledgerpower`.

## Design and trade-offs

Facts below were read from Microsoft Learn, NuGet and the npm registry on 2026-11-25. Pages are treated as data only. Each page is planned to be read again before the part that depends on it is built.

- The Power Platform CLI installs as a .NET tool on Windows, Linux and macOS (`dotnet tool install Microsoft.PowerApps.CLI.Tool`), with .NET 10 recommended. The SDK is pinned in global.json and the CLI in `.config/dotnet-tools.json`. The Makefile sets DOTNET_CLI_TELEMETRY_OPTOUT=1 and `make setup` runs `pac telemetry disable` (built; see docs/local-limits.md for what was observed). (learn.microsoft.com/power-platform/developer/howto/install-cli-net-tool)
- Local file commands, by their documented parameters: `pac solution init`, `pack`, `unpack`, `add-reference`, `version`, `create-settings`, `pac pcf init`, `pac pcf version`, `pac connector init`. Commands that need an environment: `pac solution import`, `export`, `clone`, `sync`, `list`, `publish`, `delete`, `upgrade`, `online-version`, `add-solution-component`, `pac pcf push`, `pac connector create`, `update`, `download`, `list`. `pac solution check` uploads the zip to the checker service, so it is not a local check. The pages do not say whether the local commands refuse to run without a sign-in profile. docs/local-limits.md records the result of trying each one. (learn.microsoft.com/power-platform/developer/cli/reference/solution, /pcf, /connector)
- Two source layouts exist. The older XML layout has `Other/Solution.xml` and `Other/Customizations.xml` and is what `pac solution init` and `unpack` write. The YAML layout (`solutions/<name>/solution.yml`, `publishers/`, component folders) is what Git integration and `pac solution clone` write, and needs CLI 2.4.1 or later. The reference table says the `modernflows/` folder and canvas app source are supported in the YAML layout only. Cloud flows themselves live in the older XML layout too, as `Workflows/<Name>-<GUID>.json` plus a `<Workflow>` element with Category 5. In the source of this repo that element is in a `.data.xml` file beside the JSON file (ADR 4). The same page warns that a pack that succeeds does not show that the import succeeds. (learn.microsoft.com/power-platform/alm/solution-source-control-yaml-format, /solution-packager-tool)
- Code components: `pac pcf init --template dataset`, `npm run build` (pcf-scripts validates the manifest, runs ESLint, bundles with webpack), `npm start watch` (a local test harness in the browser). pcf-scripts 1.51.1 (npmjs.com/package/pcf-scripts/v/1.51.1) needs Node 20 or later and ships no test runner for component code. The harness does not support web API calls, dataset paging, sorting and filtering, navigation and utility calls, choice and lookup metadata, or model-driven specifics. It loads a CSV by hand on every reload. (learn.microsoft.com/power-apps/developer/component-framework/implementing-controls-using-typescript, /debugging-custom-controls)
- Custom connectors need OpenAPI 2.0. Version 3.0 is not supported. The file must be under 1 MB, header names and values must be ASCII, and when several security definitions exist the first one is used. (learn.microsoft.com/connectors/custom-connectors/define-openapi-definition)
- A deployment settings file has `EnvironmentVariables` (SchemaName, Value) and `ConnectionReferences` (LogicalName, ConnectionId, ConnectorId). `pac solution create-settings` writes it from a zip or a folder, and `pac solution import --settings-file` reads it. (learn.microsoft.com/power-platform/alm/conn-ref-env-variables-build-tools)
- Power Fx: `Microsoft.PowerFx.Interpreter` 1.8.1 on NuGet (nuget.org/packages/Microsoft.PowerFx.Interpreter/1.8.1), MIT, targets .NET Standard 2.0. It evaluates formulas in process with no service.
- Test Engine: deprecated in April 2026 in favor of Playwright samples. `pac test run` is marked deprecated and needs an environment id and a tenant id. It is not used. (learn.microsoft.com/power-platform/important-changes-coming, /developer/cli/reference/test)
- Free environments: since 2026-11-15, signing up for the Power Apps Developer Plan no longer creates a developer environment. Unmanaged developer environments are suspended from 2026-12-15 and deleted from 2027-01-15. Managed developer environments need a premium license. Standard trial environments stay: 30 days, one extension of 30 days, deleted after that, cannot be backed up or copied. A work account gives the full trial; a consumer account cannot open the admin center. (learn.microsoft.com/power-platform/important-changes-coming, /admin/trial-environments)

Choices (the design is planned and not built unless marked built):

- Solution layout. (a) YAML layout written by hand: it holds cloud flows, but no local command creates it, so every file would be a guess. (b) Built: start from `pac solution init` (XML layout with a `.cdsproj`, built with `dotnet build`, the component added with `pac solution add-reference`). The flow is in `solution/src/Workflows/` as a solution-aware cloud flow, in the layout that `pac solution unpack` wrote, and is packed in the zip. A spike with the YAML layout is recorded in ADR 0001 (built); nothing depends on it.
- Code component. (a) React with platform libraries. (b) Built: a standard dataset component with plain DOM code. Less code to explain, no framework version to track, a small bundle. Three files: `aging.ts` (pure function), `view.ts` (model to DOM), `index.ts` (the four lifecycle methods and nothing else).
- Component tests and demo. The harness cannot be scripted and forgets its CSV, so it is a manual check only. Built: unit tests with vitest and jsdom on `aging.ts`, `view.ts` and the lifecycle (with a small typed fake of the context that covers only what the component reads). Planned: a static demo page that mounts the same built class with that fake and synthbiz rows.
- Connector definition. (a) Generate OpenAPI 3 from the API code and convert it. (b) Built: the Swagger 2.0 file is written by hand, the API is a hand-written ASGI app on the Python standard library, and contract tests validate its responses against the schema in the file with a small validator in `tests/contract.py` (ADR 3).
- Flow checks. No local runtime for cloud flows is used here. Built: a JSON Schema check of the definition, a static checker, and a small simulator of the subset the flow uses (trigger condition, `runAfter`, Compose and eleven expression functions: `if`, `equals`, `greaterOrEquals`, `or`, `toLower`, `coalesce`, `concat`, `parameters`, `actions`, `outputs` and `triggerOutputs`). The flow has no condition action, so the simulator has none. The simulator is our reading of the workflow rules and is labeled as a model in the test names of `tests/test_flowsim.py` and in the README (ADR 4).
- Power Fx. (a) Reimplement the formulas in another language and call that a test. (b) Planned choice: run the real formulas on the open-source interpreter from a small .NET test project. The interpreter is not the canvas or Dataverse runtime, so data functions, navigation and delegation are out of scope and listed.
- Toolchains. Three are planned on purpose: Node (component), Python (API, checkers, synthbiz), .NET (the CLI and Power Fx). Each is behind one Makefile target. The cost is a longer setup, which `make setup` covers. A docs/setup.md is planned.
- CLI version. Pinned as a local .NET tool in `.config/dotnet-tools.json` and restored with `dotnet tool restore`, so CI and laptops use the same version.

## What is checked locally, against what, and what never ran on the service

| Part | Local status | Checked against |
| --- | --- | --- |
| Solution pack and unpack | Ran locally with the CLI on macOS | Round trip: pack, unpack to a temp folder, compare file lists and normalized content |
| Import, publish, dependency resolution, solution checker | Never run | Proof script only |
| Component logic and rendering | Ran locally (Node, jsdom) | Unit, property and accessibility tests |
| Component manifest | Ran locally (`pcf-scripts build` validates it) | The build fails on a bad manifest |
| Component inside a model-driven or canvas app, real dataset paging and sorting | Never run | Proof step and screenshots |
| Table, column, relationship and role files | Checked as text | `make solution`: the script that writes them in check mode and the local validator (rules below). No Dataverse reads them |
| Model-driven app, site map, invoice view and the component binding | Checked as text | `tests/test_app_files.py` ties them to the table files and the component manifest. The element that binds the component to the view is our reading of the format and no tool read it |
| Packed zip with tables, roles, app, component, flow and variables | Ran locally (`dotnet build`, then `make pack` checks the zip) | `src/ledgerpower/zipcheck.py` compares the zip with the source folders: names, root elements and, for flow files, bytes. It reports an entry that the source does not call for if its name starts with `AppModules/`, `AppModuleSiteMaps/`, `environmentvariabledefinitions/` or `Workflows/` (any case, `\` read as `/`, a leading `/` ignored). Extra entries elsewhere are not reported |
| Role enforcement, row ownership, sharing | Never run | Proof step with two users, if the trial allows two |
| Swagger 2.0 definition, properties file and API | Files checked as text; API ran locally | `make connector` (own rules), contract tests that call the app in process, and tests over a loopback socket. Spectral is not used (ADR 3) |
| Connector created in an environment, connection, a real call | Never run | Proof step; needs a reachable host (see Honest limits) |
| Flow definition | Checked as text; simulated locally as a model | `make flow` (schema and own rules) and the simulator cases in `tests/test_flowsim.py` |
| Flow run, approval email or Teams card, retries, throttling | Never run | Proof step |
| Planned: Power Fx formulas | Ran locally on the open-source interpreter | Case tables shared with the TypeScript and Python code |
| Formulas inside an app or a Dataverse formula column | Never run | Not in v0.1 |
| Environment variable definitions and connection references | Checked as text. Packed by the CLI | `make flow` ties the flow to them and `make pack` checks that the zip holds them |
| Planned: Deployment settings file | Checked as text; `create-settings` ran locally (docs/local-limits.md) | Cross-reference checker |

docs/local-limits.md holds this table plus the result for every CLI command tried.

## Modules and typed public APIs (built: the TypeScript part, `api/`, `solutioncheck.py`, `connectorcheck.py`, `flowcheck.py`, `flowschema.py`, `flowsim.py`, `zipcheck.py`, `aging.py`, `money.py` and `synthmap.py`; the rest is planned)

TypeScript (`component/AgingBuckets/`, `strict` on, no `any`):

- `aging.ts`: `interface Invoice { id: string; vendor: string; dueDate: string; amountCents: number }`; `interface Bucket { key: BucketKey; label: string; count: number; totalCents: number }`; `function isDay(text: string): boolean`; `function bucketFor(daysPastDue: number): BucketKey`; `function daysPastDue(dueDate: string, asOf: string): number`; `function buildBuckets(rows: readonly Invoice[], asOf: string): Bucket[]`.
- `view.ts`: `function render(container: HTMLElement, buckets: readonly Bucket[], labels: Labels, skipped?: number): void` and `function renderMessage(container: HTMLElement, text: string): void`.
- `index.ts`: `class AgingBuckets implements ComponentFramework.StandardControl<IInputs, IOutputs>`, with a constructor argument for the clock (default: the system time).

Python (`src/ledgerpower/`, `mypy --strict`):

- `api/app.py` (built): `def create_app(data_dir: Path) -> ASGIApp`. Routes: `GET /invoices` (filters: status, min_amount_cents, vendor_id; paging: page, and page_size up to 100), `GET /invoices/{invoice_id}`, `GET /vendors/{vendor_id}`, `GET /aging?as_of=`. The API key is sent in the `X-API-Key` header and read from `LEDGERPOWER_API_KEY` (16 to 128 visible ASCII characters; the app refuses to start without it, or with the placeholder text from the README). A missing or wrong key gives 401, compared as SHA-256 digests in constant time. Errors have the shape `{"error": {"code", "message"}}`. A method other than GET on a known route gives 405.
- `api/data.py` (built): `def load_store(data: Path) -> Store`, which reads the three CSV files once with strict checks. The `vendor_id` of every invoice must be written exactly as in `vendors.csv`. Payment rows match invoice ids in any case, and a payment for an unknown invoice changes nothing.
- `api/serve.py` (built): `def make_server(app: ASGIApp, port: int, connections: int = MAX_CONNECTIONS) -> ThreadingHTTPServer`, on 127.0.0.1 only, with a cap on open connections and a total time limit per connection (numbers in SECURITY.md). A request line that cannot be parsed, a line that is too long, or 100 or more header lines get 400, 414, 431 or 505 in the error shape with code `bad_request`, with no body for HEAD; these answers are not in the Swagger file. A request line that is empty or holds only whitespace is closed with no answer. The server does not pass a request body to the app: after its answer it reads and drops what the client still sends, up to a limit (number in SECURITY.md). The access log leaves out the query string.
- `solutioncheck.py` (built): `@dataclass(frozen=True) class Finding(file: str, rule: str, message: str)`; `def check_solution(root: Path) -> list[Finding]`.
- `zipcheck.py` (built): `def check_zip(archive_path: Path, source: Path, manifest: Path) -> list[str]`.
- `aging.py` (built): `def build_buckets(rows: Iterable[tuple[date, int]], as_of: date) -> list[Bucket]`, with `bucket_for` and `days_past_due`. A Python version of `aging.ts` that `tests/aging-cases.json` and hypothesis tests check.
- `money.py` (built): `def cents_to_amount(cents: int) -> Decimal` and `def amount_to_cents(amount: Decimal) -> int`.
- `synthmap.py` (built): `def read_rows(path: Path, columns: Sequence[str]) -> list[dict[str, str]]` and `def placeholder_user(role: str) -> str`.
- `tools/` (built, not part of the package): `gen_entities.py` writes the table, relationship and role files, `seed_approvals.py` writes the approvals file and `build_demo.py` writes the demo page.
- `connectorcheck.py` (built): `def check_connector(definition: Path, properties: Path) -> list[Finding]`.
- `flowcheck.py` (built): `def check_flow(path: Path, solution_root: Path) -> list[Finding]`; `def check_workflows(solution_root: Path) -> list[Finding]`; `def to_mermaid(path: Path) -> str`, which raises `FlowError` for a file that the simulator cannot load.
- `flowschema.py` (built): `def schema_errors(definition: object) -> list[str]`, at most 20 entries.
- `flowsim.py` (built): `def evaluate(expression: str, scope: Mapping[str, object]) -> object`; `def run(definition: Mapping[str, object], trigger_body: Mapping[str, object], action_results: Mapping[str, ActionResult]) -> RunTrace`. Both raise `FlowError` for input they do not accept; an expression that fails inside an action makes that step Failed.
- `settings.py`: `def build_settings(solution_root: Path) -> dict[str, object]`; `def check_settings(settings: Mapping[str, object], solution_root: Path) -> list[Finding]`.
- `mutate.py`: `def plant(root: Path, seed: int) -> list[Planted]` (copies the solution to a temp folder and plants one labeled defect per copy).
- `proof/` (kept apart, never imported by tests except in dry run): `run.py` with `def main(argv: Sequence[str]) -> int`.

.NET (`powerfx/LedgerPower.Fx.Tests/`, nullable on): one xunit project that loads `formulas/*.fx.yaml` (name, formula, inputs, expected) and evaluates each case.

## Local validator rules (the table, role, connector and flow rules are built; the settings rules are planned)

- Every schema name starts with `tzk_`, uses allowed characters and is unique. Every table has a primary name column. Every column has one of the types the script writes (`primarykey`, `nvarchar`, `datetime`, `money`, `int`, `picklist`, `lookup`). No choice repeats an option value. Every lookup points to a table in the solution. Every relationship has both ends, restricts delete (`CascadeDelete` is `Restrict`) and does not cascade assignment (`CascadeAssign` is `NoCascade`). Option values are whole numbers from 0 to 2147483647 and are compared as numbers. A `money` column has the limits 0 and 21474836.47, and an `int` column whose name ends in `cents` has 0 and 2147483647.
- No role has a delete privilege at any level. The last word of every role name is clerk, approver or reader. The clerk role cannot write `tzk_approval`. The approver role cannot create `tzk_invoice`. The reader role has read only. Every table in the solution appears in every role. Every role has an id, and no two roles share one. No rule checks segregation of duties for write on `tzk_invoice`: the approver may change an invoice (see ADR 9).
- The app module names every table in the solution and no other table, and it maps exactly the role ids in the role files.
- The checker is `ledgerpower.solutioncheck`, run by `make solution`. Its rule names are `file`, `xml-parse`, `xml-shape`, `root`, `name-prefix`, `name-unique`, `primary-name`, `lookup-target`, `relationship-ends`, `role-privilege`, `role-delete`, `role-approval-write`, `role-invoice-create`, `role-reader-write`, `role-table-missing`, `role-missing`, `role-kind`, `role-id`, `column-type`, `option-value`, `money-limit`, `relationship-cascade`, `app-component` and `app-role`. It reads `Entities/*/Entity.xml`, `Other/Relationships.xml`, `Other/Relationships/*.xml`, `Roles/*.xml` and `AppModules/*/AppModule.xml`, reads them as UTF-8 only (a byte order mark is allowed; UTF-16, UTF-32 and other encodings are a finding) and refuses a document type declaration. It does not read the site map or view files, and a missing app module is not a finding (`tests/test_app_files.py` checks that it exists).
- A write for the clerk rule means any privilege on `tzk_approval` other than read. A relationship is listed in `Other/Relationships.xml` and defined in `Other/Relationships/<referenced table>.xml`, and the checker compares both lists.
- Connector definition: `swagger` is "2.0", `host` is a name that ends in `.invalid`, and the file is under 1000000 bytes. There is exactly one security definition, an API key in a header with a header name; the top-level `security` requires exactly that definition, and no operation sets another `security`. Every operation has an `operationId` that no other operation repeats (case ignored), a summary and a description, all non-blank text. `paths` has at least one path that is not an `x-` extension; each such path starts with a slash, is an object, has at least one operation, and has no key other than the operations, `parameters` and `x-` extensions; each operation is an object.
- Connector parameters (shared, path level and operation level): a parameter list is a list of objects. A parameter with `$ref` has no other key and points to an entry of `parameters` that exists and is not itself a `$ref`. Any other parameter has `x-ms-summary`, a non-blank text `name` and an `in` of query, header, path, formData or body; a body parameter has a `schema`, and any other parameter has a `type` of string, number, integer, boolean, array or file. For each operation, the names in braces in the path and the names of its path parameters (path level and operation level, also through a `$ref`) are the same, and every path parameter has `required` set to true.
- Connector responses: every operation has a `responses` object with at least one key that is not an `x-` extension, and each such key is `default` or a three digit status code from 100 to 599. Each response, shared or in an operation, is an object. A response with `$ref` follows the reference rule above against `responses`; any other response has a non-blank text `description`, and its `headers`, when present, is an object of objects.
- Connector schemas (the entries of `definitions`, the schemas of parameters and responses, and every schema under `properties`, `items`, `additionalProperties` and `allOf`): each is an object. A `$ref` follows the reference rule against `definitions`. `type`, when present, is one of string, number, integer, boolean, array, file, object or null; `required`, when present, is a list of text; `properties`, when present, is an object and every property in it has `x-ms-summary`; `items` is not a list; `additionalProperties`, when present, is a boolean or an object; `allOf`, when present, is a list. `definitions` and the shared `parameters` and `responses`, when present, are objects.
- Connector headers: the security header name, the name of every header parameter and every response header name use only the characters HTTP allows in a header name; the `default` and `enum` values written directly on those headers are printable ASCII when they are text; `enum`, when present, is a list.
- Connector properties file: one `securestring` connection parameter with filled in labels, an icon color, a `capabilities` list, non-blank text values for `publisher` and `stackOwner`, and `scriptOperations`, when present, is null or a list. In the parameter constraints, `clearText`, when present, is false and `required`, when present, is true, as a boolean or as the text the CLI template writes.
- Both connector files must be UTF-8 JSON objects with no repeated key and no `NaN` or `Infinity` literal. A number too large for a float, such as `1e999`, gives no finding. A property that is a `$ref` can never pass: every property needs `x-ms-summary`, and a `$ref` allows no other key. The checker does not validate the definition against the Swagger 2.0 specification or its JSON schema. Anything not listed above is not checked, for example unknown keys in an operation, parameter or schema, `format` values, `required` names that are not properties, or which keys apply to which type.
- The checker is `ledgerpower.connectorcheck`, run by `make connector`. Its rules are called `connector-file`, `connector-json`, `connector-duplicate-key`, `connector-shape`, `connector-size`, `swagger-version`, `host-placeholder`, `security-definition`, `header-ascii`, `operation-id`, `operation-text`, `x-ms-summary`, `parameter-shape`, `path-parameter`, `response-shape`, `schema-shape`, `properties-shape` and `reference`. Each file is opened once, without following a link, and read up to 2000000 bytes. These are this repo's rules, not the checks of the service.
- Flow, the file: `make flow` runs `ledgerpower.flowcheck` on every file ending in `.json` in `solution/src/Workflows/`. No such file is a finding, and so is any other entry there that is not the `.data.xml` file of one. A flow file is opened once without following a link, read up to 2000000 bytes, and must be a UTF-8 JSON object with no repeated key, no `NaN` or `Infinity` literal and no number too large for a float.
- Flow, shape and schema: the top level has exactly `properties` and `schemaVersion` (text); `properties` has exactly `connectionReferences` and `definition`; the definition has exactly `$schema` (the 2016-06-01 address), `contentVersion`, `parameters`, `triggers` and `actions`. A parameter has a text `type` and no key but `type`, `defaultValue` and `metadata`. A parameter named `$connections`, when present, has exactly an empty object as `defaultValue` and the type `Object`; `$authentication`, when present, has exactly the same with the type `SecureObject`. No two action names and no two parameter names differ only in case. There is one trigger, of type `OpenApiConnectionWebhook`, with no key but `type`, `inputs`, `conditions` and `metadata`; `conditions`, when present, is a list with at least one entry, each with the key `expression` only. There are 1 to 200 actions of the types `OpenApiConnection`, `OpenApiConnectionWebhook` and `Compose`, each with `inputs`, a `runAfter` object and no key but those, `type`, `limit` and `metadata`. `limit` is allowed on an approval action only and is a `timeout` of whole days (`P7D`) or hours (`PT12H`) with at most three digits. The definition is also checked against the vendored schema with the two added types (ADR 4).
- Flow, order: every `runAfter` entry names an existing action and lists one or more of Succeeded, Failed, Skipped and TimedOut and nothing else; there is no cycle; and every action can run. "Can run" assumes that an action that runs can end Succeeded, Failed or TimedOut and looks at each `runAfter` link on its own, so it can miss an action whose links cannot hold at the same time. There is at least one approval action (`StartAndWaitForAnApproval`), and for each one some action lists it in `runAfter` with Failed or TimedOut. The rule does not check what that action does.
- Flow, operations: the trigger and every connector action have inputs with exactly `host`, `parameters` and `authentication`; the host has exactly `connectionName`, `operationId` and `apiId`; the authentication is `@parameters('$authentication')`. The allowed operations are the Dataverse trigger `SubscribeWebhookTrigger` (its three `subscriptionRequest/` keys), `UpdateRecord` (`entityName`, `recordId` and at least one `item/` key), `CreateRecord` (`entityName` and at least one `item/` key) and the approval `StartAndWaitForAnApproval` (`approvalType`, the title and assigned-to keys, and optionally the details key), each in its place and with its action type. No other parameter key is allowed. The values of these parameters are not checked, apart from the table names below, the expression rules and the literal rule.
- Flow, expressions: text in the definition that starts with `@` or holds `@{` is allowed only as a value in the trigger inputs, in a condition or in action inputs, and `@{` nowhere. No key in the definition starts with `@`. Inputs nest at most 20 deep. A condition is an expression. Each expression is one the simulator can read (ADR 4: at most 2000 characters, calls at most 20 deep, numbers of at most 15 digits), names only declared parameters, and names in `actions()` and `outputs()` only an action that comes earlier on its `runAfter` links. Types of values are not checked.
- Flow, references: each entry of the flow's `connectionReferences` has exactly `runtimeSource` (`embedded`), `connection.connectionReferenceLogicalName` and `api.name`, and `Other/Customizations.xml` has a connection reference of that logical name for that connector. Every host uses a connection name of the flow, and its `apiId` is the connector of that reference. Every parameter other than `$connections` and `$authentication` names in `metadata.schemaName` a `tzk_` environment variable whose definition file has that `schemaname`, and the types match (`String` with 100000000, `Float` with 100000001). A default value, when present and not null, is text for `String` and a number for `Float`. References and variables that the flow does not use are not checked.
- Flow, literals: no key or value anywhere in the flow JSON file holds `://`, `www.` (in any case, also inside a longer word), an id written as 8-4-4-4-12 hexadecimal digits, or text of the form `name@domain.suffix`. The one exception is the `$schema` value; the ending `@odata.bind` of a key is removed before the test. A value that is put together from pieces at run time, and other forms of ids or addresses, are not seen. The rule reads only the flow JSON file: the `.data.xml` file and the environment variable definition files are not scanned.
- Flow, columns: the trigger table is the logical name of a table in `Entities/*/Entity.xml`; `entityName` of a Dataverse write is the entity set name of one; every `item/` key names a column of it, with `@odata.bind` for a lookup column and only for one. `triggerOutputs()` is read only as one `?['body/<column>']` that names a column of the trigger table, `actions()` only as `?['status']`, and the outputs of a Dataverse step are not read. Option values, required columns and value types are not checked by `make flow`.
- Flow, solution: the file sits in `Workflows`, is named `<Name>-<ID in capitals>.json` with a name of letters and digits, has a `.data.xml` file with that `WorkflowId`, `Category` 5 and `JsonFileName`, and `Solution.xml` lists the ID once as a root component of type 29. The rule names are `flow-file`, `flow-json`, `flow-shape`, `flow-schema`, `flow-run-after`, `flow-cycle`, `flow-reachable`, `flow-approval`, `flow-operation`, `flow-expression`, `flow-connection`, `flow-environment`, `flow-literal`, `flow-column` and `flow-solution`. These are this repo's rules, not the checks of the service. They do not check what the flow decides; `tests/test_flowsim.py` does that on the model.
- Settings: every environment variable and connection reference in the solution appears once in the settings file, and nothing else does. Connection ids are empty in the repo.

## Algorithm complexity

Built: `buildBuckets` is one pass, O(n) time, O(1) extra memory for five buckets. `render` makes O(b) nodes for b buckets. The API reads the files once and sorts the invoices by id, O(n log n); a list or aging request is one pass, O(n); an invoice or vendor lookup is O(1). The connector checker makes a fixed number of passes over the definition, O(n) in its size. The solution checker is O(files plus references) with hash maps for names, apart from the lookup rule, which scans the relationships for each lookup column.

Built: the cycle and reachable rules are one topological sort and one pass, O(actions plus links). The set of earlier actions of each action, used by the expression rule, is built by set unions, O(actions times links) in the worst case, with at most 200 actions. The approval rule looks at every action once for each approval action, and a table is found by a linear search. The other flow rules pass over the file a fixed number of times, apart from the schema check, whose cost is that of the library and was not analyzed. The expression reader is one pass over the text. A simulated run loads the file (the sort and the same sets) and then reads the links and inputs of each action once.

Planned: the mutation run is O(m times the validator) for m planted copies.

## Tests (built: the round trip, component, checker, zip, tools, demo, API, contract, connector checker, flow schema, flow checker and flow model tests; the rest is planned)

At most 2 parallel workers: `vitest --maxWorkers 2` and `pytest -n 2` are built; `dotnet test -m:2` is planned. Coverage target 90 percent of lines for the TypeScript and Python code.

- Component: bucket edges (0, 1, 30, 31, 60, 61, 90, 91 days, a due date in the future, a leap day); an empty dataset shows an empty state; totals equal an independent sum; lifecycle (`init`, `updateView` twice, `destroy` only clears the container, because the component adds no listeners); a dataset still loading renders nothing broken. axe run on the rendered markup in jsdom. An axe run on the demo page at desktop and phone widths is planned for the demo.
- Property tests (fast-check): the sum of bucket totals equals the sum of inputs; every invoice lands in exactly one bucket; the result does not depend on row order; moving `asOf` one day later never moves an invoice to a younger bucket.
- API (built): each route against real synthbiz output with row counts above zero; a missing or wrong key gives 401; an unknown id gives 404 and a badly formed one 400; paging covers every row once. Contract: responses for every operation and documented status are validated against the Swagger file. Property tests (hypothesis): any filter combination equals a plain filter over the CSV rows, `/aging` totals equal the sum of open invoices on that day, and random requests give no 500.
- Validators: the shipped files give zero findings; one negative fixture per rule; the checkers never raise on random or cut-off XML and JSON (hypothesis), they return a finding. Built for the solution checker (`tests/test_solutioncheck.py`), which also has a differential test of the role rules against a plain count and a never-raises test with random file modes. Built for the connector checker (`tests/test_connectorcheck.py`), with a differential test of the operation and summary rules against a plain count. Built for the flow checker (`tests/test_flowcheck.py`, `tests/test_flowcheck_random.py`), with a differential test of the reachable rule against a plain search of all step results, a test that the checker and the model accept the same expression text, and a never-raises test with random file modes. Planned for the settings checker.
- Flow simulator (built, labeled as a model, `tests/test_flowsim.py`): below the threshold no approval starts; at and above it one starts when the first status write succeeds. When no Dataverse step fails and the invoice stores an entering user, Approve from another address ends Approved, Reject from another address ends Rejected, a timeout ends Open with a TimedOut row, and each writes one `tzk_approval` row; an answer from the address stored as the entering user is refused (Missing, Open). After a failed or timed out Dataverse step of the main line, the invoice ends Open if the status reset succeeds, and keeps the status it had before the reset if the reset fails too. One row is written if the step that writes the failure row succeeds, and none if that step fails.
- Power Fx: every case in `formulas/*.fx.yaml` passes on the interpreter. The same case file drives `aging.ts` and the API aging code, so three implementations must agree.
- Flow schema (built, `tests/test_flow_schema.py`): the vendored file has the pinned SHA256, the shipped flow passes with network calls blocked, and broken copies fail.
- Round trip: pack then unpack equals the source after normalization. The test is built. It is skipped with a message on a laptop where dotnet is missing, and it fails when the environment variable CI is `true`. `make test` sets CI to `true`.
- Regression: golden bucket totals for seed 42, with hand-derived totals for a five invoice fixture beside them.
- Proof script: `--dry-run` prints every command and touches nothing; the test compares the printed list with a stored one.

## Benchmark (planned, not built)

Two measured numbers make sense here, and both are stated with their limits.

1. Planted defects (`benchmarks/planted.py`): the mutator is planned to plant one labeled defect per copy of the solution (a dangling `runAfter`, a missing connection reference, an unknown column, a role with too much privilege, a missing `x-ms-summary`, and so on). Baseline: "well-formed XML and JSON plus a successful pack". Candidate: the validators. Reported: defects found out of defects planted for each, and findings on the clean solution (must be zero). This shows what the checkers add over a plain pack. It does not show what an import would catch.
2. `buildBuckets` against a filter per bucket on 1 thousand, 10 thousand and 100 thousand synthetic rows, median of 5 runs, plus the production bundle size in bytes.

No speed claim is made about the service. docs/benchmark.md is planned to print the machine line and the exact commands. `scripts/reproduce_readme.py --check` is planned to recompute every number in the README.

## Demo

A first page is built: `make demo` writes `demo/index.html`, open invoices by age on four dates from synthbiz data (seed 42), computed by `aging.py`, with no script and no outside request. `tests/test_demo.py` compares the committed page with a fresh run. The rest is planned: the page is planned to show the built component mounted with the fake context and synthbiz rows for seed 42, an as-of date picker, the flow diagram (Mermaid text rendered to SVG at build time, no script loaded from outside), a status table with the three labels, and one page showing a simulated run for an invoice above the threshold (marked "simulated locally, not a flow run"). The first page copies a subset of the design tokens from the synthbiz demo `:root` block (`site/style.css` at the pinned tag). The finished page is planned to work at 360 px width, by keyboard alone and with reduced motion, to load nothing from outside, to say "synthetic data", and to pass a browser check at desktop and phone widths. The first page was checked by hand once (see docs/local-limits.md). At most two PNG screenshots, without metadata, are planned under docs/screenshots/.

## CI

One workflow with a test job and an aggregator job. Steps call Makefile targets only. Built today: `make setup`, `lint` (ruff), `types` (mypy strict), `dashes`, `test`, `solution` (writes the table and role files in check mode and runs the checker), `connector` (checks the two connector files), `flow` (checks the flow file), `node-lint`, `node-types`, `node-test`, `node-build` and `pack` (`dotnet build` of the solution project with the component, then a check of the zip), plus `node-version` as a first step. Planned: dotnet format in `lint`, the settings validator, uploading the zip as an artifact, and `readme`. No job holds a Power Platform credential.

## ADR list (docs/adr/)

ADRs 0001, 0003, 0004, 0007 and 0009 are written. The others are planned.

0001 Solution layout: XML project from the CLI, YAML spike result. 0002 Plain DOM dataset component, not React. 0003 Hand-written Swagger 2.0 with contract tests. 0004 Flow checker and simulator as a labeled model. 0005 Power Fx on the open-source interpreter; Test Engine not used. 0006 Three toolchains behind one Makefile. 0007 CLI pinned as a local .NET tool. 0008 No canvas app in v0.1, one minimal model-driven app. 0009 Dataverse tables, roles and the cents column. 0010 Proof on a trial environment, torn down after.

## Real-platform proof (planned, never run by tests, CI or build work)

`python -m ledgerpower.proof.run` is planned to read the environment URL, tenant id and either a service principal (application id and secret) or nothing (interactive sign-in) from environment variables only. It is planned to refuse to start if the URL host does not end in `.dynamics.com`, or without `--yes`.

1. Preflight: print the plan. `pac auth create`, `pac org who`. Stop if a solution named `ledgerpower` already exists.
2. Create the Dataverse and Approvals connections by click. `make pack`, fill ConnectionId values in the settings copy, then `pac solution import --path out/ledgerpower.zip --settings-file <filled copy outside the repo> --publish-changes`.
3. `pac solution list --json` and Web API reads: the three tables exist, the roles exist, the component is registered. Row counts after loading 20 seed invoices through the Web API.
4. Connector: `pac connector create` from the two files. A live call is made only if `LEDGERPOWER_API_HOST` is set to a reachable https host; otherwise the step is recorded as skipped.
5. Flow: turn the flow on after import. Create one invoice above and one below the threshold, wait, read `tzk_approval` and the flow run history. The approval itself is a click by the person running the proof (step in docs/proof.md).
6. Each step runs in its own try block and records its error text and goes on.
7. Evidence goes to `evidence/<UTC timestamp>/` (ignored by git): `results.json` and `screenshots.md`, the list the person running the proof takes by hand: the solution component list, the table columns, a role's privilege grid, the component on the model-driven view, the connector definition page with its validation area, the flow designer, one run history, the approval request, the environment variables page. Tenant id, URL and user names are replaced by placeholders before writing.
8. Teardown in a `finally` block: delete the seed rows, `pac solution delete --solution-name ledgerpower`, delete the connector, `pac auth clear`, then list what is left.

docs/proof.md is planned to hold the same steps as clicks for a reader without the script.

## Honest limits

- Nothing has been imported into Power Platform. A zip that packs can still fail on import; the documentation says so.
- The round trip test runs on every file in `solution/src` (tables, relationships, roles, app module, site map, view, flow and variable definitions). The component is added by the project file at build time, so it is not part of the round trip.
- The flow was never imported, turned on or run. The schema check uses two action types added by this repo, and several names in the flow were not checked against any source (ADR 4).
- The same-person rule of the flow compares the responder email with a text column that a person with write on invoices can change.
- The approval is not a real control. The clerk role has create and write on `tzk_invoice` ([ADR 9](adr/0009-dataverse-tables-and-cents.md)), and the flow is written to start only when a row is created. So the role files let a person with that role create an invoice below the threshold and raise the amount later with no approval, set the status to Approved by hand with no approval row, and raise the amount while an approval is pending, or after it, and still leave the invoice Approved. An invoice that the flow sets back to Open (for example after a timeout, an answer from the entering user or a failed step) gets no new approval from this flow. The condition reads only `tzk_amountcents`: `tzk_amount` is a separate column and nothing in these files keeps the two equal.
- The flow puts no amount column and no vendor column into the approval request. Its title is the invoice name, and its details are the entering user and one fixed sentence, so the request text does not show the approver the amount or the vendor.
- `pac solution pack` and `dotnet build` print that the app module, site map and environment variable root components are "not defined in customizations". The zip holds the app files and `zipcheck.py` checks that they and the root components are present, but the cause of the warning is not known, so an import may drop the app.
- A payment of any amount closes an invoice in the demo page; partial payments are not modeled.
- The table, role, app and view files are written by a script or by hand from the documented formats and from the layout that `pac solution unpack` wrote on a round trip, not exported from an environment. Field names the service adds on export may be missing. The flow, variable and connection reference files were written the same way.
- The element that binds the component to the invoice view was written from our reading of the format. No local tool reads it, so an import may refuse it or ignore it.
- The flow simulator and the validators are our reading of the formats. If the service differs, the tests still pass.
- The open-source Power Fx interpreter is not the runtime of an app. Only pure formulas are planned to be tested.
- The component is tested in jsdom. It was not tested inside an app host, and a test in a plain browser page is planned. Real dataset paging, sorting, column metadata and theming are untested.
- The connector is not created in any environment and is not tested there. Its policy, throttling and connection sharing are not tested. No tool checked the Swagger file against the Swagger 2.0 specification.
- The API runs on one machine: one shared key, no TLS, no rate limit, data loaded once at start.
- The CI branch that runs on `ubuntu-latest` (setup-uv, setup-dotnet and setup-node) has never run.
- Benchmark numbers are planned to come from one laptop and are planned to say nothing about the service.

## License and data

All rights reserved by Mehmet Tuzunkan. LICENSE is an exact copy of the project template with the creation year. The component `package.json` has `"private": true` and `"license": "LicenseRef-Proprietary"` (the license text is the root LICENSE file); pyproject uses `license = "LicenseRef-Proprietary"` and `license-files = ["LICENSE"]`; the .NET project is not packable. README License section: "All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan". The demo page carries the same notice. The packed zip description and sample output are planned to carry it. Outside code contributions are not accepted; bug reports by issue are fine. No CONTRIBUTING.md. Third-party tools keep their own licenses and are listed in THIRD_PARTY_NOTICES.md from installed metadata; the CLI and pcf-scripts are under Microsoft's own terms and are not redistributed. Not affiliated with Microsoft.

## Disclaimer

Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance. The approval example is an illustration on synthetic data, not a control design for any real company, and its output is an analysis.

