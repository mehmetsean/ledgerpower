# ledgerpower

A small Power Platform solution for accounts payable, planned to be kept as text in source control: a code component, a custom connector, an approval flow and Dataverse tables. Every part that a free local tool can run is planned to be run on a laptop, and every part that needs a live environment is planned to be written and labeled as not run.

Status: nothing has been imported into a Power Platform environment, and no test or workflow signs in anywhere. Built so far:

- A solution project made by `pac solution init` (`solution/`), with the CLI pinned as a local .NET tool.
- A pack and unpack round trip test with a defined normalization (`tests/test_roundtrip_cli.py`).
- A code component for a dataset (`component/AgingBuckets`, TypeScript): it groups open invoices into five age buckets. Its tests ran locally in Node (jsdom) on a fake context: unit, property and accessibility. It was never loaded in a Power Platform app. A case file for the bucket edges is in `tests/aging-cases.json`.
- [docs/local-limits.md](docs/local-limits.md): what each CLI command did offline on this setup.

Everything else in [docs/spec.md](docs/spec.md) is planned and not built.

Three labels are used in every doc, so a reader can see what was checked:

- Ran locally: the code ran on this machine.
- Checked as text: a parser or a rule checker read the file and nothing executed it.
- Written, not run yet: no local tool can run it.

## Check it yourself

1. Install .NET SDK 11.0.100 or a later patch of the 11.0.1xx band (see `global.json`; roll forward is `latestPatch`) and uv. Install Node 22.12 or later with npm, plus git and perl (the `dashes` check uses both).
2. Install: `make setup` (it checks the Node version against `engines` in `component/package.json` first, then restores the CLI from NuGet, turns its telemetry off and checks that, then installs the npm packages into the component folder). Check the size with `du -sh component/node_modules`.
3. Run all checks: `make check`

`make check` runs ruff, `mypy --strict` on `src` and `tests`, a check for dash characters, pytest with coverage (at least 90 percent, branch coverage on), and the component checks (`make node-lint`, `make node-types`, `make node-test` and `make node-build`: ESLint, `tsc --noEmit`, vitest with a 90 percent coverage floor, and the component build). `make test` sets `CI=true`, so the round trip tests fail instead of skipping when dotnet is missing. Without `CI=true` they skip. The CI workflow runs `make setup`, `lint`, `types`, `dashes`, `test`, `node-lint`, `node-types`, `node-test` and `node-build`. The check needs network access once, to restore the CLI and its packages.

All data planned for this repo is synthetic. No data is in the repo yet.

## Limits

- A zip that packs can still fail on import. Nothing here has been imported.
- The solution files are written by the CLI from an empty project. Tables, roles and flows are not written yet. The component is not part of the solution zip yet. The round trip runs only on that empty `pac solution init` scaffold.
- The CLI rows in docs/local-limits.md marked "observed once, not reproduced by a script" were typed by hand once.
- The public branch of the CI workflow (setup-uv, setup-dotnet and setup-node) has never run. Run it once before the repo goes public. See [docs/local-limits.md](docs/local-limits.md).
- The CLI was tried on one machine only, with one version. See [docs/local-limits.md](docs/local-limits.md).

Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance. The approval example is planned as an illustration on synthetic data, not a control design for any real company.

Not affiliated with Microsoft. Third-party tools keep their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Outside code contributions are not accepted. Bug reports by issue are fine.
