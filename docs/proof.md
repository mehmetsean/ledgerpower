# Proof on a real environment

**This has never been run.** No step below was tried against any environment. The script was run only as a dry run and with a fake runner in the tests. Command names and options come from the help text of the pinned CLI; Web API paths and reply fields are written from our reading of the documentation and were not checked against a service.

## What you need

- An environment with a Dataverse database that you own and can delete, for example a trial. Never an employer or school tenant. Use nothing real in it.
- This repo after `make setup` ([setup.md](setup.md)).
- The synthetic data: `.venv/bin/synthbiz generate --seed 42 --months 12 --size small --anomaly-rate 0.02 --out data/csv`
- A Power Platform CLI with no sign-in profile on this machine (`dotnet tool run pac auth list`). The script stops when it finds one, because it ends with `pac auth clear`, which removes every profile.
- For the web steps (checks, seed rows, connector, flow): an app registration with a secret, added to the environment as an application user with a role that allows these steps. Without it you sign in through the browser, and the script skips those steps.

## See the plan first

```
.venv/bin/python -m ledgerpower.proof.run --dry-run
```

It prints every command and web call with sample values and runs none. The stored copy is `tests/fixtures/proof_dry_run.txt`.

## Settings

The script reads these environment variables and no settings file of yours.

| Variable | Needed | Value |
| --- | --- | --- |
| `LEDGERPOWER_ENV_URL` | yes | `https://<name>.<region>.dynamics.com/`; any other host is refused |
| `LEDGERPOWER_TENANT_ID` | yes | the tenant id |
| `LEDGERPOWER_APP_ID`, `LEDGERPOWER_CLIENT_SECRET` | both or none | the app registration |
| `LEDGERPOWER_DATAVERSE_CONNECTION_ID`, `LEDGERPOWER_APPROVALS_CONNECTION_ID` | for the import | from the two connections you create first |
| `LEDGERPOWER_APPROVER_EMAIL` | for the import | who gets the approval request |
| `LEDGERPOWER_API_HOST`, `LEDGERPOWER_API_KEY` | no | a public https host that runs the API, and its key |

Set the secret without typing it into your shell history, for example with `read -rs LEDGERPOWER_CLIENT_SECRET && export LEDGERPOWER_CLIENT_SECRET`.

## Run it

```
.venv/bin/python -m ledgerpower.proof.run --yes
```

Without `--yes` it refuses. Each step has its own error handling: a failed step is recorded and the next one runs. The first three steps are different: if sign-in, the environment check or the check that no solution named `ledgerpower` exists fails, nothing else runs. The teardown runs after a failed step and after Ctrl+C. A Ctrl+C during a teardown step ends that step and the next one still runs. An interrupted step is recorded as failed. Output that can no longer be written (for example a closed pipe) does not stop the run or the teardown. A killed process or a lost machine stops the teardown.

## The same steps as clicks

1. Sign in at make.powerapps.com and pick the environment. Open Solutions. Stop if a solution named `ledgerpower` is there.
2. Open Connections. Create one Microsoft Dataverse connection and one Approvals connection and note the id of each (we expect it in the address of the connection page; not checked).
3. On your machine run `make pack`. The zip is `solution/bin/Debug/ledgerpower.zip` (the script copies it to `out/ledgerpower.zip`).
4. In Solutions choose Import solution, pick the zip, choose the two connections, set the approver address and the threshold (100000 cents), and publish.
5. Check that the solution is listed, that the tables `tzk_vendor`, `tzk_invoice` and `tzk_approval` and the three Ledgerpower roles exist, and that the AgingBuckets component is listed.
6. Open the invoice table and add one vendor and 20 invoices from `data/csv/ap_invoices.csv`. Count the rows. If the flow is already on, invoices at or above the threshold send approval requests.
7. Open Custom connectors, import `connector/apiDefinition.swagger.json`, and look at the validation area. Set the host to your API host first. If you have no reachable host, record the call as not run. The script calls the host directly, not through the connector. A call through the connector would be a test call on the connector page (not checked).
8. Turn the flow on. Create one invoice of 2500.00 (250000 cents) and one of 50.00 (5000 cents), with an entering user other than the approver.
9. Answer the approval request for the larger one. This click is yours: the script waits and asks you to do it.
10. Look at the approval rows of both invoices and at the flow run history.
11. Take the screenshots listed below.
12. Clean up: delete the approval rows, the invoices and the vendor you added, delete the connector, delete the solution, and delete the sign-in profile if you made one.

Deleting an unmanaged solution removes only the solution container. The tables, roles, app, flow, variables and component stay in the environment (https://learn.microsoft.com/power-platform/alm/solution-concepts-alm, read 2026-11-25). Delete the trial environment, or remove them by hand. The script checks only for the solution, not for these parts, so use a fresh environment for each run.

## Evidence

The script writes `evidence/<UTC timestamp>/results.json` (steps, status, commands with placeholders, error text, what is left over) and `screenshots.md`. The folder is ignored by git.

Before the files are written, the values of the variables above, ids, addresses, email addresses, home folder names and the names the CLI prints after "Connected as" and similar words are replaced by placeholders. Web errors are stored as a method and a status number, without the reply text. A display name that appears in a CLI error in another form is not recognized. **Read the files before you share them, and blur names, ids and addresses in screenshots.**

Screenshots to take by hand:

1. The solution component list
2. The table columns
3. The privilege grid of one role
4. The component on the model-driven view
5. The connector definition page with its validation area
6. The flow designer
7. One flow run history
8. The approval request
9. The environment variables page

## What the script deletes

Only what the same run created: the rows whose ids it made itself, the approval rows that point to those invoices, the connector whose id is new in the connector list after its create command, the solution when its import was started after the list showed none of that name, the temp folder with the filled settings copy (only when it holds nothing else), and the sign-in profile it made on a machine that had none. Anything it could not delete is printed under "Left over".
