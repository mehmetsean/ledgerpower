# ledgerpower in two minutes

## What it solves

A Power Platform solution kept as text in git can look fine and still be broken. A successful pack does not read the custom connector or the deployment settings file, and without an environment nobody can tell which parts ever ran. This repo holds one small accounts payable solution and a checker for each kind of file in it. Every part carries a label: ran locally, checked as text, or written and not run yet. Nothing has been imported into a Power Platform environment.

## What is in it

- A code component, `AgingBuckets` (TypeScript), that groups open invoices into 5 age groups, tested in Node with jsdom.
- Dataverse files for 3 tables, 2 relationships, 3 security roles and a small model-driven app, written by `tools/gen_entities.py`.
- A custom connector (Swagger 2.0) and a read-only Python API over synthetic data that the connector describes.
- An invoice approval cloud flow with 2 environment variables and 2 connection references, plus a local model that runs the flow file.
- 4 Power Fx formulas as text, run on the open-source Power Fx interpreter in .NET tests.
- Python checkers for the solution files, the connector, the flow and the settings file, and a proof script for a real environment that prints its plan with `--dry-run` and has never been run against one.

All data is synthetic and comes from synthbiz at a pinned commit (see [DATA.md](../DATA.md)).

## How to run it

Without installing anything, with Python 3.12 or later, from the repo root:

```
PYTHONPATH=src python3 -m ledgerpower.proof.run --dry-run
PYTHONPATH=src python3 -m ledgerpower.solutioncheck solution/src
PYTHONPATH=src python3 -m ledgerpower.connectorcheck connector/apiDefinition.swagger.json connector/apiProperties.json
```

and open `demo/index.html` in a browser. The full check needs .NET SDK 11, uv, Node 22 with npm, git and perl ([setup.md](setup.md)):

```
make setup
make check
```

## What it shows

- Planted defects: on 22 defects planted to match the checker rules, the checkers found 22 and a baseline of well formed files plus a successful pack found 2. The defects were written to hit the rules, so the high count is expected by construction ([benchmark.md](benchmark.md)).
- The age bucket code in TypeScript and in Python gives the same results on one shared table of edge cases (`tests/aging-cases.json`).
- The README numbers are recomputed by `make readme`, which fails on a difference.

On 2026-12-09 the three commands above, the API steps in [setup.md](setup.md) and the Python and Node checks were run again on a Linux machine without .NET and passed. The .NET steps (`make fx`, `make pack`, `make bench`) were not run there; they pass in the CI workflow on `ubuntu-latest`. The limits of each part are listed in the README and in [local-limits.md](local-limits.md).
