import argparse
import json
import os
import re
import sys
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlencode

from ledgerpower.money import cents_to_amount
from ledgerpower.notice import NOTICE
from ledgerpower.output import quiet, run_cli
from ledgerpower.proof.config import GUID, Config, ConfigError, Redactor, load_config
from ledgerpower.proof.runner import DryRunner, ProofError, RealRunner, Reply, Runner
from ledgerpower.synthmap import parse_cents, parse_date

ROOT = Path(__file__).resolve().parents[3]
SOLUTION = "ledgerpower"
PROFILE = "ledgerpower-proof"
FLOW_ID = "912307ca-68ed-5833-842f-7f72c9b39b56"
THRESHOLD_CENTS = 100_000
ABOVE_CENTS = 250_000
BELOW_CENTS = 5_000
SEED_COUNT = 20
OPEN = 512900000
DECISIONS = {
    512900000: "Approved",
    512900001: "Rejected",
    512900002: "TimedOut",
    512900003: "Missing",
}
ANSWERS = ("Approved", "Rejected")
LIVE_DAY = "2025-06-30"
WAIT_SECONDS = 60
ERROR_CUT = 400
ERROR_HEAD = 100
GAP = " ... "
TABLES = ("tzk_vendor", "tzk_invoice", "tzk_approval")
ROLES = ("Ledgerpower Clerk", "Ledgerpower Approver", "Ledgerpower Reader")
COMPONENT = "tzk_Tzk.AgingBuckets"
SETTINGS = "solution/deployment-settings.json"
SWAGGER = "connector/apiDefinition.swagger.json"
PROPERTIES = "connector/apiProperties.json"
BUILT_ZIP = "solution/bin/Debug/ledgerpower.zip"
OUT_ZIP = "out/ledgerpower.zip"
SCREENSHOTS = (
    "The solution component list",
    "The table columns",
    "The privilege grid of one role",
    "The component on the model-driven view",
    "The connector definition page with its validation area",
    "The flow designer",
    "One flow run history",
    "The approval request",
    "The environment variables page",
)
SAMPLE = Config(
    url="https://sample-org.crm.dynamics.com/",
    tenant="00000000-0000-0000-0000-000000000001",
    app_id="00000000-0000-0000-0000-000000000002",
    secret="sample-secret-value",
    dataverse_connection="sample-dataverse-connection",
    approvals_connection="sample-approvals-connection",
    approver="sample.approver@example.invalid",
    api_host="sample-api.example.net",
    api_key="sample-api-key-value",
)


class Skip(Exception):
    pass


@dataclass
class Record:
    name: str
    status: str
    detail: str
    commands: list[str]


def has_solution(output: str) -> bool:
    try:
        items = json.loads(output[output.index("[") : output.rindex("]") + 1])
        return any(
            str(value).casefold() == SOLUTION
            for item in items
            for value in item.values()
        )
    except (ValueError, AttributeError, TypeError, RecursionError):
        raise ProofError("cannot read the solution list") from None


def ids_for(output: str, title: str) -> set[str]:
    lines = [x for x in output.splitlines() if title.casefold() in x.casefold()]
    return {found.lower() for line in lines for found in GUID.findall(line)}


def shorten(text: str) -> str:
    if len(text) <= ERROR_CUT:
        return text
    tail = ERROR_CUT - ERROR_HEAD - len(GAP)
    return text[:ERROR_HEAD] + GAP + text[-tail:]


def decision_name(value: object) -> str:
    if value is None:
        return "no value"
    return DECISIONS.get(value, "unknown") if type(value) is int else "unknown"


class Proof:
    def __init__(
        self,
        config: Config,
        runner: Runner,
        root: Path,
        new_id: Callable[[], str],
        say: Callable[[str], None],
        report: bool = True,
    ) -> None:
        self.config = config
        self.runner = runner
        self.root = root
        self.new_id = new_id
        self.say = quiet(say)
        self.report = report
        self.redact = Redactor(config)
        self.redact.add(sys.prefix, "<venv>")
        self.redact.add(str(root), "<repo>")
        self.redact.add(FLOW_ID, "<flow id>")
        self.records: list[Record] = []
        self.commands: list[str] = []
        self.token = ""
        self.signed_in = False
        self.packed = False
        self.settings: Path | None = None
        self.solution_ours = False
        self.imported = False
        self.import_tried = False
        self.parts_seen = False
        self.rows: list[tuple[str, str, str]] = []
        self.row_count = 0
        self.approval_count = 0
        self.flow_invoices: list[str] = []
        self.connector_tried = False
        self.connector_id = ""
        self.flow_on = False
        self.flow_ready = False
        self.folder: Path | None = None
        self.stopped: BaseException | None = None

    def log(self, kind: str, text: str) -> None:
        line = f"{kind}: {self.redact.shown(text)}"
        self.commands.append(line)
        self.say(f"  {line}")

    def attempt(self, name: str, step: Callable[[], str]) -> bool:
        self.commands = []
        self.say(f"[{name}]")
        status, detail = "ok", ""
        try:
            detail = step()
        except Skip as reason:
            status, detail = "skipped", str(reason)
        except Exception as error:
            status = "failed"
            text = f"{type(error).__name__}: {error}"
            self.redact.learn(text)
            detail = shorten(self.redact(text))
        except BaseException:
            self.records.append(Record(name, "failed", "interrupted", self.commands))
            raise
        detail = self.redact(detail)
        self.records.append(Record(name, status, detail, self.commands))
        if self.report:
            self.say(f"  {status} {detail}".rstrip())
        return status == "ok"

    def pac(self, *args: str) -> str:
        argv = ["dotnet", "tool", "run", "pac", *args]
        self.log("run", " ".join(argv))
        output = self.runner.command(argv)
        self.redact.learn(output)
        return output

    def terminal(self, *args: str) -> None:
        argv = ["dotnet", "tool", "run", "pac", *args]
        self.log("run", " ".join(argv))
        self.runner.terminal(argv)

    def pause(self, text: str) -> None:
        self.log("click", text)
        self.runner.pause(text)

    def send(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        self.log("web", f"{method} {url}")
        return self.runner.request(method, url, headers, body)

    def sign_web(self) -> str:
        if not self.config.app_id:
            raise Skip("no service principal; see docs/proof.md for the clicks")
        url = (
            f"https://login.microsoftonline.com/{self.config.tenant}/oauth2/v2.0/token"
        )
        form = {
            "grant_type": "client_credentials",
            "client_id": self.config.app_id,
            "client_secret": self.config.secret,
            "scope": f"{self.config.url}.default",
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        reply = self.send("POST", url, headers, urlencode(form).encode())
        if reply.status != 200:
            raise ProofError(f"the token request returned {reply.status}")
        try:
            token = json.loads(reply.body)["access_token"]
        except (ValueError, LookupError, TypeError):
            token = ""
        plain = isinstance(token, str) and token.isascii() and token.isprintable()
        if not plain or not token:
            raise ProofError("the token reply holds no token")
        self.token = token
        self.redact.add(token, "<token>")
        return "token received"

    def api(
        self,
        method: str,
        path: str,
        body: Mapping[str, object] | None = None,
        missing_ok: bool = False,
    ) -> dict[str, object]:
        if not self.token:
            raise Skip("no web token")
        url = f"{self.config.url}api/data/v9.2/{path}"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "OData-Version": "4.0",
            "Content-Type": "application/json",
        }
        if method == "PATCH":
            headers["If-Match"] = "*"
        data = None if body is None else json.dumps(body).encode()
        self.log("web", f"{method} {url}")
        safe = quote(url, safe=":/?$=&()',@._-")
        reply = self.runner.request(method, safe, headers, data)
        gone = missing_ok and method in ("DELETE", "PATCH") and reply.status == 404
        if gone:
            return {"missing": True}
        if reply.status not in (200, 201, 204):
            raise ProofError(f"{method} returned {reply.status}")
        if method != "GET":
            return {}
        try:
            found = json.loads(reply.body)
        except (ValueError, RecursionError):
            found = None
        if not isinstance(found, dict):
            raise ProofError("the reply is not a JSON object")
        return found

    def values(self, path: str) -> list[dict[str, object]]:
        found = self.api("GET", path).get("value")
        if not isinstance(found, list) or not all(isinstance(x, dict) for x in found):
            raise ProofError("the reply holds no list")
        return found

    def need_folder(self) -> Path:
        if self.folder is None:
            self.folder = self.runner.temp_folder()
            self.redact.add(str(self.folder), "<temp folder>")
        return self.folder

    def sign_in(self) -> str:
        if "no profiles were found" not in self.pac("auth", "list").casefold():
            raise ProofError(
                "sign-in profiles exist; this run ends with pac auth clear, "
                "so it starts only with none"
            )
        args = ["auth", "create", "--name", PROFILE]
        args += ["--environment", self.config.url, "--tenant", self.config.tenant]
        if self.config.app_id:
            args += ["--applicationId", self.config.app_id]
            args += ["--clientSecret", self.config.secret]
        self.signed_in = True
        if self.config.app_id:
            self.pac(*args)
        else:
            self.terminal(*args)
        return "profile created"

    def check_target(self) -> str:
        output = self.pac("org", "who", "--environment", self.config.url)
        wanted = rf"://{re.escape(self.config.host)}(?![A-Za-z0-9.-])"
        if not re.search(wanted, output, re.IGNORECASE):
            raise ProofError("org who does not name the environment URL")
        return "the environment answers"

    def require_absent(self) -> str:
        output = self.pac(
            "solution", "list", "--environment", self.config.url, "--json"
        )
        if has_solution(output):
            raise ProofError(f"a solution named {SOLUTION} already exists")
        return "no solution of that name"

    def check_inputs(self) -> str:
        wanted = {
            "DATAVERSE_CONNECTION_ID": self.config.dataverse_connection,
            "APPROVALS_CONNECTION_ID": self.config.approvals_connection,
            "APPROVER_EMAIL": self.config.approver,
        }
        missing = [f"LEDGERPOWER_{name}" for name, value in wanted.items() if not value]
        if missing:
            raise ProofError(f"not set: {', '.join(missing)}")
        self.seeds()
        return "connection ids and approver are set, data/csv holds the seed rows"

    def seeds(self) -> list[dict[str, str]]:
        found = self.runner.seed_rows(self.root / "data" / "csv")[:SEED_COUNT]
        if len(found) < SEED_COUNT:
            raise ProofError(f"data/csv holds fewer than {SEED_COUNT} invoices")
        return found

    def pack(self) -> str:
        argv = ["make", "pack", f"VENV={sys.prefix}"]
        self.log("run", " ".join(argv))
        self.runner.command(argv)
        self.runner.copy(self.root / BUILT_ZIP, self.root / OUT_ZIP)
        self.packed = True
        return f"packed to {OUT_ZIP}"

    def fill_settings(self) -> str:
        self.check_inputs()
        doc = json.loads(self.runner.read_text(self.root / SETTINGS))
        values = {
            "tzk_approvalthresholdcents": str(THRESHOLD_CENTS),
            "tzk_approveremail": self.config.approver,
        }
        connections = {
            "tzk_ledgerpower_dataverse": self.config.dataverse_connection,
            "tzk_ledgerpower_approvals": self.config.approvals_connection,
        }
        for item in doc["EnvironmentVariables"]:
            item["Value"] = values[item["SchemaName"]]
        for item in doc["ConnectionReferences"]:
            item["ConnectionId"] = connections[item["LogicalName"]]
        target = self.need_folder() / "filled-settings.json"
        self.runner.write_text(target, json.dumps(doc, indent=2) + "\n")
        self.settings = target
        return "filled copy written outside the repo"

    def import_solution(self) -> str:
        if not self.packed or self.settings is None:
            raise Skip("no zip or no settings copy")
        self.require_absent()
        self.solution_ours = True
        self.import_tried = True
        self.flow_on = True
        self.pac(
            "solution",
            "import",
            "--environment",
            self.config.url,
            "--path",
            OUT_ZIP,
            "--settings-file",
            str(self.settings),
            "--publish-changes",
        )
        self.imported = True
        return "imported"

    def check_listed(self) -> str:
        output = self.pac(
            "solution", "list", "--environment", self.config.url, "--json"
        )
        if not has_solution(output):
            raise ProofError("the solution is not in the list")
        return "the solution is listed"

    def check_parts(self) -> str:
        if not self.imported:
            raise Skip("the import did not succeed")
        for table in TABLES:
            path = f"EntityDefinitions(LogicalName='{table}')?$select=LogicalName"
            if self.api("GET", path).get("LogicalName") != table:
                raise ProofError(f"table not found: {table}")
        for role in ROLES:
            if not self.values(f"roles?$filter=name eq '{role}'&$select=roleid"):
                raise ProofError(f"role not found: {role}")
        path = f"customcontrols?$filter=name eq '{COMPONENT}'&$select=name"
        if not self.values(path):
            raise ProofError("the component is not registered")
        return "3 tables, 3 roles and the component were read"

    def create(self, table: str, key: str, body: dict[str, object]) -> str:
        row = self.new_id()
        self.row_count += 1
        self.redact.add(row, f"<row id {self.row_count}>")
        self.rows.append((table, row, str(body["tzk_name"])))
        self.api("POST", table, {key: row, **body})
        return row

    def invoice(self, vendor: str, name: str, cents: int, dated: str, due: str) -> str:
        body: dict[str, object] = {
            "tzk_name": name,
            "tzk_vendor@odata.bind": f"/tzk_vendors({vendor})",
            "tzk_invoicedate": dated,
            "tzk_duedate": due,
            "tzk_amount": float(cents_to_amount(cents)),
            "tzk_amountcents": cents,
            "tzk_enteredby": "user-ap-clerk-1@example.invalid",
            "tzk_status": OPEN,
        }
        return self.create("tzk_invoices", "tzk_invoiceid", body)

    def vendor(self) -> str:
        body: dict[str, object] = {
            "tzk_name": "Synthetic proof vendor",
            "tzk_vendorcode": "PROOF-1",
        }
        return self.create("tzk_vendors", "tzk_vendorid", body)

    def load_rows(self) -> str:
        if not self.imported:
            raise Skip("the import did not succeed")
        if not self.token:
            raise Skip("no web token")
        if self.flow_on:
            raise Skip("the flow may be on, so no seed invoice is added")
        found = self.seeds()
        vendor = self.vendor()
        for row in found:
            self.invoice(
                vendor,
                row["invoice_id"],
                parse_cents(row["amount_cents"], "amount_cents"),
                parse_date(row["invoice_date"], "invoice_date").isoformat(),
                parse_date(row["due_date"], "due_date").isoformat(),
            )
        reply = self.api("GET", "tzk_invoices?$select=tzk_invoiceid&$count=true")
        total = reply.get("@odata.count")
        if type(total) is not int or total < SEED_COUNT:
            raise ProofError(
                f"{SEED_COUNT} invoices sent, but the table counts {total!r}"
            )
        return f"{SEED_COUNT} invoices sent, the table counts {total}"

    def connector(self) -> str:
        if not self.token:
            raise Skip("no web token, so the script could not delete a connector")
        text = self.runner.read_text(self.root / SWAGGER)
        doc = json.loads(text)
        title = doc["info"]["title"]
        listing = ["connector", "list", "--environment", self.config.url]
        before = self.pac(*listing)
        if title.casefold() in before.casefold():
            raise Skip("a connector with that title exists; it is left alone")
        definition = str(self.root / SWAGGER)
        if self.config.api_host:
            doc["host"] = self.config.api_host
            copy = self.need_folder() / "apiDefinition.swagger.json"
            self.runner.write_text(copy, json.dumps(doc, indent=2) + "\n")
            definition = str(copy)
        self.connector_tried = True
        try:
            self.pac(
                "connector",
                "create",
                "--environment",
                self.config.url,
                "--api-definition-file",
                definition,
                "--api-properties-file",
                str(self.root / PROPERTIES),
            )
        finally:
            new = ids_for(self.pac(*listing), title) - ids_for(before, title)
            if len(new) == 1:
                self.connector_id = new.pop()
                self.redact.add(self.connector_id, "<connector id>")
        if not self.connector_id:
            raise ProofError("the new connector id was not found in the list")
        return "connector created"

    def live_call(self) -> str:
        if not self.config.api_host or not self.config.api_key:
            raise Skip("LEDGERPOWER_API_HOST or LEDGERPOWER_API_KEY is not set")
        url = f"https://{self.config.api_host}/aging?as_of={LIVE_DAY}"
        headers = {"X-API-Key": self.config.api_key}
        reply = self.send("GET", url, headers, None)
        if reply.status != 200:
            raise ProofError(f"the API returned {reply.status}")
        try:
            found = json.loads(reply.body)
            day, count = found["as_of"], found["open_count"]
        except (ValueError, LookupError, TypeError, RecursionError):
            day, count = None, None
        if day != LIVE_DAY or type(count) is not int or count < 1:
            raise ProofError("the reply is not an aging report with open invoices")
        return (
            "the host sent an aging report; this call did not go through the connector"
        )

    def set_flow(self, state: int, status: int, missing_ok: bool = False) -> bool:
        body: dict[str, object] = {"statecode": state, "statuscode": status}
        reply = self.api("PATCH", f"workflows({FLOW_ID})", body, missing_ok)
        return not reply.get("missing")

    def hold_flow(self) -> str:
        if not self.imported:
            raise Skip("the import did not succeed")
        if not self.token:
            raise Skip("no web token")
        return self.flow_off()

    def turn_flow_on(self) -> str:
        if not self.imported:
            raise Skip("the import did not succeed")
        if not self.token:
            raise Skip("no web token")
        self.flow_on = True
        self.set_flow(1, 2)
        self.flow_ready = True
        return "flow turned on"

    def run_flow(self) -> str:
        if not self.flow_ready:
            raise Skip("the flow is not on")
        vendor = self.vendor()
        made = []
        for name, cents in (("PROOF-ABOVE", ABOVE_CENTS), ("PROOF-BELOW", BELOW_CENTS)):
            self.flow_invoices.append(name)
            row = self.invoice(vendor, name, cents, "2025-06-01", "2025-07-01")
            made.append(row)
        self.runner.sleep(WAIT_SECONDS)
        self.pause("Answer the approval request for invoice PROOF-ABOVE.")
        self.runner.sleep(WAIT_SECONDS)
        rows = []
        for row in made:
            path = (
                f"tzk_approvals?$filter=_tzk_invoice_value eq {row}"
                "&$select=tzk_decision"
            )
            rows.append(self.values(path))
        above, below = rows
        runs = len(self.values(f"flowruns?$filter=_workflow_value eq {FLOW_ID}"))
        names = [decision_name(x.get("tzk_decision")) for x in above]
        shown = f" ({', '.join(names)})" if names else ""
        found = (
            f"approval rows above: {len(above)}{shown}, below: {len(below)}, "
            f"flow runs read: {runs}"
        )
        answered = bool(names) and all(x in ANSWERS for x in names)
        if not answered or below or runs < 1:
            raise ProofError(f"not the expected result, {found}")
        return found

    def steps(self) -> None:
        first = (
            ("sign in", self.sign_in),
            ("check the environment", self.check_target),
            ("check no solution exists", self.require_absent),
        )
        for name, step in first:
            if not self.attempt(name, step):
                return
        for name, step in (
            ("web token", self.sign_web),
            ("check inputs", self.check_inputs),
            ("pack", self.pack),
            ("fill settings", self.fill_settings),
            ("import", self.import_solution),
            ("list the solution", self.check_listed),
            ("read tables, roles and component", self.check_parts),
            ("turn the flow off", self.hold_flow),
            ("load seed rows", self.load_rows),
            ("connector", self.connector),
            ("live API call", self.live_call),
            ("turn the flow on", self.turn_flow_on),
            ("run the flow", self.run_flow),
        ):
            self.attempt(name, step)

    def flow_off(self) -> str:
        there = self.set_flow(0, 1, missing_ok=not self.imported)
        self.flow_on = False
        return "flow turned off" if there else "no flow with that id was found"

    def delete_rows(self) -> str:
        errors = []
        for table, row, name in reversed(list(self.rows)):
            try:
                if table == "tzk_invoices":
                    self.delete_approvals(row)
                self.api("DELETE", f"{table}({row})", missing_ok=True)
                self.rows.remove((table, row, name))
            except Exception as error:
                errors.append(str(error))
        if errors:
            raise ProofError(f"{len(errors)} rows not deleted, first: {errors[0]}")
        return "the rows of this run are deleted"

    def delete_approvals(self, invoice: str) -> None:
        path = (
            f"tzk_approvals?$filter=_tzk_invoice_value eq {invoice}"
            "&$select=tzk_approvalid"
        )
        for found in self.values(path):
            row = str(found.get("tzk_approvalid"))
            if not GUID.fullmatch(row):
                raise ProofError("an approval row has no id")
            self.approval_count += 1
            self.redact.add(row, f"<approval id {self.approval_count}>")
            self.api("DELETE", f"tzk_approvals({row})", missing_ok=True)

    def delete_connector(self) -> str:
        self.api("DELETE", f"connectors({self.connector_id})")
        self.connector_id = ""
        self.connector_tried = False
        return "the connector of this run is deleted"

    def delete_solution(self) -> str:
        if not self.imported:
            output = self.pac(
                "solution", "list", "--environment", self.config.url, "--json"
            )
            if not has_solution(output):
                self.solution_ours = False
                return "no solution of that name is listed after the failed import"
            self.parts_seen = True
        self.pac(
            "solution",
            "delete",
            "--environment",
            self.config.url,
            "--solution-name",
            SOLUTION,
        )
        self.solution_ours = False
        return "solution deleted; its components stay in the environment"

    def remove_folder(self) -> str:
        assert self.folder is not None
        self.runner.remove_folder(self.folder)
        self.folder = None
        return "temp folder removed"

    def clear_auth(self) -> str:
        self.pac("auth", "clear")
        self.signed_in = False
        return "sign-in profile cleared"

    def cleanup(self, name: str, step: Callable[[], str]) -> None:
        try:
            self.attempt(name, step)
        except BaseException as stop:
            self.stopped = stop

    def teardown(self) -> None:
        if (self.rows or self.flow_on or self.connector_id) and self.config.app_id:
            self.cleanup("teardown: web token", self.sign_web)
        if self.flow_on:
            self.cleanup("teardown: turn the flow off", self.flow_off)
        if self.rows:
            self.cleanup("teardown: delete rows", self.delete_rows)
        if self.connector_id:
            self.cleanup("teardown: delete connector", self.delete_connector)
        if self.solution_ours:
            self.cleanup("teardown: delete solution", self.delete_solution)
        if self.folder is not None:
            self.cleanup("teardown: remove temp folder", self.remove_folder)
        if self.signed_in:
            self.cleanup("teardown: clear sign-in", self.clear_auth)
        if self.stopped is not None:
            raise self.stopped

    def left(self) -> list[str]:
        found = [
            f"row in {table}: {row}, named {name}" for table, row, name in self.rows
        ]
        if self.flow_invoices:
            found.append(
                "approval requests may be open, and the flow may still write "
                f"approval rows, for invoice {' and '.join(self.flow_invoices)}"
            )
        if self.flow_on:
            found.append("the flow may still be on")
        if self.connector_tried:
            found.append("a connector made by this run may exist")
        if self.import_tried and not self.imported:
            found.append(f"the solution {SOLUTION} may exist or still be importing")
        elif self.solution_ours:
            found.append(f"the solution {SOLUTION} may exist")
        if self.folder is not None:
            found.append(
                "a ledgerpower-proof folder with the filled settings in the system "
                "temp folder"
            )
        if self.signed_in:
            found.append("a sign-in profile may exist")
        if self.imported or self.parts_seen:
            found.append(
                "tables, roles, app, flow, variables and component of the unmanaged "
                "solution (deleting the solution does not delete them)"
            )
        return [self.redact(x) for x in found]

    def shown_record(self, record: Record) -> dict[str, object]:
        return {
            "name": record.name,
            "status": record.status,
            "detail": self.redact(record.detail),
            "commands": [self.redact.shown(x) for x in record.commands],
        }

    def evidence(self, stamp: str, left: list[str]) -> dict[str, str]:
        result = {
            "notice": NOTICE,
            "started": stamp,
            "sign_in": "service principal" if self.config.app_id else "interactive",
            "steps": [self.shown_record(r) for r in self.records],
            "left": [self.redact(x) for x in left],
        }
        shots = "".join(f"- [ ] {name}\n" for name in SCREENSHOTS)
        return {
            "results.json": json.dumps(result, indent=2) + "\n",
            "screenshots.md": f"# Screenshots to take by hand\n\n{shots}\n{NOTICE}\n",
        }

    def write_evidence(self, stamp: str, left: list[str]) -> None:
        folder = self.root / "evidence" / stamp
        try:
            self.runner.save(folder, self.evidence(stamp, left))
        except OSError as error:
            self.say(f"Evidence not written: {error.strerror}")

    def run(self, stamp: str) -> int:
        try:
            self.steps()
        finally:
            try:
                self.teardown()
            finally:
                left = self.left()
                if self.report:
                    self.say("Left over:" if left else "Nothing is left over.")
                    for line in left:
                        self.say(f"  {line}")
                self.write_evidence(stamp, left)
        return int(self.failed() or self.unfinished())

    def failed(self) -> bool:
        for record in self.records:
            if record.status == "failed":
                return True
            if record.name.startswith("teardown") and record.status != "ok":
                return True
        return False

    def unfinished(self) -> bool:
        return bool(
            self.rows
            or self.flow_on
            or self.connector_tried
            or self.solution_ours
            or self.folder is not None
            or self.signed_in
        )


def print_plan(say: Callable[[str], None], root: Path) -> None:
    numbers = iter(range(1, 1000))
    proof = Proof(
        SAMPLE,
        DryRunner(SAMPLE.host),
        root,
        lambda: f"00000000-0000-0000-0001-{next(numbers):012d}",
        say,
        report=False,
    )
    say("[confirm the target]")
    say("  ask: type the environment host that the console shows")
    proof.run("<UTC timestamp>")


def main(
    argv: Sequence[str],
    env: Mapping[str, str] | None = None,
    runner: Runner | None = None,
    root: Path = ROOT,
    say: Callable[[str], None] = print,
) -> int:
    say = quiet(say)
    parser = argparse.ArgumentParser(
        prog="python -m ledgerpower.proof.run", allow_abbrev=False
    )
    parser.add_argument("--dry-run", action="store_true", help="print the plan only")
    parser.add_argument("--yes", action="store_true", help="run on the environment")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return int(stop.code or 0)
    if args.dry_run:
        say("Dry run with sample values. Nothing is run, sent or written.")
        print_plan(say, root)
        return 0
    if not args.yes:
        say("Refused: add --yes to run on a real environment, or use --dry-run.")
        return 2
    try:
        config = load_config(os.environ if env is None else env)
    except ConfigError as error:
        say(f"Refused: {error}")
        return 2
    say("Plan (sample values):")
    print_plan(say, root)
    real = runner or RealRunner(root)
    say(f"Target host: {config.host}")
    typed = real.ask("Type the target host to start the run: ")
    if typed.strip().lower() != config.host:
        say("Refused: the typed host is not the target host. Nothing was run.")
        return 2
    say("Run:")
    proof = Proof(
        config,
        real,
        root,
        lambda: str(uuid.uuid4()),
        say,
    )
    return proof.run(datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main(sys.argv[1:])))
