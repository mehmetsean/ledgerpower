import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from tools.build_demo import choice_labels

from ledgerpower.notice import NOTICE
from ledgerpower.proof.config import (
    GUID,
    ConfigError,
    Redactor,
    api_host_name,
    load_config,
)
from ledgerpower.proof.run import DECISIONS, ROOT, SAMPLE, Proof, Record, main
from ledgerpower.proof.runner import DryRunner, ProofError, Reply
from ledgerpower.synthmap import SynthError
from tests.proof_support import ENV, HOST, NEW_CONNECTOR, SECRET, TOKEN, Fake
from tests.test_proof_run import full_run, result, statuses

OFF = {"statecode": 0, "statuscode": 1}
ON = {"statecode": 1, "statuscode": 2}
INTERACTIVE = {**ENV, "LEDGERPOWER_APP_ID": "", "LEDGERPOWER_CLIENT_SECRET": ""}
UNSURE = "the solution ledgerpower may exist or still be importing"
APPROVALS = "approval requests may be open"


class Answer(Fake):
    def __init__(self, part: str, reply: Reply) -> None:
        super().__init__()
        self.part = part
        self.reply = reply

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        found = super().request(method, url, headers, body)
        return self.reply if self.part in url else found


def detail(fake: Fake, name: str) -> str:
    steps = result(fake)["steps"]
    assert isinstance(steps, list)
    return next(str(s["detail"]) for s in steps if s["name"] == name)


@pytest.mark.parametrize(
    ("part", "reply", "step", "message"),
    [
        (
            "oauth2",
            Reply(401, b""),
            "web token",
            "the token request returned 401",
        ),
        ("oauth2", Reply(200, b"{"), "web token", "the token reply holds no token"),
        ("oauth2", Reply(200, b"[]"), "web token", "the token reply holds no token"),
        (
            "oauth2",
            Reply(200, b'{"access_token": 5}'),
            "web token",
            "the token reply holds no token",
        ),
        (
            "oauth2",
            Reply(200, b'{"access_token": "line\\nbreak"}'),
            "web token",
            "the token reply holds no token",
        ),
        (
            "EntityDefinitions",
            Reply(200, b"<html>"),
            "read tables, roles and component",
            "the reply is not a JSON object",
        ),
        (
            "roles?",
            Reply(200, b'{"value": 3}'),
            "read tables, roles and component",
            "the reply holds no list",
        ),
        (
            "roles?",
            Reply(200, b'{"value": []}'),
            "read tables, roles and component",
            "role not found: Ledgerpower Clerk",
        ),
        (
            "customcontrols",
            Reply(200, b'{"value": []}'),
            "read tables, roles and component",
            "the component is not registered",
        ),
        (
            "$select=tzk_approvalid",
            Reply(200, b'{"value": [{"tzk_approvalid": "x)"}]}'),
            "teardown: delete rows",
            "an approval row has no id",
        ),
    ],
)
def test_a_bad_reply_is_a_failed_step(
    part: str, reply: Reply, step: str, message: str
) -> None:
    fake = Answer(part, reply)
    assert full_run(fake)[0] == 1
    assert statuses(fake)[step] == "failed"
    assert message in detail(fake, step)
    assert fake.events[-1].endswith("auth clear")
    assert not any("(x))" in e for e in fake.events)


def test_too_few_seed_rows() -> None:
    class Few(Fake):
        def seed_rows(self, folder: Path) -> list[dict[str, str]]:
            return super().seed_rows(folder)[:19]

    fake = Few()
    full_run(fake)
    assert "fewer than 20 invoices" in detail(fake, "check inputs")
    assert statuses(fake)["import"] == "skipped"
    assert not any(" solution import " in e for e in fake.events)


def test_without_an_api_host_the_repo_definition_is_used() -> None:
    fake = Fake()
    full_run(fake, {**ENV, "LEDGERPOWER_API_HOST": ""})
    assert "apiDefinition.swagger.json" not in fake.written
    assert statuses(fake)["connector"] == "ok"
    assert statuses(fake)["live API call"] == "skipped"


@pytest.mark.parametrize("found", ["", "two"])
def test_an_unclear_new_connector_is_never_deleted(found: str) -> None:
    class Unclear(Fake):
        def command(self, argv: Sequence[str]) -> str:
            output = super().command(argv)
            if "connector" in argv and "list" in argv and self.connector:
                title = "ledgerpower accounts payable"
                other = "00000000-0000-0000-0000-0000000000c2"
                lines = f"{NEW_CONNECTOR} {title}\n{other} {title}"
                return lines if found else ""
            return output

    fake = Unclear()
    full_run(fake)
    assert statuses(fake)["connector"] == "failed"
    assert not any("/connectors(" in e for e in fake.events)
    left = result(fake)["left"]
    assert isinstance(left, list)
    assert "a connector made by this run may exist" in left


def test_a_failed_import_that_left_a_solution_is_deleted() -> None:
    class Half(Fake):
        def command(self, argv: Sequence[str]) -> str:
            output = super().command(argv)
            if "import" in argv:
                raise OSError("lost")
            return output

    fake = Half()
    full_run(fake)
    assert statuses(fake)["import"] == "failed"
    assert any(" solution delete " in e for e in fake.events)


def test_leftover_temp_folder_is_listed() -> None:
    class Stuck(Fake):
        def remove_folder(self, folder: Path) -> None:
            raise OSError("busy")

    fake = Stuck()
    full_run(fake)
    left = result(fake)["left"]
    assert isinstance(left, list)
    assert any("ledgerpower-proof folder" in line for line in left)
    assert json.dumps(left)


def test_short_learned_names_are_not_added() -> None:
    redact = Redactor(load_config(ENV))
    redact.learn("Connected as ab\n")
    assert redact("ab") == "ab"


def left_of(fake: Fake) -> list[str]:
    left = result(fake)["left"]
    assert isinstance(left, list)
    return [str(x) for x in left]


@pytest.mark.parametrize(
    "body",
    [
        b'{"value": []}',
        b'{"@odata.count": null}',
        b'{"@odata.count": "20"}',
        b'{"@odata.count": 20.0}',
        b'{"@odata.count": true}',
        b'{"@odata.count": 19}',
        b'{"@odata.count": 0}',
    ],
)
def test_a_row_count_that_does_not_cover_the_seeds_fails(body: bytes) -> None:
    fake = Answer("$count=true", Reply(200, body))
    assert full_run(fake)[0] == 1
    assert statuses(fake)["load seed rows"] == "failed"
    assert "but the table counts" in detail(fake, "load seed rows")


def test_a_larger_row_count_is_accepted() -> None:
    fake = Answer("$count=true", Reply(200, b'{"@odata.count": 21}'))
    assert full_run(fake)[0] == 0


class FlowResult(Fake):
    def __init__(self, above: Sequence[object], below: int = 0, runs: int = 1) -> None:
        super().__init__()
        rows: list[dict[str, object]] = [
            {} if x is None else {"tzk_decision": x} for x in above
        ]
        low: list[dict[str, object]] = [{"tzk_decision": 512900000}] * below
        read: list[dict[str, object]] = [{}] * runs
        self.wanted = (rows, low, read)

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        found = super().request(method, url, headers, body)
        if "$select=tzk_decision" in url:
            rows = self.wanted[0 if self.above in url else 1]
        elif "flowruns?" in url:
            rows = self.wanted[2]
        else:
            return found
        return Reply(200, json.dumps({"value": rows}).encode())


APPROVED = 512900000
REJECTED = 512900001


@pytest.mark.parametrize(
    ("above", "below", "runs", "shown"),
    [
        ([], 0, 1, "above: 0, below: 0, flow runs read: 1"),
        ([APPROVED], 1, 1, "above: 1 (Approved), below: 1, flow runs read: 1"),
        ([APPROVED], 0, 0, "above: 1 (Approved), below: 0, flow runs read: 0"),
        ([], 0, 0, "above: 0, below: 0, flow runs read: 0"),
        ([512900003], 0, 1, "above: 1 (Missing),"),
        ([512900002], 0, 1, "above: 1 (TimedOut),"),
        ([None], 0, 1, "above: 1 (no value),"),
        ([5], 0, 1, "above: 1 (unknown),"),
        (["512900000"], 0, 1, "above: 1 (unknown),"),
        ([512900000.0], 0, 1, "above: 1 (unknown),"),
        ([[1]], 0, 1, "above: 1 (unknown),"),
        ([APPROVED, 512900003], 0, 1, "above: 2 (Approved, Missing),"),
        ([512900002, REJECTED], 0, 1, "above: 2 (TimedOut, Rejected),"),
    ],
)
def test_a_flow_run_without_a_usable_decision_fails(
    above: list[object], below: int, runs: int, shown: str
) -> None:
    fake = FlowResult(above, below, runs)
    assert full_run(fake)[0] == 1
    assert statuses(fake)["run the flow"] == "failed"
    assert shown in detail(fake, "run the flow")


@pytest.mark.parametrize(
    ("above", "runs", "shown"),
    [
        ([APPROVED], 1, "(Approved)"),
        ([REJECTED], 1, "(Rejected)"),
        ([APPROVED, REJECTED], 3, "(Approved, Rejected)"),
    ],
)
def test_a_flow_run_with_an_answer_is_ok(
    above: list[object], runs: int, shown: str
) -> None:
    fake = FlowResult(above, 0, runs)
    assert full_run(fake)[0] == 0
    assert shown in detail(fake, "run the flow")


def test_the_decision_names_equal_the_choice_definitions() -> None:
    wanted = {int(k): v for k, v in choice_labels()["tzk_decision"].items()}
    assert DECISIONS == wanted


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html>",
        b"[]",
        b"{}",
        b'{"error": {"code": "x"}}',
        b'{"as_of": "2025-06-30"}',
        b'{"as_of": "2025-06-29", "open_count": 3}',
        b'{"as_of": "2025-06-30", "open_count": 0}',
        b'{"as_of": "2025-06-30", "open_count": "3"}',
        b'{"as_of": "2025-06-30", "open_count": true}',
    ],
)
def test_a_live_reply_that_is_no_report_fails(body: bytes) -> None:
    fake = Answer("/aging?", Reply(200, body))
    assert full_run(fake)[0] == 1
    assert statuses(fake)["live API call"] == "failed"
    assert "not an aging report" in detail(fake, "live API call")


class Flow(Fake):
    def __init__(self, bad: tuple[int, ...] = (), stop: int = 0) -> None:
        super().__init__()
        self.bad = bad
        self.stop = stop
        self.patches: list[dict[str, int]] = []

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        found = super().request(method, url, headers, body)
        if method != "PATCH" or body is None:
            return found
        self.patches.append(json.loads(body))
        self.events.append(f"flow {self.patches[-1]['statecode']}")
        if len(self.patches) == self.stop:
            raise KeyboardInterrupt
        return Reply(500, b"") if len(self.patches) in self.bad else found


class NoFlow(Flow):
    def __init__(self, status: int, fail_import: bool) -> None:
        super().__init__()
        self.status = status
        self.fail_import = fail_import

    def command(self, argv: Sequence[str]) -> str:
        output = super().command(argv)
        if self.fail_import and "import" in argv:
            self.imported = False
            raise ProofError("bad zip")
        return output

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        found = super().request(method, url, headers, body)
        return Reply(self.status, b"") if method == "PATCH" else found


def test_no_flow_after_a_failed_import_is_not_a_failure() -> None:
    fake = NoFlow(404, True)
    full_run(fake)
    assert fake.patches == [OFF]
    assert statuses(fake)["teardown: turn the flow off"] == "ok"
    assert detail(fake, "teardown: turn the flow off") == (
        "no flow with that id was found"
    )
    left = left_of(fake)
    assert "the flow may still be on" not in left
    assert UNSURE in left


def test_a_flow_that_answers_after_a_failed_import_is_turned_off() -> None:
    fake = NoFlow(204, True)
    full_run(fake)
    assert detail(fake, "teardown: turn the flow off") == "flow turned off"


@pytest.mark.parametrize(("status", "failed"), [(500, True), (404, False)])
def test_only_a_404_means_no_flow_after_a_failed_import(
    status: int, failed: bool
) -> None:
    fake = NoFlow(status, True)
    full_run(fake)
    assert ("the flow may still be on" in left_of(fake)) is failed


def test_a_404_after_a_good_import_is_a_failure() -> None:
    fake = NoFlow(404, False)
    full_run(fake)
    found = statuses(fake)
    assert found["turn the flow off"] == "failed"
    assert found["teardown: turn the flow off"] == "failed"
    assert "the flow may still be on" in left_of(fake)


def test_the_proof_guide_says_what_the_flow_step_reads() -> None:
    guide = (ROOT / "docs" / "proof.md").read_text(encoding="utf-8")
    assert "The status of a flow run is not read." in guide
    assert "left from an earlier run" in guide.split("## What the script deletes")[1]


@pytest.mark.parametrize("body", [b"{}", b'{"LogicalName": "account"}'])
def test_a_table_read_that_names_no_table_fails(body: bytes) -> None:
    fake = Answer("EntityDefinitions", Reply(200, body))
    assert full_run(fake)[0] == 1
    assert "table not found: tzk_vendor" in detail(
        fake, "read tables, roles and component"
    )


def test_every_step_of_the_dry_run_is_ok() -> None:
    numbers = iter(range(1, 100))
    proof = Proof(
        SAMPLE,
        DryRunner(SAMPLE.host),
        ROOT,
        lambda: f"00000000-0000-0000-0001-{next(numbers):012d}",
        lambda x: None,
    )
    assert proof.run("t") == 0
    assert {r.status for r in proof.records} == {"ok"}


class BrokenImport(Fake):
    def __init__(self, error: BaseException, seen: bool) -> None:
        super().__init__()
        self.error = error
        self.seen = seen

    def command(self, argv: Sequence[str]) -> str:
        output = super().command(argv)
        if "import" in argv:
            self.imported = self.seen
            raise self.error
        return output


@pytest.mark.parametrize("env", [ENV, INTERACTIVE])
@pytest.mark.parametrize("seen", [False, True])
@pytest.mark.parametrize("error", [ProofError("lost"), KeyboardInterrupt()])
def test_an_import_without_success_stays_on_the_left_list(
    env: dict[str, str], seen: bool, error: BaseException
) -> None:
    fake = BrokenImport(error, seen)
    lines: list[str] = []
    try:
        main(["--yes"], env=env, runner=fake, say=lines.append)
    except KeyboardInterrupt:
        assert isinstance(error, KeyboardInterrupt)
    left = left_of(fake)
    assert UNSURE in left
    assert "Left over:" in lines and "Nothing is left over." not in lines
    assert any(" solution delete " in e for e in fake.events) is seen
    assert any("components" in x or "component of" in x for x in left) is seen


def test_the_unsure_line_is_not_there_after_a_good_import() -> None:
    fake = Fake()
    full_run(fake)
    assert UNSURE not in left_of(fake)


def test_approvals_are_listed_only_once_the_test_invoices_were_sent() -> None:
    class NoOn(Fake):
        def request(
            self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
        ) -> Reply:
            found = super().request(method, url, headers, body)
            if body is not None and method == "PATCH" and json.loads(body) == ON:
                return Reply(500, b"")
            return found

    fake = NoOn()
    full_run(fake)
    assert not any(APPROVALS in x for x in left_of(fake))


def test_approvals_are_listed_when_the_first_test_invoice_is_interrupted() -> None:
    class Stop(Fake):
        def request(
            self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
        ) -> Reply:
            found = super().request(method, url, headers, body)
            if body is not None and b"PROOF-ABOVE" in body:
                raise KeyboardInterrupt
            return found

    fake = Stop()
    with pytest.raises(KeyboardInterrupt):
        full_run(fake)
    line = next(x for x in left_of(fake) if APPROVALS in x)
    assert line.endswith("for invoice PROOF-ABOVE")


def test_leftover_rows_are_named_and_hold_no_id() -> None:
    class Keep(Fake):
        def request(
            self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
        ) -> Reply:
            found = super().request(method, url, headers, body)
            return Reply(500, b"") if method == "DELETE" else found

    fake = Keep()
    _, lines = full_run(fake)
    rows = [x for x in left_of(fake) if x.startswith("row in ")]
    assert len(rows) == 24
    assert "row in tzk_vendors: <row id 1>, named Synthetic proof vendor" in rows
    assert "row in tzk_invoices: <row id 2>, named DRY-01" in rows
    assert "row in tzk_invoices: <row id 23>, named PROOF-ABOVE" in rows
    assert "row in tzk_invoices: <row id 24>, named PROOF-BELOW" in rows
    printed = lines[lines.index("Left over:") :]
    assert "  row in tzk_invoices: <row id 23>, named PROOF-ABOVE" in printed
    assert GUID.search("\n".join(printed) + fake.saved["results.json"]) is None


def test_the_flow_is_off_before_any_seed_row() -> None:
    fake = Flow()
    full_run(fake)
    assert fake.patches == [OFF, ON, OFF]
    first_row = next(
        i for i, e in enumerate(fake.events) if e.endswith("/tzk_invoices")
    )
    imported = next(i for i, e in enumerate(fake.events) if " solution import " in e)
    assert imported < fake.events.index("flow 0") < first_row


def test_no_seed_row_when_the_flow_cannot_be_turned_off() -> None:
    fake = Flow(bad=(1,))
    full_run(fake)
    found = statuses(fake)
    assert found["turn the flow off"] == "failed"
    assert found["load seed rows"] == "skipped"
    assert not any(x.startswith("row in") for x in left_of(fake))
    posted = [e for e in fake.events if e.endswith("/tzk_invoices")]
    assert len(posted) == 2
    assert fake.patches == [OFF, ON, OFF]


def test_a_failed_turn_on_is_turned_off_again() -> None:
    fake = Flow(bad=(2,))
    full_run(fake)
    assert statuses(fake)["turn the flow on"] == "failed"
    assert fake.patches == [OFF, ON, OFF]
    assert "the flow may still be on" not in left_of(fake)


def test_an_interrupted_turn_on_is_turned_off_again() -> None:
    fake = Flow(stop=2)
    with pytest.raises(KeyboardInterrupt):
        full_run(fake)
    assert fake.patches == [OFF, ON, OFF]


def test_a_flow_that_stays_on_is_listed() -> None:
    fake = Flow(bad=(2, 3))
    full_run(fake)
    assert "the flow may still be on" in left_of(fake)


def test_an_interrupted_import_turns_the_flow_off() -> None:
    class Stop(Flow):
        def command(self, argv: Sequence[str]) -> str:
            output = super().command(argv)
            if "import" in argv:
                raise KeyboardInterrupt
            return output

    fake = Stop()
    with pytest.raises(KeyboardInterrupt):
        full_run(fake)
    assert fake.patches == [OFF]


@pytest.mark.parametrize("typed", ["", "yes", "y", HOST + "x", "https://" + HOST])
def test_a_wrong_typed_host_runs_nothing(typed: str) -> None:
    fake = Fake()
    fake.typed = typed
    code, lines = full_run(fake)
    assert code == 2
    assert fake.events == [] and fake.saved == {} and len(fake.asked) == 1
    assert lines[-1] == (
        "Refused: the typed host is not the target host. Nothing was run."
    )


def test_the_target_host_is_on_the_console_only() -> None:
    fake = Fake()
    fake.typed = f"  {HOST.upper()} "
    code, lines = full_run(fake)
    assert code == 0
    assert lines.index(f"Target host: {HOST}") < lines.index("Run:")
    assert [x for x in lines if HOST in x] == [f"Target host: {HOST}"]
    assert HOST not in "".join(fake.saved.values())


def test_the_host_is_asked_before_the_first_command() -> None:
    class Order(Fake):
        def ask(self, text: str) -> str:
            assert self.events == []
            return super().ask(text)

    fake = Order()
    assert full_run(fake)[0] == 0
    assert len(fake.asked) == 1


def test_interactive_sign_in_gets_the_terminal() -> None:
    fake = Fake()
    full_run(fake, INTERACTIVE)
    assert len(fake.terminals) == 1
    assert " auth create " in fake.terminals[0]
    assert "--applicationId" not in fake.terminals[0]
    assert sum(" auth create " in e for e in fake.events) == 1
    assert fake.events[-1].endswith("auth clear")


def test_a_service_principal_sign_in_gets_no_terminal() -> None:
    fake = Fake()
    full_run(fake)
    assert fake.terminals == []


def test_missing_seed_data_stops_the_import() -> None:
    class NoData(Fake):
        def seed_rows(self, folder: Path) -> list[dict[str, str]]:
            assert folder == ROOT / "data" / "csv"
            raise SynthError("ap_invoices.csv: cannot open the file")

    fake = NoData()
    assert full_run(fake)[0] == 1
    found = statuses(fake)
    assert found["check inputs"] == found["fill settings"] == "failed"
    assert found["import"] == "skipped"
    assert "cannot open the file" in detail(fake, "check inputs")
    assert not any(" solution import " in e for e in fake.events)


def test_approval_placeholders_are_unique_in_the_run() -> None:
    class Many(Fake):
        number = 0

        def request(
            self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
        ) -> Reply:
            found = super().request(method, url, headers, body)
            if "$select=tzk_approvalid" not in url:
                return found
            self.number += 1
            row = f"00000000-0000-0000-0002-{self.number:012d}"
            return Reply(200, json.dumps({"value": [{"tzk_approvalid": row}]}).encode())

    fake = Many()
    _, lines = full_run(fake)
    ran = lines[lines.index("Run:") :]
    shown = [x for x in ran if "DELETE" in x and "/tzk_approvals(" in x]
    assert len(shown) == 22
    assert len(set(shown)) == 22


@pytest.mark.parametrize("name", ["left", "all", "rights", "ok", "run", "a"])
def test_a_short_environment_name_leaves_keys_and_notice(name: str) -> None:
    env = {**ENV, "LEDGERPOWER_ENV_URL": f"https://{name}.crm.dynamics.com/"}
    fake = Fake()
    fake.typed = f"{name}.crm.dynamics.com"
    fake.host = fake.typed
    full_run(fake, env)
    found = result(fake)
    assert set(found) == {"notice", "started", "sign_in", "steps", "left"}
    assert found["notice"] == NOTICE
    steps = found["steps"]
    assert isinstance(steps, list)
    assert all(set(s) == {"name", "status", "detail", "commands"} for s in steps)
    assert [s["name"] for s in steps][-1] == "teardown: clear sign-in"
    assert {s["status"] for s in steps} <= {"ok", "failed", "skipped"}
    assert fake.typed not in fake.saved["results.json"]


@pytest.mark.parametrize(
    ("name", "text", "wanted"),
    [
        ("org", "organization", "organization"),
        ("org", "of ORG.", "of <environment name>."),
        ("org", "org-db/org_x", "<environment name>-db/<environment name>_x"),
        ("longname1", "xlongname1x", "x<environment name>x"),
    ],
)
def test_the_environment_name_match(name: str, text: str, wanted: str) -> None:
    env = {**ENV, "LEDGERPOWER_ENV_URL": f"https://{name}.crm.dynamics.com/"}
    assert Redactor(load_config(env)).shown(text) == wanted


def quiet_proof() -> Proof:
    return Proof(load_config(ENV), Fake(), ROOT, lambda: "", lambda x: None)


def test_the_evidence_is_redacted_again_when_written() -> None:
    proof = quiet_proof()
    name = 'Zo\u00eb "Q" Sample'
    row = "abcdefab-1111-2222-3333-abcdefabcdef"
    proof.records = [Record("step", "ok", f"by {name}", [f"run: {name}"])]
    proof.redact.learn(f"Connected as {name}\n")
    files = proof.evidence("t", [f"row {row} of {name} {SECRET}"])
    found = json.loads(files["results.json"])
    assert found["steps"][0]["detail"] == "by <name>"
    assert found["steps"][0]["commands"] == ["run: <name>"]
    assert found["left"] == ["row <id> of <name> <client secret>"]


def test_a_step_result_is_redacted() -> None:
    proof = quiet_proof()
    row = "abcdefab-1111-2222-3333-abcdefabcdef"
    assert proof.attempt("x", lambda: f"{SECRET} {row}")
    assert proof.records[0].detail == "<client secret> <id>"


def test_the_token_never_shows_in_an_error() -> None:
    class Echo(Fake):
        def request(
            self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
        ) -> Reply:
            found = super().request(method, url, headers, body)
            if "roles?" in url:
                raise ProofError(f"bad header {headers['Authorization']}")
            return found

    fake = Echo()
    _, lines = full_run(fake)
    assert "bad header Bearer <token>" in detail(
        fake, "read tables, roles and component"
    )
    assert TOKEN not in "\n".join(lines) + "".join(fake.saved.values())


def test_a_name_from_earlier_output_is_hidden_later() -> None:
    class Named(Fake):
        def command(self, argv: Sequence[str]) -> str:
            output = super().command(argv)
            if "who" in argv:
                return f"Friendly Name: Quinn Sample\n{output}"
            if "make" in argv:
                raise ProofError("no right for Quinn Sample here")
            return output

    fake = Named()
    _, lines = full_run(fake)
    assert detail(fake, "pack").endswith("no right for <name> here")
    assert "Quinn" not in "\n".join(lines) + "".join(fake.saved.values())


def test_a_longer_host_in_org_who_is_refused() -> None:
    class Longer(Fake):
        def command(self, argv: Sequence[str]) -> str:
            output = super().command(argv)
            if "who" in argv:
                return f"Org URL: https://{HOST}.evil.example/"
            return output

    fake = Longer()
    full_run(fake)
    assert statuses(fake)["check the environment"] == "failed"
    assert not any(" solution import " in e for e in fake.events)


@pytest.mark.parametrize(
    ("text", "wanted"),
    [
        ("at 10.1.2.3.", "at <address>."),
        ("192.168.0.1:443", "<address>:443"),
        ("[fe80::1]:443", "[<address>]:443"),
        ("from 2001:db8:0:0:0:0:2:1, ok", "from <address>, ok"),
        ("addr:2001:db8::7.", "addr:<address>."),
        ("::ffff:10.1.2.3", "<address>"),
        ("loop ::1", "loop <address>"),
        ("ip :2001:db8::7: x", "ip :<address>: x"),
        ("at 12:34:56 code: 1", "at 12:34:56 code: 1"),
        ("id 0123456789abcdef0123456789ABCDEF.", "id <id>."),
        ("hash " + "a" * 40, "hash " + "a" * 40),
        ("login.microsoftonline.com said", "<url> said"),
        ("x.api.crm4.Dynamics.com/y", "<url>/y"),
        ("a.blob.core.windows.net", "<url>"),
        ("org.crm9.dynamics.cn", "<url>"),
        ("t.onmicrosoft.com", "<url>"),
        ("apps.powerapps.com", "<url>"),
    ],
)
def test_addresses_ids_and_hosts_are_redacted(text: str, wanted: str) -> None:
    assert Redactor(load_config(ENV))(text) == wanted


@pytest.mark.parametrize(
    "line",
    ["Welcome Robin Sample", "Welcome, Robin Sample!", "WELCOME Robin Sample."],
)
def test_a_name_after_welcome_is_learned(line: str) -> None:
    redact = Redactor(load_config(ENV))
    redact.learn(line + "\n")
    assert redact("by Robin Sample now") == "by <name> now"


@pytest.mark.parametrize(
    "host",
    [
        "localhost.localdomain",
        "localhost.example.net",
        "box.lan",
        "box.home.arpa",
        "127.0.0.1.nip.io",
        "127.1",
        "10.0.0.0x1",
        "api.contoso.n3t",
        "x.localdomain",
        "ip.in-addr.arpa",
    ],
)
def test_a_loopback_or_private_api_host_is_refused(host: str) -> None:
    message = "^LEDGERPOWER_API_HOST must be a public https host name$"
    with pytest.raises(ConfigError, match=message):
        api_host_name(host)


def bare_proof() -> Proof:
    return Proof(SAMPLE, DryRunner(SAMPLE.host), ROOT, lambda: "id", lambda x: None)


@pytest.mark.parametrize(
    ("name", "status", "code"),
    [
        ("teardown: delete rows", "skipped", 1),
        ("teardown: delete rows", "failed", 1),
        ("teardown: delete rows", "ok", 0),
        ("connector", "skipped", 0),
        ("connector", "failed", 1),
    ],
)
def test_a_teardown_step_that_did_not_finish_fails_the_run(
    name: str, status: str, code: int
) -> None:
    proof = bare_proof()
    proof.records.append(Record(name, status, "", []))
    assert int(proof.failed()) == code


@pytest.mark.parametrize(
    "flag",
    ["rows", "flow_on", "connector_tried", "solution_ours", "folder", "signed_in"],
)
def test_anything_left_to_clean_fails_the_run(flag: str) -> None:
    proof = bare_proof()
    assert not proof.unfinished()
    value: object = {
        "rows": [("tzk_invoices", "id", "PROOF-ABOVE")],
        "folder": ROOT,
    }.get(flag, True)
    setattr(proof, flag, value)
    assert proof.unfinished()
