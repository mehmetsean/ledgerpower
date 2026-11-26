# ADR 10: The proof is planned to run on a trial environment that is deleted after

Status: accepted. The proof has never been run.

Context: import, the connector, the flow run and role enforcement need a live environment. Microsoft's page on trial environments says that a standard trial is time limited and is deleted afterwards (https://learn.microsoft.com/power-platform/admin/trial-environments, read 2026-11-25).

Options:

- Run the checks in CI against an environment. A workflow would hold a credential, and the environment would have to stay.
- A script that one person runs by hand against an environment that person owns and can throw away.

Decision: the script `python -m ledgerpower.proof.run` and the same steps as clicks in [proof.md](../proof.md). It reads its settings from environment variables, refuses a host outside `.dynamics.com` and needs `--yes` and the target host typed on the console. It starts only when the CLI has no sign-in profile, because it ends with `pac auth clear`. It deletes only what it created.

Consequences:

- No test or workflow signs in. The tests use the dry run and a fake runner.
- Deleting an unmanaged solution removes only the solution container, and its components stay in the environment (https://learn.microsoft.com/power-platform/alm/solution-concepts-alm, read 2026-11-25). So the environment should be one that can be deleted whole.
- The CLI has no command to delete a connector (`pac connector` lists `list`, `init`, `create`, `download` and `update`), so the script deletes it through the Web API and creates it only when it holds a web token.
- The client secret is passed to `pac auth create` on its command line. The script never prints or stores it, but other processes of the same machine can read command lines while the command runs.
