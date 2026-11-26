import re
import shutil
from pathlib import Path

import pytest

from ledgerpower import pac
from tests import pac_support


def test_missing_dotnet_fails_when_ci_is_true(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setenv("CI", "true")
    with pytest.raises(pytest.fail.Exception, match=re.escape("dotnet is missing")):
        pac_support.require_dotnet()


def test_missing_dotnet_skips_on_a_local_machine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.delenv("CI", raising=False)
    with pytest.raises(pytest.skip.Exception, match=re.escape("dotnet is missing")):
        pac_support.require_dotnet()


@pytest.mark.parametrize("value", ["false", "1", "TRUE", ""])
def test_only_the_exact_text_true_counts_as_ci(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setenv("CI", value)
    with pytest.raises(pytest.skip.Exception, match=re.escape("dotnet is missing")):
        pac_support.require_dotnet()


def test_failed_command_error_is_cleaned_and_cut(tmp_path: Path) -> None:
    script = tmp_path / "fake"
    script.write_text("#!/bin/sh\nprintf '\\033[31m%0300d' 0\nexit 3\n")
    script.chmod(0o755)
    expected = "command failed with exit code 3: " + "0" * 80
    with pytest.raises(pac.PacError, match=f"^{re.escape(expected)}$"):
        pac.run_command([str(script)], tmp_path, timeout=20)


def test_slow_command_times_out(tmp_path: Path) -> None:
    with pytest.raises(pac.PacError, match=re.escape("command timed out after 1 s")):
        pac.run_command(["sleep", "5"], tmp_path, timeout=1)


def test_missing_program_is_a_clean_error(tmp_path: Path) -> None:
    with pytest.raises(pac.PacError, match=re.escape("command could not start: ")):
        pac.run_command([str(tmp_path / "nothing-here")], tmp_path, timeout=20)


@pytest.mark.parametrize(
    "name", ["DOTNET_CLI_TELEMETRY_OPTOUT", "PP_TOOLS_TELEMETRY_OPTOUT"]
)
def test_every_command_runs_with_telemetry_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv(name, "0")
    assert pac.run_command(["printenv", name], tmp_path, timeout=20) == "1\n"
