# Proof on a real environment

**This has never been run.** No step below was tried against any environment. The script was run only as a dry run and with a fake runner in the tests. Command names and options come from the help text of the pinned CLI; Web API paths and reply fields are written from our reading of the documentation and were not checked against a service. The page and button names in the click steps are also our reading and were not checked.

## What you need

- An environment with a Dataverse database that you own and can delete, for example a trial. Never an employer or school tenant. Use nothing real in it.
- This repo after `make setup` ([setup.md](setup.md)).
- The synthetic data, which the script looks for before any import: `.venv/bin/synthbiz generate --seed 42 --months 12 --size small --anomaly-rate 0.02 --out data/csv`
- A Power Platform CLI with no sign-in profile on this machine (`dotnet tool run pac auth list`). The script stops when it finds one, because it ends with `pac auth clear`, which removes every profile.
- For the web steps (checks, seed rows, connector, flow): an app registration with a secret, added to the environment as an application user with a role that allows these steps. Without it the CLI is asked to sign in with no secret (we expect a browser sign-in; not checked), and the script skips those steps. For this sign-in the CLI gets the terminal, so that an address or a code it prints is visible (not checked).

## See the plan first

```
.venv/bin/python -m ledgerpower.proof.run --dry-run
```

It prints every command and web call with sample values and runs none. The stored copy is `tests/fixtures/proof_dry_run.txt`.

## Settings

The script reads these environment variables and no settings file of yours.

| Variable | Needed | Value |
| --- | --- | --- |
| `LEDGERPOWER_ENV_URL` | yes | `https://<name>.<region>.dynamics.com/`; a host that does not end in `.dynamics.com` is refused |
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

Without `--yes` it refuses. With `--yes` it prints the plan with sample values, then the real target host, and waits until you type that host. Anything else stops it before any command or web call. The host is shown on the console only and is not written to the evidence. Each step has its own error handling: a failed step is recorded and the next one runs. The first three steps are different: if sign-in, the environment check or the check that no solution named `ledgerpower` exists fails, nothing else runs. The teardown runs after a failed step and after Ctrl+C. A Ctrl+C during a teardown step ends that step and the next one still runs. An interrupted step is recorded as failed. Output that can no longer be written (for example a closed pipe) does not stop the run or the teardown. A killed process or a lost machine stops the teardown.

A step that reads results fails when the result is not there. The row count has to be a number of at least 20. After the two test invoices, the larger one needs at least one approval row, and each of its rows has to carry Approved or Rejected: Missing, TimedOut or no decision fails the step, and the decision is printed. The smaller one needs no row, and at least one flow run has to be read. The status of a flow run is not read. The live API call needs a JSON aging report for the asked date with at least one open invoice. For CLI commands the script relies on the exit code, and it does not read the flow state back after changing it. We do not know that the 60 second waits are long enough.

After the import and the checks that follow it, the script turns the flow off before it adds any row, so that the seed invoices are meant to send no approval request. If that fails, no seed invoice is added.

## The same steps as clicks

1. Sign in at make.powerapps.com and pick the environment. Open Solutions. Stop if a solution named `ledgerpower` is there.
2. Open Connections. Create one Microsoft Dataverse connection and one Approvals connection and note the id of each (we expect it in the address of the connection page; not checked).
3. On your machine run `make pack`. The zip is `solution/bin/Debug/ledgerpower.zip` (the script copies it to `out/ledgerpower.zip`).
4. In Solutions choose Import solution, pick the zip, choose the two connections, set the approver address and the threshold (100000 cents), and publish.
5. Check that the solution is listed, that the tables `tzk_vendor`, `tzk_invoice` and `tzk_approval` and the three Ledgerpower roles exist, and that the AgingBuckets component is listed.
6. Turn the flow off if it is on, because invoices at or above the threshold would send approval requests. Then open the invoice table and add one vendor and 20 invoices from `data/csv/ap_invoices.csv`. Count the rows: expect at least 20.
7. Open Custom connectors, import `connector/apiDefinition.swagger.json`, and look at the validation area. Set the host to your API host first. If you have no reachable host, record the call as not run. The script calls the host directly, not through the connector. A call through the connector would be a test call on the connector page (not checked).
8. Turn the flow on. Create one invoice of 2500.00 (250000 cents) and one of 50.00 (5000 cents), with an entering user other than the approver.
9. Answer the approval request for the larger one. This click is yours: the script waits and asks you to do it.
10. Look at the approval rows of both invoices and at the flow run history. Expect at least one row for the larger invoice, each with the decision Approved or Rejected (Missing or TimedOut means the flow did not get a usable answer or a step failed), none for the smaller one, and at least one run. The script does not read the status of the run, so look at it here.
11. Take the screenshots listed below.
12. Clean up: turn the flow off, then delete the approval rows, the invoices and the vendor you added, delete the connector, delete the solution, and delete the sign-in profile if you made one.

Deleting an unmanaged solution removes only the solution container. The tables, roles, app, flow, variables and component stay in the environment (https://learn.microsoft.com/power-platform/alm/solution-concepts-alm, read 2026-11-25). Delete the trial environment, or remove them by hand. The script checks only for the solution, not for these parts, so use a fresh environment for each run.

## Evidence

The script exits with 1 when a step failed, when a teardown step failed or was skipped, or when it still holds something to clean up: rows, a flow that may be on, a connector it tried to create, the solution, the temp folder or the sign-in profile. A run without a service principal therefore exits with 1 once the import was tried, because it cannot turn the flow off. A run can still exit with 0 while "Left over" names open approval requests and the components of the solution: no step of the script can remove those (an approval waits for a person, and deleting an unmanaged solution keeps its components), so they are listed for the person and do not change the exit code. An error text longer than 400 characters keeps its first 100 and its last 295 characters, joined by " ... ".

The script writes `evidence/<UTC timestamp>/results.json` (steps, status, commands with placeholders, error text, what is left over) and `screenshots.md`. The folder is ignored by git.

Before the files are written, the values of the variables above and the names the CLI prints after "Connected as", "Welcome" and similar words are replaced by placeholders. In error text, step details and the left over list the script also replaces addresses with a scheme, email addresses, ids (8-4-4-4-12 or 32 hex characters), IPv4 and IPv6 addresses, some Microsoft host names without a scheme (such as those ending in `dynamics.com`, `microsoftonline.com` or `windows.net`; the list is in `src/ledgerpower/proof/config.py`), tokens that start with `eyJ` and home folder names. An environment name shorter than 8 characters is replaced only where it stands as a whole word. Web errors are stored as a method and a status number, without the reply text. Other host names without a scheme and a display name that appears in another form are not recognized. **Read the files before you share them, and blur names, ids and addresses in screenshots.**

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

Only what the same run created: the rows whose ids it made itself, the approval rows that point to those invoices, the connector whose id is new in the connector list after its create command, the solution when its import was started after the list showed none of that name, the temp folder with the filled settings copy (only when it holds nothing else), and the sign-in profile it made on a machine that had none. Anything it could not delete is printed under "Left over", each row with the name of its synthetic record (an invoice number, `PROOF-ABOVE`, `Synthetic proof vendor`).

The script also changes one thing it may not have created: it turns off the flow with the fixed id of this solution. After an import that did not return success, the teardown can turn off a flow with that id that was left from an earlier run. A 404 answer there is read as no flow with that id, although an import that is still running could add it later.

"Left over" also says what the script cannot settle: that approval requests may be open and the flow may still write approval rows once the two test invoices were sent, that the solution may exist or still be importing after an import that did not return success, that the flow may still be on, and that the components of the solution stay.
