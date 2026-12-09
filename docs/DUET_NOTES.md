# Duet notes

Short notes on decisions made during unattended review work, one line each.

- 2026-12-09: the review machine had no .NET SDK, so `make fx`, `make pack`, `make bench` and the round trip tests were not run there. They were judged by the CI run on main, which passed every step.
- 2026-12-09: CONTRIBUTING.md repeats the README rule (no outside code contributions, bug reports by issue are fine) instead of inviting pull requests.
- 2026-12-09: the proof script was run only with `--dry-run`. Running it for real needs a Power Platform environment and credentials, so it was skipped.
- 2026-12-09: no Dependabot file and no README badges were added. Neither existed before, and adding a Dependabot file is a choice for the owner.
- 2026-12-09: `npm ci` in `component/` warns that eslint 9.39.5 is no longer supported. It was left as is, because moving to a new eslint major is a choice for the owner and needs the lock file rebuilt.
- 2026-12-09: `tests/test_flowcheck.py::test_many_links_under_a_huge_name_are_checked_quickly` has a 10 second limit and failed once on a heavily loaded machine, then passed on a rerun. It was left as is.
