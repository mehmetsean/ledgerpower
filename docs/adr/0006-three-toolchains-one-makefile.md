# ADR 6: Three toolchains behind one Makefile

Status: accepted.

Context: the component needs Node, the CLI and the Power Fx interpreter need .NET, and the API, the checkers and the synthetic data need Python.

Options:

- Write every part in one language. The component and the interpreter fix two of the three, so this would mean a copy of the logic in place of a test of it.
- One task runner per toolchain, each with its own commands.
- Keep the three and run each through Makefile targets.

Decision: one Makefile. The workflow calls the same targets that a local machine runs, and `tests/test_docs.py` compares the workflow steps with the Makefile and the README. Versions are pinned in `.nvmrc`, `component/package-lock.json`, `global.json`, `.config/dotnet-tools.json` and `requirements-dev.txt`.

Consequence: setup needs three installs. `make setup` covers the steps; [setup.md](../setup.md) lists what has to be there first.
