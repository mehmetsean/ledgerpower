import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

TIMEOUT_SECONDS = 300
OUTPUT_CUT = 80


class PacError(Exception):
    pass


def clean(text: str, limit: int = OUTPUT_CUT) -> str:
    escaped = text[:limit].encode("unicode_escape").decode("ascii")
    return escaped[:limit]


def run_command(
    command: Sequence[str], cwd: Path, timeout: int = TIMEOUT_SECONDS
) -> str:
    env = dict(os.environ)
    env["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
    env["DOTNET_NOLOGO"] = "1"
    env["PP_TOOLS_TELEMETRY_OPTOUT"] = "1"
    try:
        done = subprocess.run(
            list(command),
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise PacError(f"command timed out after {timeout} s") from None
    except OSError as error:
        raise PacError(f"command could not start: {clean(str(error))}") from None
    if done.returncode != 0:
        tail = (done.stdout + done.stderr).strip()[-OUTPUT_CUT:]
        raise PacError(
            f"command failed with exit code {done.returncode}: {clean(tail)}"
        )
    return done.stdout


def run_pac(args: Sequence[str], repo_root: Path) -> str:
    return run_command(["dotnet", "tool", "run", "pac", *args], repo_root)
