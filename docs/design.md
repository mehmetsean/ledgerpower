# Design

## Problem

Power Platform parts can be edited in a browser designer. This project is meant to let a reader see how the parts fit, run a test, and tell what was checked.

## Constraints

- No sign-in and no environment in tests, CI or build work.
- Synthetic data only.
- Free local tools only. What no local tool can run is labeled as not run.
- Microsoft documentation and the pinned CLI are the only sources for file formats. Where neither says, the file is our reading.

## Options

| Question | Options | Choice and cost | Record |
| --- | --- | --- | --- |
| Solution layout | YAML by hand; XML from the CLI | XML: the CLI writes and packs it. The YAML layout is left out | [ADR 1](adr/0001-xml-solution-layout.md) |
| Component | React; plain DOM | Plain DOM: no framework, redraws the whole table | [ADR 2](adr/0002-plain-dom-component.md) |
| Connector | generated OpenAPI 3; hand-written 2.0 | Hand-written with contract tests: must be kept in step by hand | [ADR 3](adr/0003-hand-written-swagger.md) |
| Flow checks | none; a checker and a model | Checker and model: they can differ from the service | [ADR 4](adr/0004-flow-checker-and-model.md) |
| Formulas | copy in another language; open-source interpreter | Interpreter: not the app runtime | [ADR 5](adr/0005-powerfx-open-interpreter.md) |
| Toolchains | one language; three behind a Makefile | Three: three installs | [ADR 6](adr/0006-three-toolchains-one-makefile.md) |
| CLI version | global tool; local tool | Local, pinned | [ADR 7](adr/0007-cli-pinned-as-local-tool.md) |
| App | canvas by hand; model-driven XML | One small model-driven app | [ADR 8](adr/0008-no-canvas-app.md) |
| Tables and money | one table; three tables, two money columns | Three tables; the two money columns can drift apart | [ADR 9](adr/0009-dataverse-tables-and-cents.md) |
| Real platform | CI with a credential; a script run by hand | A script, never run against an environment | [ADR 10](adr/0010-proof-on-a-trial-environment.md) |

## Design

```mermaid
flowchart LR
  data[synthbiz CSV] --> api[Read-only API]
  data --> demo[Demo pages]
  swagger[Swagger file] --- api
  component[AgingBuckets] --> demo
  component --> zip[Solution zip]
  files[Tables, roles, app, flow, variables] --> zip
  checks[Checkers and flow model] --- files
  formulas[Power Fx files] --- cases[Shared case file]
  cases --- component
  zip -.never run.-> env[Environment]
```

- `component/`: the code component. The same bucket edges are checked in TypeScript, Python and Power Fx against `tests/aging-cases.json`.
- `solution/src/`: the solution files. `tools/gen_entities.py` writes the table, relationship and role files.
- `src/ledgerpower/`: the API, the checkers, the flow model, the mutator and the proof script. Checkers return a list of findings and do not raise on bad files.
- `powerfx/`: the .NET test project for `formulas/`.
- `benchmarks/`, `component/bench/`, `tools/`, `scripts/`: measurements, generators and the README check.

The typed interfaces and every checker rule are in [spec.md](spec.md).

## Complexity

| Part | Cost |
| --- | --- |
| `buildBuckets` | one pass, O(n) time, O(1) extra memory for five groups |
| Filter per bucket (baseline) | O(b n) for b groups |
| `render` | O(b) nodes |
| API | O(n log n) once to sort by id, O(n) per list or aging request, O(1) per lookup |
| Solution checker | O(files plus references), apart from the lookup rule, which scans the relationships for each lookup column |
| Flow checker | one topological sort, O(actions plus links); the sets of earlier actions are O(actions times links) |
| Flow model run | O(actions times links) to load the file, then O(actions plus links) |
| Planted defect run | O(m times (one pack plus the validators)) for m copies |

## Measured

[benchmark.md](benchmark.md) compares the validators with a plain pack, and `buildBuckets` with a filter per bucket.

## Limits

The README lists them. The main one: nothing here was imported into an environment.
