# Setup

Needed on the machine: .NET SDK 11.0.100 or a later patch of the 11.0.1xx band (`global.json`, roll forward is `latestPatch`), uv, Node 22.22.2 or later with npm, git and perl (the `dashes` check uses both). The checks ran once on one macOS machine (repeat with `make check`) and in the workflow on `ubuntu-latest` (check: `gh run list --workflow ci --limit 5`).

## Install

From the repo root:

```
make setup
```

It checks the Node version against `engines` in `component/package.json`, makes the virtual environment, restores the Power Platform CLI from NuGet, turns its telemetry off and checks that, and installs the npm packages into the component folder. It needs network access to nuget.org, PyPI, the npm registry and GitHub (for synthbiz). Set `VENV=<folder>` to put the virtual environment somewhere else, and pass the same value to later targets. Check the size of the npm packages with `du -sh component/node_modules`.

`make check` runs every check. `make pack` and `make fx` need network access to NuGet the first time. The zip build runs the component build script with npm inside `dotnet build`, but no `npm install`: the component project sets `PcfEnableAutoNpmInstall` to false, so run `make setup` (it runs `npm ci`) first. `make pack` changes into the solution folder by its real path, so a repo reached through a symbolic link can build the zip. `tests/test_makefile.py` checks only the command text; the full build through a link was run once by hand and no script repeats it. The component build tool has telemetry settings in a user file. On macOS `make node-telemetry` writes that file inside `component/`; on Linux the npm commands and the zip build run with `HOME` set to the ignored folder `component/.pcf-home` and the file is written there. The Linux branch ran in the `node-types`, `node-build`, `demo-check`, `node-bench`, `pack` and `readme` steps of the workflow (check: `gh run view <run id from gh run list --workflow ci --limit 5> --log | grep pcf-home`). tests/test_makefile.py checks only that the telemetry target writes under component/.pcf-home with a fake home. `make test` sets `CI=true`, so the round trip tests fail instead of skipping when dotnet is missing. Without `CI=true` they skip.

`make demo` rewrites the two pages in `demo/`; `make demo-check` fails when a committed page differs from a fresh run. On a push to `main`, the last step of the workflow uploads the packed zip as a build artifact; pull requests skip that step. The step ran on a push to `main` and uploaded the artifact `ledgerpower-solution`, kept for 14 days (check: `gh run list --workflow ci --event push --limit 5`, then `gh api repos/mehmetsean/ledgerpower/actions/runs/<run id>/artifacts`).

## Check the flow on the model

After `make setup`, from the repo root, run `.venv/bin/pytest tests/test_flowsim.py --no-cov`. The tests run the flow file on the model for an invoice below, at and above the threshold, for approve, reject and timeout, for a failed Dataverse step and for an answer from the entering user. They show what the model does with the file, not what Power Automate does.

## Run the API on your machine

After `make setup`, from the repo root. The key is any text of 16 to 128 visible ASCII characters. Replace the placeholder in step 2 with your own text: the server refuses to start with the placeholder.

1. Write the synthetic data: `.venv/bin/synthbiz generate --seed 42 --months 12 --size small --anomaly-rate 0.02 --out data/csv`
2. Set the key: `export LEDGERPOWER_API_KEY=choose-your-own-long-key`
3. Start the server: `.venv/bin/python -m ledgerpower.api.serve --data data/csv`
4. In a second terminal, run the command of step 2 again.
5. In that terminal, ask for the open invoices by age: `curl -H "X-API-Key: $LEDGERPOWER_API_KEY" "http://127.0.0.1:8000/aging?as_of=2025-06-30"`

If port 8000 is taken, add `--port 0` to step 3 and use the address it prints. The server listens on 127.0.0.1 only and has no TLS. It holds a limited number of connections and cuts off slow ones (see [SECURITY.md](../SECURITY.md)). A request line that the server cannot parse, a line that is too long, or 100 or more header lines get 400, 414, 431 or 505 with the error shape and the code `bad_request`; these answers are not listed in the Swagger file. A request line that is empty or holds only whitespace is closed with no answer. The server does not use a request body; SECURITY.md gives the size it reads and drops. The access log shows the method, the path and the status, without the query string.
