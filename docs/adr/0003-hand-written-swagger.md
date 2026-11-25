# ADR 3: Hand-written Swagger 2.0 file, checked by contract tests

Status: accepted.

Context: a custom connector needs an OpenAPI 2.0 file. Version 3.0 is not supported, the file must be under 1 MB, header names and values must be ASCII, and when it holds several security definitions the first one is used ([connector definition page](https://learn.microsoft.com/connectors/custom-connectors/define-openapi-definition), read 2026-11-25). The API behind the connector is small: four read-only routes over three synthetic CSV files.

Options for the definition:

- Generate OpenAPI 3 from the API code and convert it to 2.0. The result is a version the connector page lists as not supported until a converter has run, so the converter is one more tool to pin, and the `x-ms-summary` fields still have to be added.
- Write the Swagger 2.0 file by hand and test the API against it.

Options for the API:

- A third-party web framework, added to the hashed requirements.
- No framework: a hand-written ASGI app on the Python standard library.

Options for the contract check:

- A third-party validator such as `jsonschema` or `openapi-spec-validator`, added to the hashed requirements.
- A small validator in this repo, `tests/contract.py`, for the schema keys the file uses.

Decision:

- The file is written by hand: `connector/apiDefinition.swagger.json`.
- The framework is none: `src/ledgerpower/api/app.py` is an ASGI application on the standard library. `src/ledgerpower/api/serve.py` runs it on 127.0.0.1 with `http.server`.
- The contract validator is `tests/contract.py`. No Python package was added.
- Spectral ([npm package](https://www.npmjs.com/package/@stoplight/spectral-cli)) is not used. It was not pinned or tried here. It would add npm packages for one file.

Where the files live: the two connector files are in the top-level folder `connector/`. A trial put them in the folder `Connectors/ledgerpower_api` under `solution/src`. `make pack` built a zip that held both files, and the zip check passed, but neither `solution.xml` nor `customizations.xml` named a connector, and the round trip test failed because `pac solution unpack` did not write the two files back. So the CLI did not treat them as a solution component, and they were moved out. The layout that the service uses for a connector inside a solution was not seen here, and this repo does not guess it.

Consequences:

- `tests/test_contract.py` compares the base path, the operations, the parameters, the documented status codes and the response schemas (keys, types, formats, patterns, lists of values and limits) with a table built from the constants of the app, calls the app to check the parameter rules, and checks that responses fit the schema for their status code. A route that exists only in the code is found only if it is added to the route table in `app.py`.
- `tests/contract.py` handles only the schema keys in the file and raises on any other key, on a key that does not apply to the type, on an unknown format and on a key beside `$ref`. It is not a full JSON Schema validator.
- No tool checked the file against the Swagger 2.0 specification, and no environment imported it. `make connector` runs this repo's own rules only.
- The app has one shared API key, no TLS, no rate limit and loads the CSV files once at start. The server holds at most 16 connections, drops one that is silent for 10 seconds and cuts any connection off after 15 seconds, so a few slow clients can still make others wait or be refused. The server is for a run on one machine.
- The `status` filter of the API (`open` or `paid`) comes from the payment rows. It is not the status choice of the `tzk_invoice` table.
- The host in the file is a placeholder that ends in `.invalid`, so a connector made from it cannot call anything until the host is changed.
