# What ran locally, what was checked as text, what was never run

Nothing in this repo has been imported into a Power Platform environment. No test and no workflow signs in anywhere.

Labels:

- Ran locally: the code ran on this machine.
- Checked as text: a parser or a rule checker read the file and nothing executed it.
- Written, not run yet: no local tool can run it.

## Parts of the solution

The column "Built" says whether the part exists in the repo today.

| Part | Built | Local status | Checked against |
| --- | --- | --- | --- |
| Solution pack and unpack | yes | Ran locally with the CLI on macOS | Round trip: pack, unpack to a temp folder, compare file lists and normalized content (`tests/test_roundtrip_cli.py`) |
| Import, publish, dependency resolution, solution checker | no | Never run | Planned proof script only |
| Component logic, rendering and manifest | no | Planned: Ran locally (Node, jsdom, headless browser) | Planned unit, property and accessibility tests |
| Component inside a model-driven or canvas app, real dataset paging and sorting | no | Never run | Planned proof step |
| Table, column, relationship and role files | no | Planned: Checked as text | Planned local validator. No Dataverse reads them |
| Role enforcement, row ownership, sharing | no | Never run | Planned proof step |
| Swagger 2.0 definition and the API | no | Planned: Checked as text; API Ran locally | Planned lint and contract tests on localhost |
| Connector created in an environment, a real call | no | Never run | Planned proof step |
| Flow definition | no | Planned: Checked as text; simulated locally as a model | Planned schema, static checker and simulator cases |
| Flow run, approval email or Teams card, retries, throttling | no | Never run | Planned proof step |
| Power Fx formulas | no | Planned: Ran locally on the open-source interpreter | Planned case tables |
| Formulas inside an app or a Dataverse formula column | no | Never run | Not planned for v0.1 |
| Deployment settings, environment variables, connection references | no | Planned: Checked as text; `create-settings` Ran locally (see below) | Planned cross-reference checker |

## CLI commands tried

Only the pack, unpack and telemetry rows are repeated by a script (`tests/test_roundtrip_cli.py`, `make tools`). Every other row with a Label that says "observed once, not reproduced by a script" was typed by hand once. The numbers in them (option value prefixes 80476 and 51290, version 1.0.0.3) are what was seen on that run.

Tried on one machine (macOS, arm64) with Power Platform CLI 2.16.1 (`.config/dotnet-tools.json`), .NET SDK 11.0.100 (`global.json`) and no sign-in profile (`dotnet tool run pac auth list` printed "No profiles were found on this computer"). Run each command from the repo root as `dotnet tool run pac <command>`.

| Command | Result | Label |
| --- | --- | --- |
| `telemetry status`, `telemetry disable` | Status printed "currently enabled" on a fresh restore, "Telemetry collection disabled." after `disable`, and "currently disabled" after that. Where the setting is stored was not checked, so `make tools` runs `disable` and then checks `status` every time | Ran locally |
| `solution init --publisher-name Tuzunko --publisher-prefix tzk --outputDirectory <folder>` | Wrote a `.cdsproj` file named after the solution, a `.gitignore` file and three XML files (Customizations, Relationships and Solution) in an `Other` folder under `src`. The solution name is the name of the output folder, so the project was made in a folder called `ledgerpower` and copied to `solution/`. `Managed` is 2, and the option value prefix differs between runs (80476 and 51290 were seen) | Ran locally; observed once, not reproduced by a script |
| `solution pack --zipfile <zip> --folder solution/src --packagetype Unmanaged` | Exit 0, a zip with three entries: `[Content_Types].xml`, `customizations.xml`, `solution.xml` | Ran locally |
| `solution unpack --zipfile <zip> --folder <folder> --packagetype Unmanaged` | Exit 0. Wrote only `Other/Customizations.xml` and `Other/Solution.xml`. Compared with the source: a byte order mark in `Solution.xml`, line ends changed from CRLF to LF, `Managed` changed from 2 to 0, and the empty `Relationships.xml` was not written | Ran locally; the byte order mark and line end claims were observed once, not reproduced by a script (the round trip normalization hides them) |
| `dotnet build` of `ledgerpower.cdsproj` in a scratch copy | Succeeded and wrote `bin/Debug/ledgerpower.zip`. It restores NuGet packages from the network. Not part of `make` yet | Ran locally; observed once, not reproduced by a script |
| `solution add-reference --path <pcf folder>` | Added a `ProjectReference` with the path exactly as given (an absolute path stays absolute), so a relative path has to be passed | Ran locally (scratch copy); observed once, not reproduced by a script |
| `solution version --revisionversion 3` | `Version` 1.0 became 1.0.0.3 | Ran locally (scratch copy); observed once, not reproduced by a script |
| `solution version --strategy Solution` | Version 1.0.0.3 became 1.0.1.0 | Ran locally (scratch copy); observed once, not reproduced by a script |
| `solution version` with `--buildversion` (four forms tried) | Failed every time with "Must provide either --buildversion or --revisionversion or --strategy". Not investigated further | Ran locally (failed); observed once, not reproduced by a script |
| `solution create-settings --solution-folder <src>` and `--solution-zip <zip>` | Wrote a settings file with `EnvironmentVariables`, `ConnectionReferences` and `CopilotAgents`, all empty arrays for this solution | Ran locally; observed once, not reproduced by a script |
| `pcf init --namespace Tzk --name AgingBuckets --template dataset --run-npm-install false` | Wrote `package.json`, `pcf.pcfproj`, `pcfconfig.json`, `tsconfig.json`, `eslint.config.mjs` and an `AgingBuckets` folder. No npm run | Ran locally (scratch folder); observed once, not reproduced by a script |
| `pcf version --patchversion 5` | The control version in the manifest went from 0.0.1 to 0.0.5. `--strategy` together with `--patchversion` is refused ("but not both") | Ran locally (scratch folder); observed once, not reproduced by a script |
| `connector init --connection-template NoAuth --generate-script-file --generate-settings-file` | Wrote `apiProperties.json`, `script.csx` and `settings.json` | Ran locally (scratch folder); observed once, not reproduced by a script |
| `solution list`, `solution import`, `solution export`, `pcf push`, `connector list`, `connector create`, `org who` | Each stopped at once with "No profiles were found on this computer. Please run 'pac auth create' to create one." Nothing was sent to an environment | Ran locally (refused); observed once, not reproduced by a script |
| `solution publish`, `delete`, `upgrade`, `online-version`, `clone`, `sync`, `add-solution-component`, `solution check`, `connector update` and `connector download` | Not tried. They need an environment, and `solution check` uploads the zip | Written, not run yet |

Other things seen:

- Every command, including the offline ones, logs a failed attempt to create an "OperatingSystem" sign-in profile (a NullReferenceException inside the sign-in library). No profile exists afterwards. Network traffic was not captured, so this repo makes no claim about what the CLI sends. The log is in the CLI's own tool folder (`logs/pac-log.txt`).
- The CLI package is built for .NET 10 (its tool folder is `net10.0`) and ran on the .NET 11.0.0 runtime with no roll forward variable set.
- The YAML source layout: `solution unpack help` lists no option for a source format, and no other local command was found that writes that layout. The pages that describe it name Git integration and `pac solution clone`, which need an environment. See [ADR 1](adr/0001-xml-solution-layout.md).
- A pack that succeeds does not show that an import succeeds.

## Round trip normalization

The round trip runs only on the empty scaffold that `pac solution init` writes. No table, role, flow or component file has been through it.

`src/ledgerpower/roundtrip.py` compares the source folder with the unpacked folder after these steps, and nothing else:

- XML files are parsed and written back in canonical form: attribute order, whitespace between elements, comments, the byte order mark, line ends and the form of empty elements do not matter.
- The text of `Managed` under `SolutionManifest` is ignored, because the pack type sets it.
- An XML file whose root has no children, no attributes and no text is left out on both sides, because unpack does not write it.
- Other files are compared byte for byte after the byte order mark and CRLF line ends are removed.

The test fails, and does not skip, when the environment variable `CI` is `true` and dotnet is missing. On a laptop without dotnet it skips with a message. `make test` sets `CI=true`.

## Test and runner setup

- Tests need dotnet 11.0.100 (the `global.json` band, roll forward to the latest patch), uv, perl (the `dashes` target) and git on the machine. `make setup` needs network access to nuget.org and PyPI.
- Python packages are installed from `requirements-dev.txt` with `--require-hashes`. The file comes from `uv pip compile pyproject.toml requirements-build.in --extra dev --generate-hashes --python-version 3.12`. The editable install of this package then runs with `--no-deps --no-build-isolation`, so nothing is fetched without a hash.
- NuGet tool manifests have no hash field. `NuGet.config` clears all sources except nuget.org and maps package names to it. The expected CLI package is `Microsoft.PowerApps.CLI.Tool` 2.16.1, and `make tools` runs `dotnet nuget verify` on the restored package and requires the Microsoft Corporation author signing certificate (SHA256 fingerprint in the Makefile). A new CLI version needs the version and fingerprint changed together.
- Self-hosted runner (private repo only): set `NUGET_PACKAGES` to a folder on the external disk, install perl, uv and the dotnet SDK on the runner, turn the setting for workflows from fork pull requests off, and keep `~/.ssh` and `~/.aws` out of the job environment. The workflow uses the label pair `self-hosted` and `tuzunko-local` while the repo is private.
- The public branch of the workflow (`ubuntu-latest` with setup-uv and setup-dotnet) has never run. Before the repo goes public, remove the runner, switch the repo to public CI and run the workflow once on main.
- `make tools` turns CLI telemetry off for the user running it and checks the status. No test changes the telemetry setting, because a test with a temporary home folder hung the CLI.
- `requirements-dev.txt` is a lock made on one platform (macOS arm64, Python 3.12). The public ubuntu CI branch has not run, so the lock has not been tried there.
- `tests/test_roundtrip_cli.py` checks the exact tail of one CLI error message. It depends on the pac 2.16.1 wording and must be updated with every CLI version bump.
