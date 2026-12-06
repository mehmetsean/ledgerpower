# What ran locally, what was checked as text, what was never run

Nothing in this repo has been imported into a Power Platform environment. No test and no workflow signs in anywhere.

Labels:

- Ran locally: the code ran on this machine.
- Checked as text: a parser or a rule checker read the file and nothing executed it.
- Written, not run yet: no local tool can run it. It has never run. Where such a row has "no" under Built, what is written is at most the files, the proof script or its guide.

## Limits in detail

The README lists these limits in one line each.

- A zip that packs can still fail on import. Nothing here has been imported.
- No connector was created. No tool checked the Swagger file against the Swagger 2.0 specification, and its host is a placeholder. The connector files are not part of the solution zip ([ADR 3](adr/0003-hand-written-swagger.md)).
- The solution files are written by a script or by hand, not exported from an environment. The element that binds the component to the invoice view was written from our reading of the format.
- The flow was never imported, turned on or run. The flow model and the function that writes its diagram text (`to_mermaid`) are our reading of the format, not the service.
- The same-person rule compares the responder email with the text column `tzk_enteredby`, which a person with write on invoices can change.
- The approval is not a real control. The clerk role has create and write on `tzk_invoice` ([ADR 9](adr/0009-dataverse-tables-and-cents.md)), and the flow is written to start only when a row is created. So the role files let a person with that role create an invoice below the threshold and raise the amount later with no approval, set the status to Approved by hand with no approval row, and raise the amount while an approval is pending, or after it, and still leave the invoice Approved. An invoice that the flow sets back to Open (for example after a timeout, an answer from the entering user or a failed step) gets no new approval from this flow. The condition reads only `tzk_amountcents`: `tzk_amount` is a separate column and nothing in these files keeps the two equal. The approver role has write on `tzk_invoice` and create and write on `tzk_approval`, so a person with that role can set the status by hand and add or change approval rows. The rows are not proof of an approval.
- The flow puts no amount column and no vendor column into the approval request. Its title is the invoice name, and its details are the entering user and one fixed sentence, so the request text does not show the approver the amount or the vendor.
- Text that a user types (`tzk_name`, `tzk_enteredby`) goes into the approval title and details, so a clerk could put misleading text or links in front of the approver (rendering not verified).
- The flow compares the responder only with `tzk_enteredby`, never with the approver address variable (`tzk_approveremail`), so an answer from another responder counts.
- The Power Fx formulas ran on the open-source interpreter only, which is not the runtime of an app. `SamePersonCheck` compares text and is not a control.
- The component was not tested inside an app host. The demo page uses a fake context.
- `info.version` in the Swagger file and `contentVersion` in the flow definition are separate API and flow versions: `make stamp` does not write them and `make version` does not check them.
- The CLI was tried on one machine only, with one version.

## Parts of the solution

The column "Built" says whether the part exists in the repo today.

| Part | Built | Local status | Checked against |
| --- | --- | --- | --- |
| Solution pack and unpack | yes | Ran locally with the CLI on macOS | Round trip: pack, unpack to a temp folder, compare file lists and normalized content (`tests/test_roundtrip_cli.py`) |
| Import, publish, dependency resolution, solution checker | no | Written, not run yet | `python -m ledgerpower.proof.run` and docs/proof.md have steps for import and publish. No step runs the solution checker |
| Component logic, rendering and manifest | yes | Ran locally (Node, jsdom). The bundle builds with `pcf-scripts` and draws the table on the demo page with a fake context. Never loaded in the test harness or an app | Unit and property tests with a fake context, an axe run on the rendered table in jsdom (`component/tests/`), manifest validation by `make node-build` |
| Component inside a model-driven or canvas app, real dataset paging and sorting | no | Written, not run yet | docs/proof.md lists a screenshot of the component on the view. No step checks paging or sorting |
| Table, column, relationship and role files | yes | Checked as text | `make solution`: `tools/gen_entities.py --check` and `ledgerpower.solutioncheck` (`tests/test_solutioncheck.py`). No Dataverse reads them |
| Model-driven app, site map and invoice view | yes | Checked as text. Packed by the CLI | `tests/test_app_files.py` ties them to the table files and the component manifest. The element that binds the component to the view is our reading of the format, and no tool read it |
| Packed zip that holds tables, roles, the app and the component | yes | Ran locally (`dotnet build` of `solution/ledgerpower.cdsproj`, run by `make pack`; it needs NuGet network access and runs `npm run build` inside the build, with the automatic `npm install` turned off) | `ledgerpower.zipcheck` compares the zip with the source folders: no repeated entry name, table and role names, the app module and site map entries and their root element names, the app module and site map root components, and the component files. It also checks that the flow names in `customizations.xml`, the connection reference names and the flow and variable root components match the source, that each flow file in the zip has the same bytes as the source file, and that each variable definition file is there with its root element. It reports an extra entry in the `AppModules`, `AppModuleSiteMaps`, `environmentvariabledefinitions` and `Workflows` folders of the zip, and any entry whose name is not a plain path. It compares the solution version and the component version with `VERSION` and the solution description with the license notice. Apart from these and the flow files, it checks names and root elements, not the content of the files (`tests/test_zipcheck.py` builds small zips by hand) |
| Version stamping | yes | Ran locally | `make version` (`tools/stamp_version.py`, `tests/test_stamp_version.py`) and `make pack`. `info.version` in the Swagger file and `contentVersion` in the flow definition are separate API and flow versions: `make stamp` does not write them and `make version` does not check them. No environment read a version. The `IntroducedVersion` fields stay `1.0`, higher than the solution version; the effect on an import is not known |
| Planted defect benchmark | yes | Ran locally: the validators, and `pac solution pack` for each planted copy | `make bench` compares a new run with docs/benchmark.md and the README sentence. Rule coverage, not import coverage |
| Demo pages in `demo/` | yes | Ran locally: built by `tools/build_demo.py` from synthbiz data and the component bundle | `make demo-check` compares the committed pages with a fresh run, `tests/test_demo.py` counts the buckets with a plain loop and `component/tests/demo.test.ts` runs the page in jsdom. A browser check is a manual step (see below) |
| Proof script (`src/ledgerpower/proof/`), dry run and fake runner only | yes | Ran locally: the dry run and tests with a fake runner. Never run against an environment | `tests/test_proof_run.py`, `tests/test_proof_config.py`, `tests/test_proof_runner.py` and `tests/test_proof_branches.py` |
| Role enforcement, row ownership, sharing | no | Written, not run yet | No step of docs/proof.md checks it. A step reads that the roles exist |
| Swagger 2.0 definition and connector properties file (`connector/`) | yes | Checked as text | `make connector` (`ledgerpower.connectorcheck`, `tests/test_connectorcheck.py`). No tool checked it against the Swagger 2.0 specification, and no environment imported it. Spectral was not used |
| Read-only API (`src/ledgerpower/api/`) | yes | Ran locally: in process and over a loopback socket | `tests/test_api.py`, `tests/test_api_data.py`, `tests/test_api_serve.py` and `tests/test_contract.py` |
| Connector created in an environment, a real call | no | Written, not run yet | A step of docs/proof.md creates it. The script calls the API host directly, not through the connector |
| Flow definition | yes | Checked as text. Packed by the CLI. Simulated locally as a model | `make flow` (`ledgerpower.flowcheck`, `tests/test_flowcheck.py`), the schema check (`tests/test_flow_schema.py`), `make pack` and the round trip. `tests/test_flowsim.py` runs the file on the model, not on the service |
| Flow run, approval email or Teams card, retries, throttling | no | Written, not run yet | Steps of docs/proof.md cover a run and the approval. No step checks retries or throttling |
| Power Fx formulas | yes | Ran locally on the open-source interpreter (`Microsoft.PowerFx.Interpreter` 1.8.1, time zone UTC and invariant culture set by the test project). Not the runtime of an app | `make fx`: the cases in `formulas/*.fx.yaml` and in `tests/aging-cases.json`, and the host and loader tests in `powerfx/LedgerPower.Fx.Tests` |
| Formulas inside an app or a Dataverse formula column | no | Written, not run yet | Not planned for v0.1 |
| Environment variable definitions and connection references of the flow | yes | Checked as text. Packed by the CLI | `make flow` ties the flow to them, `make pack` checks that the zip holds them, and the round trip keeps them. No environment read them |
| Deployment settings file (`solution/deployment-settings.json`) | yes | Checked as text; `create-settings` ran locally | `make settings` (`ledgerpower.settings`, `tests/test_settings.py`) and `tests/test_settings_cli.py`. No import read the file |

## CLI commands tried

Only the pack, unpack, telemetry, flow packing, `create-settings --solution-folder` and component `dotnet build` rows are repeated by a script (`tests/test_roundtrip_cli.py`, `tests/test_settings_cli.py`, `make tools`, `make pack`). `make bench` runs `solution pack` on changed copies. Every other row with a Label that says "observed once, not reproduced by a script" was typed by hand once. The numbers in them (option value prefixes 80476 and 51290, version 1.0.0.3) are what was seen on that run.

Tried on one machine (macOS, arm64) with Power Platform CLI 2.16.1 (`.config/dotnet-tools.json`), .NET SDK 11.0.100 (`global.json`) and no sign-in profile (`dotnet tool run pac auth list` printed "No profiles were found on this computer"). Run each command from the repo root as `dotnet tool run pac <command>`.

| Command | Result | Label |
| --- | --- | --- |
| `telemetry status`, `telemetry disable` | Status printed "currently enabled" on a fresh restore, "Telemetry collection disabled." after `disable`, and "currently disabled" after that. Where the setting is stored was not checked, so `make tools` runs `disable` and then checks `status` every time | Ran locally |
| `solution init --publisher-name Tuzunko --publisher-prefix tzk --outputDirectory <folder>` | Wrote a `.cdsproj` file named after the solution, a `.gitignore` file and three XML files (Customizations, Relationships and Solution) in an `Other` folder under `src`. The solution name is the name of the output folder, so the project was made in a folder called `ledgerpower` and copied to `solution/`. `Managed` is 2, and the option value prefix differs between runs (80476 and 51290 were seen) | Ran locally; observed once, not reproduced by a script |
| `solution pack --zipfile <zip> --folder solution/src --packagetype Unmanaged` | Exit 0. For the empty scaffold, a zip with three entries: `[Content_Types].xml`, `customizations.xml`, `solution.xml` | Ran locally |
| `solution unpack --zipfile <zip> --folder <folder> --packagetype Unmanaged` | Exit 0. For the empty scaffold it wrote only `Other/Customizations.xml` and `Other/Solution.xml`. Compared with the source: a byte order mark in `Solution.xml`, line ends changed from CRLF to LF, `Managed` changed from 2 to 0, and the empty `Relationships.xml` was not written | Ran locally; the byte order mark and line end claims were observed once, not reproduced by a script (the round trip normalization hides them) |
| `dotnet build` of `ledgerpower.cdsproj` in a scratch copy | Succeeded and wrote `bin/Debug/ledgerpower.zip`. It restores NuGet packages from the network. This scratch run is not repeated; `make pack` now runs `dotnet build` on `solution/` | Ran locally; observed once, not reproduced by a script |
| `solution add-reference --path <pcf folder>` | Added a `ProjectReference` with the path exactly as given (an absolute path stays absolute), so a relative path has to be passed | Ran locally (scratch copy); observed once, not reproduced by a script |
| `solution version --revisionversion 3` | `Version` 1.0 became 1.0.0.3 | Ran locally (scratch copy); observed once, not reproduced by a script |
| `solution version --strategy Solution` | Version 1.0.0.3 became 1.0.1.0 | Ran locally (scratch copy); observed once, not reproduced by a script |
| `solution version` with `--buildversion` (four forms tried) | Failed every time with "Must provide either --buildversion or --revisionversion or --strategy". Not investigated further | Ran locally (failed); observed once, not reproduced by a script |
| `solution create-settings --solution-folder solution/src --settings-file <file>` | With no sign-in profile it exits 0 and writes `EnvironmentVariables`, `ConnectionReferences` and `CopilotAgents` (empty). See the section below for the fields | Ran locally; `tests/test_settings_cli.py` repeats it |
| `solution create-settings --solution-zip <zip> --settings-file <file>` on a zip packed from `solution/src` | Wrote a file with the same content as the folder form | Ran locally; observed once, not reproduced by a script |
| `solution create-settings` on the empty scaffold, folder and zip | Wrote the three arrays, all empty | Ran locally; observed once, not reproduced by a script |
| `pcf init --namespace Tzk --name AgingBuckets --template dataset --run-npm-install false --outputDirectory component` | Wrote `package.json`, `component.pcfproj` (named after the output folder), `pcfconfig.json`, `tsconfig.json`, `eslint.config.mjs`, a `.gitignore` file and an `AgingBuckets` folder with a manifest and an `index.ts` stub. No npm run. The project file asks for the NuGet package `Microsoft.PowerApps.MSBuild.Pcf` with the version range `1.*`; it was never restored here | Ran locally; observed once, not reproduced by a script |
| `pcf version --patchversion 5` | The control version in the manifest went from 0.0.1 to 0.0.5. `--strategy` together with `--patchversion` is refused ("but not both") | Ran locally (scratch folder); observed once, not reproduced by a script |
| `connector init --connection-template NoAuth --generate-script-file --generate-settings-file` | Wrote `apiProperties.json`, `script.csx` and `settings.json` | Ran locally (scratch folder); observed once, not reproduced by a script |
| `solution pack` of tables and roles without root components | Failed with "RootComponent validation failed" until `Solution.xml` listed every table (type 1, by name) and role (type 20, by id) and the app module (type 80, by id) | Ran locally (failed); observed once, not reproduced by a script |
| `solution pack` and `unpack` of the tables, relationships, roles, app and view | Exit 0. Relationship files named after the relationship were ignored by pack. Pack read a stub list in `Other/Relationships.xml` and the definitions in a file named after the referenced table, and unpack wrote the same layout. The saved query file was ignored until `Entity.xml` held an empty `<SavedQueries />` element. Unpack listed the root components of one type in a fixed order (tables by name), so the source has to list them in that order or the round trip shows a difference. Pack prints "Following root components are not defined in customizations" for the app module id (also with its unique name instead of the id), and for the site map once it is listed as a root component (`make pack` shows it); the app files are in the zip anyway and the cause was not found | Ran locally; the layout is repeated by `tests/test_roundtrip_cli.py`, the ignored files were observed once, not reproduced by a script |
| `solution add-reference --path ../component` | Has to run in the folder of the `.cdsproj` file (from the repo root it stopped with "project file ... was not found"). It added a `ProjectReference` and a byte order mark at the start of the project file, which was removed by hand | Ran locally; observed once, not reproduced by a script |
| `dotnet build` of the solution project with the component reference | Succeeded in 10 to 45 seconds. It restored NuGet packages, ran `npm install` and `pcf-scripts build` in `component/` (that rewrote the license line of `component/package-lock.json`, which is committed), and wrote `solution/bin/Debug/ledgerpower.zip` with the control files under `Controls/tzk_Tzk.AgingBuckets/` and a root component of type 66. The control name carries the publisher prefix. In a copy of the repo under a path that goes through a symbolic link the component build stopped with "pcf-1007" about `outDir`. `make pack` now changes into the solution folder by its real path, and a pack through a symbolic link then succeeded when run once by hand (`tests/test_makefile.py` checks only the command text). `component/component.pcfproj` now sets `PcfEnableAutoNpmInstall` to false, so the build runs no `npm install` | Ran locally; `make pack` repeats the build in the repo folder, not through a link |
| `connector init --connection-template ApiKey --outputDirectory <folder>` | With no sign-in profile it wrote only `apiProperties.json`: `connectionParameters.api_key` of type `securestring` with `REPLACE_ME` labels, `iconBrandColor`, empty `capabilities`, `scriptOperations` null, empty `publisher` and `stackOwner`. It wrote no definition file. `connector/apiProperties.json` has that shape with the labels filled in and the publisher and stack owner set to Tuzunko. The template writes `constraints.required` as the text "true"; this repo keeps that form, and its checker also accepts the boolean true and nothing else | Ran locally (scratch folder); observed once, not reproduced by a script |
| `dotnet build` and `solution unpack` with the connector files in the folder `Connectors/ledgerpower_api` under `solution/src` | `make pack` put both files in the zip and its check passed, no connector was named in `solution.xml` or `customizations.xml`, and `tests/test_roundtrip_cli.py` failed because unpack did not write the two files back. The files were moved to `connector/` | Ran locally; observed once, not reproduced by a script |
| `solution pack` with the `Workflow` element inside `Other/Customizations.xml`, then `solution unpack` | Pack printed that the `Workflows` element has unexpected children and that the processing of that component would be skipped, and listed the flow root component as not defined. Unpack wrote the element to a `.data.xml` file beside the flow JSON and left `<Workflows />` empty. With the source in that layout, pack processed the flow | Ran locally; observed once, not reproduced by a script |
| `solution pack`, `unpack` and `dotnet build` with the flow, two environment variable definitions and two connection references | Exit 0. The zip holds the flow JSON and the variable files, `customizations.xml` lists the flow and the connection references, and the round trip shows no difference. Pack prints that the two variable root components (type 380) are "not defined in customizations". The source has to list root components in the order unpack writes (29 and 380 before 62) | Ran locally; `make pack` and `tests/test_roundtrip_cli.py` repeat the pack and the round trip |
| `solution list`, `solution import`, `solution export`, `pcf push`, `connector list`, `connector create`, `org who` | Each stopped at once with "No profiles were found on this computer. Please run 'pac auth create' to create one." Nothing was sent to an environment | Ran locally (refused); observed once, not reproduced by a script |
| `help` of `auth create`, `auth delete`, `auth clear`, `auth list`, `org who`, `solution list`, `solution import`, `solution delete`, `connector`, `connector create` and `connector list` | Printed the options that the proof script uses. `connector` lists `list`, `init`, `create`, `download` and `update`, and no delete command | Ran locally; observed once, not reproduced by a script |
| `solution publish`, `delete`, `upgrade`, `online-version`, `clone`, `sync`, `add-solution-component`, `solution check`, `connector update` and `connector download` | Not tried. They need an environment, and `solution check` uploads the zip | Written, not run yet |

Other things seen:

- Every command, including the offline ones, logs a failed attempt to create an "OperatingSystem" sign-in profile (a NullReferenceException inside the sign-in library). No profile exists afterwards. Network traffic was not captured, so this repo makes no claim about what the CLI sends. The log is in the CLI's own tool folder (`logs/pac-log.txt`).
- The CLI package is built for .NET 10 (its tool folder is `net10.0`) and ran on the .NET 11.0.0 runtime with no roll forward variable set.
- The YAML source layout: `solution unpack help` lists no option for a source format, and no other local command was found that writes that layout. The pages that describe it name Git integration and `pac solution clone`, which need an environment. See [ADR 1](adr/0001-xml-solution-layout.md).
- A pack that succeeds does not show that an import succeeds.
- With a `.DS_Store` file in `Roles` or in `Entities/tzk_invoice/SavedQueries`, `solution pack` failed with "Data at the root level is invalid. Line 1, position 1" (observed once, not reproduced by a script).

## Browser check of the demo pages, by hand

Done on 2026-11-25 on one machine. No script in this repo repeats it.

- A browser tool outside this repo opened both pages at 1366 and 390 px width and ran axe: no console error, no horizontal overflow, no axe violation.
- With Playwright at 360 px width and reduced motion set, the page was as wide as the window on both pages. Tab and Enter followed the links between the pages, Tab reached the date picker, and an arrow key changed the date and the table. No request left the local files.
- The two screenshots under docs/screenshots/ are of the run page. Their metadata was removed.
- To repeat the check, open both pages in a browser at 360 px width. `tests/test_demo.py` checks that the pages load nothing from outside.

## Settings file compared with `create-settings`

`solution/deployment-settings.json` is not the output of the CLI. It holds only the fields that the Microsoft page on deployment settings files shows in its example: `SchemaName` and `Value` for a variable, `LogicalName`, `ConnectionId` and `ConnectorId` for a connection reference (https://learn.microsoft.com/power-platform/alm/conn-ref-env-variables-build-tools, read 2026-11-25).

What the CLI wrote for this solution (`tests/test_settings_cli.py` repeats the folder form):

- The same two variables and the same two connection references, with the same connector ids and empty `ConnectionId` and `Value` texts.
- Per variable also `Name`, `TypeId` and `IsRequired`, and `DefaultValue` for the one variable that has a default.
- An empty top level array `CopilotAgents`.

So the file the CLI writes gets findings from `make settings`, which allows the shorter shape only. Whether `pac solution import --settings-file` accepts the shorter file, or an empty `Value` for a variable, was never run. A filled copy for an import belongs outside the repo.

## Component checks

`make node-lint`, `make node-types`, `make node-test` and `make node-build` run in `component/`:

- `node-lint`: ESLint with the config that `pac pcf init` wrote, plus the typescript-eslint rules (`no-explicit-any` is on, see `component/eslint.config.mjs`).
- `node-types`: `pcf-scripts refreshTypes` writes the manifest types, then `tsc --noEmit` with `strict` and `noUncheckedIndexedAccess`. The generated types folder is ignored by git, so `node-types` has to run before a type check on a fresh checkout. `node-lint` and `node-test` need no generated file (the tests only import types from it); `tests/test_docs.py` keeps the CI step order.
- `node-test`: vitest with at most 2 workers and a coverage floor of 90 percent for lines, branches, functions and statements. The tests use jsdom, fast-check and an axe run.
- `node-build`: `pcf-scripts build` validates the manifest, runs ESLint, bundles with webpack and writes the bundle to the `out` folder under the component. It then greps the bundle for dev tool names (vitest, jsdom, axe-core, fast-check, caniuse, node_modules) and fails on a hit.

What these checks do not cover:

- The fake context (`component/tests/fakes.ts`) has only the dataset fields that `index.ts` reads. It is cast to the platform type, so a change in the real platform object is not caught.
- The next page request (`loadNextPage`) is only checked as a call on the fake. Whether the real dataset keeps earlier pages when it loads the next one was not tested. Until then the totals are only known to be right for a dataset that has one page.
- axe runs in jsdom with the `region` and `color-contrast` rules off. An axe run on both demo pages was done by hand once (see "Browser check of the demo pages, by hand" above); no script in this repo repeats it. jsdom has no layout, so contrast is not measured, and the component is a fragment inside a host page.
- The dates come from a date-only column as a JavaScript date at local midnight, and the component reads the local calendar day. That reading was not checked against a real app.
- The component shows amounts in the number format `1,234.56` with no currency, and the labels are English only.
- `pcf-scripts` has telemetry code. The Makefile sets `PP_TOOLS_TELEMETRY_OPTOUT=1`, and the installed code turns the client off when that variable is set (check: `grep -n optOut component/node_modules/pcf-scripts/generated/pp-tooling-telemetry-node/AppInsightsConfigUtility.js`). Network traffic was not captured.
- On macOS `pcf-scripts` builds its user settings path from the text `~/Library/` without expanding it (check: `grep -n 'Library' component/node_modules/pcf-scripts/generated/pp-tooling-telemetry-node/AppTelemetryConfigUtility.js`), so a folder named `~` appears inside `component/`. A first run wrote `telemetryEnabled` as true there, even with the opt-out set. `make node-telemetry` (a step of `node-types` and `node-build`) now writes that file with `telemetryEnabled` false before the tool runs, so both settings agree. On Linux the installed code reads `$HOME/.config/Microsoft/PowerAppsCli/usersettings.json` instead (check: `grep -n 'config' component/node_modules/pcf-scripts/generated/pp-tooling-telemetry-node/AppTelemetryConfigUtility.js`). There the Makefile runs the npm commands and the zip build with `HOME` set to the ignored folder `component/.pcf-home`, keeps `DOTNET_CLI_HOME` and `NUGET_PACKAGES` on the real home, and `make node-telemetry` writes the file under that folder, and tests/test_makefile.py checks only the telemetry target with a fake home. On Linux the workflow ran this branch in the `node-types`, `node-build`, `demo-check`, `node-bench`, `pack` and `readme` steps (check: `gh run view <run id from gh run list --workflow ci --limit 5> --log | grep pcf-home`). On macOS, after `make node-build`, check: `cat 'component/~/Library/Microsoft/PowerAppsCli/usersettings.json'`. The folder is ignored by git.
- `pcf-scripts` and `pcf-start` are under Microsoft's terms for development tools. They are not in the bundle and are not redistributed (see THIRD_PARTY_NOTICES.md).
- The NuGet package `Microsoft.PowerApps.MSBuild.Pcf` is pinned to 1.52.1 in the project file. It was never restored here, so the pin was not built.
- The packages are pinned in `component/package-lock.json`. The installed `pcf-scripts` asks for `eslint` 8 or 9 and `typescript` 4 or 5, so those two stay on the older major versions.

## Round trip normalization

The round trip runs on the whole source folder: the scaffold from `pac solution init`, the table, relationship and role files, the app module, the site map, the invoice view, the flow with its data file and the environment variable definitions. The component is added by the project file at build time, so it is not in the source folder and has not been through the round trip.

`src/ledgerpower/roundtrip.py` compares the source folder with the unpacked folder after these steps, and nothing else:

- XML files are read as UTF-8 only (the same reader as the solution checker, so another encoding, a document type or an entity declaration is an error), parsed with `xml.etree` and written back with `ET.canonicalize(strip_text=True)`. So attribute order, whitespace between elements, comments, the byte order mark and the form of empty elements do not matter. A character reference and its character are equal. Text is stripped at both ends, so `" a "` and `"a"` are equal; spaces inside the text stay. Line ends inside XML text become LF.
- The text of `Managed` under `SolutionManifest` is ignored, because the pack type sets it.
- A `.DS_Store` file is left out on both sides.
- An XML file whose root has no children, no attributes and no text is left out on both sides, because unpack does not write it.
- Other files (not ending in `.xml`) are compared byte for byte after the byte order mark is removed and every CRLF pair is changed to LF. A lone CR stays.

The test fails, and does not skip, when the environment variable `CI` is `true` and dotnet is missing. On a local machine without dotnet it skips with a message. `make test` sets `CI=true`.

## Error text from the CLI wrapper

`src/ledgerpower/pac.py` builds the message for a failed command in this order: it takes the last 80 characters of the combined output (`clean` is then applied to that tail), escapes non-ASCII and control characters (a newline becomes the two characters `\n`, a backslash is doubled), and then keeps the first 80 characters of the escaped text. The escaped text is longer than the tail when it has special characters, so the end of the tail can be cut, and an escape sequence can be cut in the middle. The same `clean` call is used for file names in round trip errors.

## Test and runner setup

- Tests need dotnet 11.0.100 (the `global.json` band, roll forward to the latest patch), uv, Node 22.22.2 or later with npm (the `component/` checks), perl and git (the `dashes` target) on the machine. `make setup` needs network access to nuget.org, PyPI and the npm registry. The npm packages come from `component/package-lock.json` with `npm ci --ignore-scripts`.
- Python packages are installed from `requirements-dev.txt` with `--require-hashes`. The file comes from `uv pip compile pyproject.toml requirements-build.in --extra dev --generate-hashes --python-version 3.12`. The editable install of this package then runs with `--no-deps --no-build-isolation`, so nothing is fetched without a hash.
- NuGet tool manifests have no hash field. `NuGet.config` clears all sources except nuget.org and maps package names to it. The expected CLI package is `Microsoft.PowerApps.CLI.Tool` 2.16.1, and `make tools` runs `dotnet nuget verify` on the restored package and requires the Microsoft Corporation author signing certificate (SHA256 fingerprint in the Makefile). A new CLI version needs the version and fingerprint changed together.
- `make node-version` runs first and fails with a clear message when Node is older than `engines` in `component/package.json` (22.22.2, also in `.nvmrc`). It compares major, minor and patch, and reads a missing patch number, or any part that is not a number, as 0. jsdom 31 asks for `^22.22.2 || ^24.15.0 || >=26.0.0` (check: `grep -A2 engines component/node_modules/jsdom/package.json`), so Node 23 and Node 24 before 24.15 are not supported, and `make node-version` does not catch them.
- The workflow runs on `ubuntu-latest` only. Its steps ran there on a pull request (check: `gh run list --workflow ci --limit 5`), so the Linux path of `make setup`, `make solution`, `make fx` and `make pack` ran in CI. The step ran on a push to `main` and uploaded the artifact `ledgerpower-solution`, kept for 14 days (check: `gh run list --workflow ci --event push --limit 5`, then `gh api repos/mehmetsean/ledgerpower/actions/runs/<run id>/artifacts`). No step opened or imported the uploaded zip.
- `make setup` installs synthbiz at the pinned commit from GitHub, so it needs network access and read access to that repository. Tests that need synthbiz fail when `CI` is `true` and skip otherwise; `make test` sets `CI=true`. `make pack` needs network access the first time (NuGet and npm) and leaves `solution/bin` and `solution/obj`, which git ignores.
- `make tools` turns CLI telemetry off for the user running it and checks the status. No test changes the telemetry setting, because a test with a temporary home folder hung the CLI.
- `requirements-dev.txt` is a lock made on one platform (macOS arm64, Python 3.12). The workflow installs it on `ubuntu-latest` (check: `gh run list --workflow ci --limit 5`); no other platform or Python version was tried.
- `tests/test_roundtrip_cli.py` checks the exact tail of one CLI error message. It depends on the pac 2.16.1 wording and must be updated with every CLI version bump.
