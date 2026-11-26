import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from typing import IO, Protocol

from ledgerpower.proof.config import PREFIX
from ledgerpower.synthmap import read_rows

COMMAND_SECONDS = 3900
WEB_SECONDS = 60
MAX_REPLY = 5_000_000
SEED_COLUMNS = ("invoice_id", "invoice_date", "due_date", "amount_cents")
TEMP_FILES = ("filled-settings.json", "apiDefinition.swagger.json")


class ProofError(Exception):
    pass


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes


class Runner(Protocol):
    def command(self, argv: Sequence[str]) -> str: ...

    def terminal(self, argv: Sequence[str]) -> None: ...

    def ask(self, text: str) -> str: ...

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply: ...

    def pause(self, text: str) -> None: ...

    def sleep(self, seconds: int) -> None: ...

    def read_text(self, path: Path) -> str: ...

    def seed_rows(self, folder: Path) -> list[dict[str, str]]: ...

    def copy(self, source: Path, target: Path) -> None: ...

    def temp_folder(self) -> Path: ...

    def write_text(self, path: Path, text: str) -> None: ...

    def remove_folder(self, folder: Path) -> None: ...

    def save(self, folder: Path, files: Mapping[str, str]) -> None: ...


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> None:
        return None


def child_env(env: Mapping[str, str]) -> dict[str, str]:
    kept = {k: v for k, v in env.items() if not k.upper().startswith(PREFIX)}
    kept["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
    kept["DOTNET_NOLOGO"] = "1"
    kept["PP_TOOLS_TELEMETRY_OPTOUT"] = "1"
    return kept


@contextmanager
def child_errors() -> Iterator[None]:
    try:
        yield
    except subprocess.TimeoutExpired:
        raise ProofError("command timed out") from None
    except OSError as error:
        raise ProofError(f"command could not start: {error.strerror}") from None


class RealRunner:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.opener = urllib.request.build_opener(NoRedirect)

    def command(self, argv: Sequence[str]) -> str:
        with child_errors():
            done = subprocess.run(
                list(argv),
                cwd=self.root,
                env=child_env(os.environ),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=COMMAND_SECONDS,
                check=False,
            )
        output = done.stdout + done.stderr
        if done.returncode != 0:
            raise ProofError(f"exit code {done.returncode}: {output.strip()}")
        return output

    def terminal(self, argv: Sequence[str]) -> None:
        with child_errors():
            done = subprocess.run(
                list(argv),
                cwd=self.root,
                env=child_env(os.environ),
                timeout=COMMAND_SECONDS,
                check=False,
            )
        if done.returncode != 0:
            raise ProofError(f"exit code {done.returncode}: see the console")

    def ask(self, text: str) -> str:
        try:
            return input(text)
        except (EOFError, OSError, ValueError):
            return ""

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        if not url.startswith("https://"):
            raise ProofError("only https requests are sent")
        request = urllib.request.Request(
            url, data=body, headers=dict(headers), method=method
        )
        try:
            with self.opener.open(request, timeout=WEB_SECONDS) as response:
                return Reply(response.status, response.read(MAX_REPLY))
        except urllib.error.HTTPError as error:
            return Reply(error.code, error.read(MAX_REPLY))
        except (OSError, ValueError) as error:
            raise ProofError(f"request failed: {error}") from None

    def pause(self, text: str) -> None:
        input(f"{text} Then press Enter. ")

    def sleep(self, seconds: int) -> None:
        time.sleep(seconds)

    def read_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def seed_rows(self, folder: Path) -> list[dict[str, str]]:
        return read_rows(folder / "ap_invoices.csv", SEED_COLUMNS)

    def copy(self, source: Path, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

    def temp_folder(self) -> Path:
        return Path(tempfile.mkdtemp(prefix="ledgerpower-proof-"))

    def write_text(self, path: Path, text: str) -> None:
        path.write_text(text, encoding="utf-8")

    def remove_folder(self, folder: Path) -> None:
        found = list(folder.iterdir())
        plain = all(
            p.name in TEMP_FILES and stat.S_ISREG(p.lstat().st_mode) for p in found
        )
        if folder.is_symlink() or not plain:
            raise ProofError("the temp folder holds something else; left as it is")
        for path in found:
            path.unlink()
        folder.rmdir()

    def save(self, folder: Path, files: Mapping[str, str]) -> None:
        folder.mkdir(parents=True, exist_ok=False)
        for name, text in files.items():
            (folder / name).write_text(text, encoding="utf-8")


class DryRunner:
    def __init__(self, host: str) -> None:
        self.host = host
        self.imported = False
        self.connector = False
        self.above = ""

    def terminal(self, argv: Sequence[str]) -> None:
        pass

    def ask(self, text: str) -> str:
        return self.host

    def command(self, argv: Sequence[str]) -> str:
        line = " ".join(argv)
        if " auth list" in line:
            return "No profiles were found on this computer."
        if " org who" in line:
            return f"Org URL: https://{self.host}/"
        if " solution import " in line:
            self.imported = True
        if " solution list " in line:
            found = [{"SolutionUniqueName": "ledgerpower"}] if self.imported else []
            return json.dumps(found)
        if " connector create " in line:
            self.connector = True
        if " connector list " in line and self.connector:
            return "00000000-0000-0000-0000-0000000000c1 ledgerpower accounts payable"
        return ""

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        if method == "GET":
            data: dict[str, object] = {"value": [], "@odata.count": 20}
            if "tzk_approvals?$filter" in url:
                if self.above and self.above in url:
                    row = {
                        "tzk_approvalid": "00000000-0000-0000-0000-0000000000a1",
                        "tzk_decision": 512900000,
                    }
                    data["value"] = [row]
            elif "/aging?" in url:
                data = {"as_of": url.rsplit("=", 1)[-1], "open_count": 1}
            elif "?$filter=name" in url or "flowruns?" in url:
                data["value"] = [{}]
            elif "EntityDefinitions(LogicalName='" in url:
                data["LogicalName"] = url.split("'")[1]
            return Reply(200, json.dumps(data).encode())
        if method == "POST" and "login.microsoftonline.com" in url:
            return Reply(200, b'{"access_token": "dry-run-token"}')
        if method == "POST" and body is not None:
            row = json.loads(body)
            if row.get("tzk_name") == "PROOF-ABOVE":
                self.above = str(row["tzk_invoiceid"])
        return Reply(204, b"")

    def pause(self, text: str) -> None:
        pass

    def sleep(self, seconds: int) -> None:
        pass

    def read_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def seed_rows(self, folder: Path) -> list[dict[str, str]]:
        return [
            {
                "invoice_id": f"DRY-{n:02d}",
                "invoice_date": "2025-01-01",
                "due_date": "2025-01-31",
                "amount_cents": "100",
            }
            for n in range(1, 21)
        ]

    def copy(self, source: Path, target: Path) -> None:
        pass

    def temp_folder(self) -> Path:
        return Path("<temp folder>")

    def write_text(self, path: Path, text: str) -> None:
        pass

    def remove_folder(self, folder: Path) -> None:
        pass

    def save(self, folder: Path, files: Mapping[str, str]) -> None:
        pass
