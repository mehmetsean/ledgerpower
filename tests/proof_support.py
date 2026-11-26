import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from ledgerpower.proof.runner import DryRunner, ProofError, Reply

HOST = "contoso-test.crm4.dynamics.com"
TENANT = "11111111-2222-3333-4444-555555555555"
APP = "66666666-7777-8888-9999-aaaaaaaaaaaa"
SECRET = "Zq8~very.secret_value-42"
API_KEY = "kkkkkkkk-test-key"
TOKEN = "tttttttt-test-token"
PERSON = "Pat Example"
ENV = {
    "LEDGERPOWER_ENV_URL": f"https://{HOST}/",
    "LEDGERPOWER_TENANT_ID": TENANT,
    "LEDGERPOWER_APP_ID": APP,
    "LEDGERPOWER_CLIENT_SECRET": SECRET,
    "LEDGERPOWER_DATAVERSE_CONNECTION_ID": "dataverseconnection01",
    "LEDGERPOWER_APPROVALS_CONNECTION_ID": "approvalsconnection01",
    "LEDGERPOWER_APPROVER_EMAIL": "pat@contoso-test.onmicrosoft.com",
    "LEDGERPOWER_API_HOST": "api.contoso-test.net",
    "LEDGERPOWER_API_KEY": API_KEY,
}
SENSITIVE = (HOST, "contoso-test", TENANT, APP, SECRET, API_KEY, TOKEN, PERSON)
NEW_CONNECTOR = "00000000-0000-0000-0000-0000000000c1"
KEYS = {"tzk_vendors": "tzk_vendorid", "tzk_invoices": "tzk_invoiceid"}


class Fake(DryRunner):
    def __init__(
        self,
        fail_at: int = -1,
        interrupt_at: int = -1,
        profiles: bool = False,
        solution: bool = False,
        connector: bool = False,
        leak: bool = False,
    ) -> None:
        super().__init__(HOST)
        self.fail_at = fail_at
        self.interrupt_at = interrupt_at
        self.profiles = profiles
        self.old_solution = solution
        self.old_connector = connector
        self.leak = leak
        self.count = 0
        self.events: list[str] = []
        self.written: dict[str, str] = {}
        self.saved: dict[str, str] = {}
        self.removed: list[Path] = []
        self.made: list[str] = []
        self.terminals: list[str] = []
        self.asked: list[str] = []
        self.typed = HOST

    def tick(self, event: str) -> None:
        self.events.append(event)
        self.count += 1
        if self.count == self.interrupt_at:
            raise KeyboardInterrupt
        if self.count == self.fail_at:
            raise ProofError(
                f"Connected as {PERSON}\nboom pat@contoso-test.onmicrosoft.com at "
                f"https://{HOST}/x secret {SECRET} key {API_KEY} tenant {TENANT}"
            )

    def ask(self, text: str) -> str:
        self.asked.append(text)
        return self.typed

    def terminal(self, argv: Sequence[str]) -> None:
        line = " ".join(argv)
        self.terminals.append(line)
        self.tick(line)

    def command(self, argv: Sequence[str]) -> str:
        line = " ".join(argv)
        self.tick(line)
        if " auth list" in line and self.profiles:
            return "[1] * UNIVERSAL someone@example.invalid"
        if " solution list " in line and self.old_solution:
            return json.dumps([{"SolutionUniqueName": "LedgerPower"}])
        if " connector list " in line and self.old_connector:
            return f"{NEW_CONNECTOR} ledgerpower accounts payable"
        output = super().command(argv)
        if " org who" in line:
            return f"Connected as {PERSON}\n{output}"
        return output

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        table = url.rsplit("/", 1)[-1]
        if method == "POST" and table in KEYS and body is not None:
            self.made.append(f"{table}({json.loads(body)[KEYS[table]]})")
        self.tick(f"{method} {url}")
        if "login.microsoftonline.com" in url:
            return Reply(200, json.dumps({"access_token": TOKEN}).encode())
        if self.leak:
            return Reply(403, f"user {PERSON} {SECRET}".encode())
        return super().request(method, url, headers, body)

    def write_text(self, path: Path, text: str) -> None:
        self.written[path.name] = text

    def remove_folder(self, folder: Path) -> None:
        self.removed.append(folder)

    def save(self, folder: Path, files: Mapping[str, str]) -> None:
        self.saved = dict(files)
        self.saved_folder = folder
