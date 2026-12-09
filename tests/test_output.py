import io
import os
import subprocess
import sys

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ledgerpower.output import printable, quiet, run_cli
from tests.solution_support import ROOT

SWAGGER = "connector/apiDefinition.swagger.json"
COMMANDS = {
    "ledgerpower.solutioncheck": ["solution/src"],
    "ledgerpower.connectorcheck": [SWAGGER, "connector/apiProperties.json"],
    "ledgerpower.flowcheck": ["solution/src"],
    "ledgerpower.settings": ["solution/deployment-settings.json", "solution/src"],
    "ledgerpower.zipcheck": [],
    "ledgerpower.proof.run": ["--dry-run"],
    "ledgerpower.api.serve": ["--help"],
    "tools.stamp_version": ["--check"],
    "tools.build_demo": ["--help"],
    "tools.seed_approvals": ["--help"],
    "tools.gen_entities": ["--help"],
    "scripts.reproduce_readme": [],
    "benchmarks.planted": [],
}


def test_every_command_of_the_repo_is_listed() -> None:
    found = set()
    for folder in ("src", "tools", "scripts", "benchmarks"):
        for path in (ROOT / folder).rglob("*.py"):
            if 'if __name__ == "__main__":' in path.read_text(encoding="utf-8"):
                inside = path.relative_to(ROOT).with_suffix("")
                found.add(".".join(inside.parts).removeprefix("src."))
    assert found == set(COMMANDS)


@pytest.mark.parametrize("module", sorted(COMMANDS))
def test_a_closed_pipe_gives_no_traceback(module: str) -> None:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}
    read, write = os.pipe()
    os.close(read)
    try:
        done = subprocess.run(
            [sys.executable, "-B", "-m", module, *COMMANDS[module]],
            cwd=ROOT,
            stdout=write,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
            check=False,
            env=env,
        )
    finally:
        os.close(write)
    assert done.returncode == 1
    assert done.stderr == ""


def test_run_cli_passes_the_exit_code() -> None:
    def stop() -> int:
        raise SystemExit(2)

    assert run_cli(lambda: 3) == 3
    assert run_cli(stop) == 2


def test_run_cli_ends_quietly_on_a_closed_pipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Closed(io.StringIO):
        def flush(self) -> None:
            raise BrokenPipeError

        def fileno(self) -> int:
            return 99

    moved: list[int] = []
    monkeypatch.setattr(sys, "stdout", Closed())
    monkeypatch.setattr(os, "dup2", lambda source, target: moved.append(target))
    assert run_cli(lambda: 0) == 1
    assert moved == [99]


def test_printable_by_hand() -> None:
    assert printable("a ~\\b") == "a ~\\b"
    assert printable("\x1b\n\u202e\xe9") == "\\x1b\\n\\u202e\\xe9"


@given(st.text(max_size=60))
def test_printed_text_is_plain_ascii(text: str) -> None:
    seen: list[str] = []
    quiet(seen.append)(text)
    assert all(" " <= c <= "~" for c in seen[0])


@pytest.mark.parametrize("error", [BrokenPipeError(), ValueError("closed")])
def test_quiet_drops_output_errors(error: Exception) -> None:
    def dead(text: str) -> None:
        raise error

    quiet(dead)("x")
