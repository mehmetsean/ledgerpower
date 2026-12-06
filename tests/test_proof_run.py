import json
import re
import socket
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ledgerpower.notice import NOTICE
from ledgerpower.proof.config import GUID
from ledgerpower.proof.run import (
    ABOVE_CENTS,
    BELOW_CENTS,
    ROOT,
    SAMPLE,
    SCREENSHOTS,
    SEED_COUNT,
    THRESHOLD_CENTS,
    Proof,
    has_solution,
    ids_for,
    main,
    shorten,
)
from ledgerpower.proof.runner import ProofError, Reply
from tests.proof_support import ENV, HOST, NEW_CONNECTOR, SECRET, SENSITIVE, Fake

STORED = Path(__file__).parent / "fixtures" / "proof_dry_run.txt"


class Boom(Exception):
    pass


def forbid(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise Boom

    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr("builtins.input", refuse)
    for name in ("mkdir", "write_text", "write_bytes", "unlink", "rmdir"):
        monkeypatch.setattr(Path, name, refuse)


@pytest.fixture(autouse=True)
def no_real_runner(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(root: Path) -> None:
        raise Boom

    monkeypatch.setattr("ledgerpower.proof.run.RealRunner", refuse)


def full_run(fake: Fake, env: dict[str, str] = ENV) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = main(["--yes"], env=env, runner=fake, say=lines.append)
    return code, lines


def kept_text(lines: list[str]) -> str:
    target = f"Target host: {HOST}"
    assert lines.count(target) <= 1
    return "\n".join(x for x in lines if x != target)


def deletes(fake: Fake) -> list[str]:
    return [
        e
        for e in fake.events
        if e.startswith("DELETE ")
        or " solution delete " in e
        or e.endswith(" auth clear")
    ]


def result(fake: Fake) -> dict[str, object]:
    found = json.loads(fake.saved["results.json"])
    assert isinstance(found, dict)
    return found


def statuses(fake: Fake) -> dict[str, str]:
    steps = result(fake)["steps"]
    assert isinstance(steps, list)
    return {s["name"]: s["status"] for s in steps}


def test_dry_run_prints_the_stored_list_and_touches_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wanted = STORED.read_text(encoding="utf-8").splitlines()
    forbid(monkeypatch)
    lines: list[str] = []
    assert main(["--dry-run"], env={}, say=lines.append) == 0
    assert lines == wanted


def test_dry_run_ignores_the_environment_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forbid(monkeypatch)
    lines: list[str] = []
    assert main(["--dry-run", "--yes"], env=ENV, say=lines.append) == 0
    assert lines == STORED.read_text(encoding="utf-8").splitlines()


def test_stored_list_by_hand() -> None:
    text = STORED.read_text(encoding="utf-8")
    assert SAMPLE.secret not in text and SAMPLE.api_key not in text
    assert "--clientSecret <client secret>" in text
    order = [
        "auth list",
        "auth create",
        "org who",
        "solution list",
        "make pack",
        "solution import",
        "[turn the flow off]",
        "tzk_invoices",
        "connector create",
        "/aging",
        "[turn the flow on]",
        "click: Answer",
        "DELETE",
        "solution delete",
        "auth clear",
    ]
    places = [text.index(word) for word in order]
    assert places == sorted(places)
    assert text.rstrip().endswith("run: dotnet tool run pac auth clear")


@pytest.mark.parametrize("argv", [[], ["--y"], ["--ye"]])
def test_without_yes_nothing_runs(argv: list[str]) -> None:
    fake = Fake()
    assert main(argv, env=ENV, runner=fake, say=lambda x: None) == 2
    assert fake.events == [] and fake.saved == {}


@pytest.mark.parametrize(
    "url",
    [
        "",
        "https://evil.example",
        "https://a.dynamics.com.evil.example",
        "https://a.dynamics.com@evil.example",
    ],
)
def test_a_bad_host_is_refused_before_anything_runs(url: str) -> None:
    fake = Fake()
    code = main(
        ["--yes"],
        env={**ENV, "LEDGERPOWER_ENV_URL": url},
        runner=fake,
        say=lambda x: None,
    )
    assert code == 2
    assert fake.events == [] and fake.saved == {}


def test_help_and_unknown_arguments(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    assert main(["--force"]) == 2
    assert "--dry-run" in capsys.readouterr().out


def test_full_run_succeeds_and_tears_down_in_order() -> None:
    fake = Fake()
    code, _ = full_run(fake)
    assert code == 0
    assert set(statuses(fake).values()) == {"ok"}
    teardown = [n for n in statuses(fake) if n.startswith("teardown")]
    assert teardown == [
        "teardown: web token",
        "teardown: turn the flow off",
        "teardown: delete rows",
        "teardown: delete connector",
        "teardown: delete solution",
        "teardown: remove temp folder",
        "teardown: clear sign-in",
    ]
    found = deletes(fake)
    assert found[-1].endswith("auth clear")
    assert found[-2].endswith("--solution-name ledgerpower")
    assert found[-3].endswith(f"connectors({NEW_CONNECTOR})")
    assert len(fake.removed) == 1
    left = result(fake)["left"]
    assert isinstance(left, list)
    assert len(left) == 2
    assert "for invoice PROOF-ABOVE and PROOF-BELOW" in left[0]
    assert "unmanaged solution" in left[1]


def deleted_rows(fake: Fake) -> list[str]:
    return [
        e.rsplit("/", 1)[-1]
        for e in fake.events
        if e.startswith("DELETE ") and ("/tzk_invoices(" in e or "/tzk_vendors(" in e)
    ]


def test_every_deleted_row_was_created_by_this_run() -> None:
    fake = Fake()
    full_run(fake)
    rows = deleted_rows(fake)
    assert len(fake.made) == len(rows) == 24
    assert len(set(rows)) == 24
    assert set(rows) == set(fake.made)
    approvals = {e for e in fake.events if "/tzk_approvals(" in e}
    assert approvals == {
        f"DELETE https://{HOST}/api/data/v9.2/"
        "tzk_approvals(00000000-0000-0000-0000-0000000000a1)"
    }


def test_no_id_and_no_variable_value_reaches_the_output() -> None:
    fake = Fake()
    _, lines = full_run(fake)
    stored = kept_text(lines) + "".join(fake.saved.values())
    assert GUID.search(stored) is None
    for value in ENV.values():
        assert value.casefold() not in stored.casefold()


def test_output_is_escaped_before_it_is_printed() -> None:
    class Hostile(Fake):
        def command(self, argv: Sequence[str]) -> str:
            if "who" in argv:
                raise ProofError("bad \x1b[31m \u202e\r\n" + "x" * 5000)
            return super().command(argv)

    _, lines = full_run(Hostile())
    assert all(" " <= c <= "~" for line in lines for c in line)
    assert any("\\x1b[31m \\u202e" in line for line in lines)
    assert max(len(line) for line in lines) < 500


def test_a_long_error_keeps_its_start_and_its_end() -> None:
    class Long(Fake):
        def command(self, argv: Sequence[str]) -> str:
            if "who" in argv:
                raise ProofError("first part " + "x" * 5000 + " the real cause")
            return super().command(argv)

    fake = Long()
    assert full_run(fake)[0] == 1
    steps = result(fake)["steps"]
    assert isinstance(steps, list)
    found = {s["name"]: s["detail"] for s in steps}["check the environment"]
    assert found.startswith("ProofError: first part x")
    assert found.endswith("x the real cause")
    assert " ... " in found
    assert len(found) == 400


def test_the_proof_guide_states_the_error_cut() -> None:
    guide = (ROOT / "docs" / "proof.md").read_text(encoding="utf-8")
    assert (
        "An error text longer than 400 characters keeps its first 100 and its "
        'last 295 characters, joined by " ... ".'
    ) in guide


@pytest.mark.parametrize("after", [0, 295 - len(SECRET) // 2])
def test_a_secret_near_the_cut_of_a_long_error_is_hidden(after: int) -> None:
    class Tail(Fake):
        def command(self, argv: Sequence[str]) -> str:
            if "who" in argv:
                raise ProofError("x" * 5000 + SECRET + "y" * after)
            return super().command(argv)

    fake = Tail()
    _, lines = full_run(fake)
    stored = fake.saved["results.json"] + "\n".join(lines)
    assert SECRET[-(len(SECRET) // 2) :] not in stored
    if after == 0:
        assert "x<client secret>" in stored


def test_a_clean_teardown_with_something_kept_fails_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Proof, "remove_folder", lambda self: "kept")
    fake = Fake()
    code, lines = full_run(fake)
    assert set(statuses(fake).values()) == {"ok"}
    assert code == 1
    assert any("ledgerpower-proof folder" in x for x in lines)


@given(st.text(max_size=900))
def test_shorten_keeps_short_text_and_cuts_long_text(text: str) -> None:
    found = shorten(text)
    if len(text) <= 400:
        assert found == text
    else:
        assert len(found) == 400
        assert found.startswith(text[:100])
        assert found.endswith(text[-295:])


@pytest.mark.parametrize("error", [BrokenPipeError(), ValueError("closed")])
def test_a_dead_output_does_not_stop_the_teardown(error: Exception) -> None:
    def dead(text: str) -> None:
        raise error

    fake = Fake()
    assert main(["--yes"], env=ENV, runner=fake, say=dead) == 0
    assert fake.events[-1].endswith("auth clear")
    assert set(deleted_rows(fake)) == set(fake.made)
    assert len(fake.made) == 24
    assert set(statuses(fake).values()) == {"ok"}


@pytest.mark.parametrize("kind", [KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize(
    ("word", "step"),
    [("import", "import"), ("delete", "teardown: delete solution")],
)
def test_a_stopped_step_is_recorded_once_and_teardown_ends(
    kind: type[BaseException], word: str, step: str
) -> None:
    class Stop(Fake):
        def command(self, argv: Sequence[str]) -> str:
            output = super().command(argv)
            if word in argv:
                raise kind
            return output

    fake = Stop()
    with pytest.raises(kind):
        full_run(fake)
    steps = result(fake)["steps"]
    assert isinstance(steps, list)
    found = [(s["status"], s["detail"]) for s in steps if s["name"] == step]
    assert found == [("failed", "interrupted")]
    assert fake.events[-1].endswith("auth clear")


def test_a_connector_that_is_not_found_on_delete_is_left_over() -> None:
    class Gone(Fake):
        def request(
            self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
        ) -> Reply:
            found = super().request(method, url, headers, body)
            return Reply(404, b"") if method == "DELETE" else found

    fake = Gone()
    assert full_run(fake)[0] == 1
    found = statuses(fake)
    assert found["teardown: delete rows"] == "ok"
    assert found["teardown: delete connector"] == "failed"
    left = result(fake)["left"]
    assert isinstance(left, list)
    assert "a connector made by this run may exist" in left


def test_the_proof_guide_names_the_values_of_the_script() -> None:
    guide = (ROOT / "docs" / "proof.md").read_text(encoding="utf-8")
    assert f"add one vendor and {SEED_COUNT} invoices" in guide
    assert f"the threshold ({THRESHOLD_CENTS} cents)" in guide
    for cents in (ABOVE_CENTS, BELOW_CENTS):
        assert f"{cents // 100}.{cents % 100:02d} ({cents} cents)" in guide
    shots = guide.split("Screenshots to take by hand:")[1].split("\n## ")[0]
    assert re.findall(r"(?m)^[0-9]+\. (.*)$", shots) == list(SCREENSHOTS)
    table = guide.split("## Settings")[1].split("\n## ")[0]
    names = set(re.findall(r"LEDGERPOWER_[A-Z_]+", table))
    assert names == set(ENV)


def test_the_secret_is_only_in_the_sign_in_command() -> None:
    fake = Fake()
    _, lines = full_run(fake)
    holding = [e for e in fake.events if SECRET in e]
    assert len(holding) == 1 and " auth create " in holding[0]
    stored = kept_text(lines) + "".join(fake.saved.values())
    for value in SENSITIVE:
        assert value.casefold() not in stored.casefold()


def test_filled_settings_stay_outside_the_repo() -> None:
    fake = Fake()
    full_run(fake)
    doc = json.loads(fake.written["filled-settings.json"])
    values = {x["SchemaName"]: x["Value"] for x in doc["EnvironmentVariables"]}
    assert values == {
        "tzk_approvalthresholdcents": "100000",
        "tzk_approveremail": ENV["LEDGERPOWER_APPROVER_EMAIL"],
    }
    ids = {x["LogicalName"]: x["ConnectionId"] for x in doc["ConnectionReferences"]}
    assert ids == {
        "tzk_ledgerpower_dataverse": "dataverseconnection01",
        "tzk_ledgerpower_approvals": "approvalsconnection01",
    }
    swagger = json.loads(fake.written["apiDefinition.swagger.json"])
    assert swagger["host"] == "api.contoso-test.net"


def test_evidence_folder_and_screenshot_list() -> None:
    fake = Fake()
    full_run(fake)
    assert fake.saved_folder.parent == ROOT / "evidence"
    assert sorted(fake.saved) == ["results.json", "screenshots.md"]
    assert fake.saved["screenshots.md"].count("- [ ] ") == len(SCREENSHOTS) == 9
    assert result(fake)["notice"] == NOTICE
    assert fake.saved["screenshots.md"].endswith(f"\n{NOTICE}\n")


def test_existing_solution_stops_and_is_never_deleted() -> None:
    fake = Fake(solution=True)
    code, _ = full_run(fake)
    assert code == 1
    assert not any(" solution import " in e for e in fake.events)
    assert deletes(fake) == ["dotnet tool run pac auth clear"]
    assert statuses(fake)["check no solution exists"] == "failed"
    assert "import" not in statuses(fake)


def test_existing_profiles_stop_and_are_never_cleared() -> None:
    fake = Fake(profiles=True)
    assert full_run(fake)[0] == 1
    assert fake.events == ["dotnet tool run pac auth list"]


def test_a_solution_that_appears_before_import_is_left_alone() -> None:
    class Late(Fake):
        def copy(self, source: Path, target: Path) -> None:
            self.old_solution = True

    fake = Late()
    full_run(fake)
    assert not any(" solution import " in e for e in fake.events)
    assert not any(" solution delete " in e for e in fake.events)
    assert statuses(fake)["import"] == "failed"


def test_existing_connector_is_left_alone() -> None:
    fake = Fake(connector=True)
    full_run(fake)
    assert statuses(fake)["connector"] == "skipped"
    assert not any(" connector create " in e for e in fake.events)
    assert not any("/connectors(" in e for e in fake.events)


def test_missing_connection_ids_skip_the_import() -> None:
    fake = Fake()
    env = {**ENV, "LEDGERPOWER_APPROVALS_CONNECTION_ID": ""}
    full_run(fake, env)
    found = statuses(fake)
    assert found["check inputs"] == found["fill settings"] == "failed"
    assert found["import"] == found["turn the flow on"] == "skipped"
    assert not any(" solution delete " in e for e in fake.events)


def test_interactive_sign_in_makes_no_web_call() -> None:
    fake = Fake()
    env = {**ENV, "LEDGERPOWER_APP_ID": "", "LEDGERPOWER_CLIENT_SECRET": ""}
    env["LEDGERPOWER_API_HOST"] = ""
    code, _ = full_run(fake, env)
    assert code == 1
    assert not any(e.startswith(("GET ", "POST ", "PATCH ")) for e in fake.events)
    found = statuses(fake)
    assert found["teardown: turn the flow off"] == "skipped"
    for name in ("web token", "turn the flow off", "load seed rows", "connector"):
        assert found[name] == "skipped", name
    assert found["live API call"] == "skipped"
    left = result(fake)["left"]
    assert isinstance(left, list)
    assert "the flow may still be on" in left
    assert not any(" connector create " in e for e in fake.events)
    assert found["teardown: delete solution"] == "ok"


def test_web_error_text_holds_no_reply_body() -> None:
    fake = Fake(leak=True)
    _, lines = full_run(fake)
    stored = kept_text(lines) + "".join(fake.saved.values())
    assert "returned 403" in stored
    assert SECRET not in stored and "Pat Example" not in stored


def check_safety(fake: Fake) -> None:
    assert set(deleted_rows(fake)) <= set(fake.made)
    tried = {
        "solution delete": any(" solution import " in e for e in fake.events),
        "/connectors(": any(" connector create " in e for e in fake.events),
        "auth clear": any(" auth create " in e for e in fake.events),
    }
    for word, did in tried.items():
        if any(word in e for e in deletes(fake)):
            assert did, word
    if tried["auth clear"]:
        assert any(e.endswith("auth clear") for e in fake.events)
    if any(" solution import " in e for e in fake.events):
        later = fake.events[
            max(i for i, e in enumerate(fake.events) if " solution import " in e) :
        ]
        assert any(" solution delete " in e or " solution list " in e for e in later)
    stored = "".join(fake.saved.values()).casefold()
    assert stored
    for value in SENSITIVE:
        assert value.casefold() not in stored


def total_calls() -> int:
    fake = Fake()
    full_run(fake)
    return fake.count


@pytest.mark.parametrize("number", range(1, total_calls() + 1))
def test_a_failure_at_any_call_still_tears_down_safely(number: int) -> None:
    fake = Fake(fail_at=number)
    _, lines = full_run(fake)
    check_safety(fake)
    for value in SENSITIVE:
        assert value.casefold() not in kept_text(lines).casefold()


@settings(deadline=None, max_examples=40, suppress_health_check=[HealthCheck.too_slow])
@given(st.integers(min_value=1, max_value=total_calls()))
def test_an_interrupt_at_any_call_still_tears_down(number: int) -> None:
    fake = Fake(interrupt_at=number)
    with pytest.raises(KeyboardInterrupt):
        full_run(fake)
    check_safety(fake)


def test_failed_delete_is_listed_as_left() -> None:
    class NoDelete(Fake):
        def command(self, argv: object) -> str:
            assert isinstance(argv, list)
            if "delete" in argv or "clear" in argv:
                raise ProofError("no")
            return super().command(argv)

    fake = NoDelete()
    assert full_run(fake)[0] == 1
    left = result(fake)["left"]
    assert isinstance(left, list)
    assert "the solution ledgerpower may exist" in left
    assert "a sign-in profile may exist" in left


def test_failed_import_with_no_solution_deletes_nothing() -> None:
    class NoImport(Fake):
        def command(self, argv: object) -> str:
            assert isinstance(argv, list)
            if "import" in argv:
                raise ProofError("bad zip")
            return super().command(argv)

    fake = NoImport()
    full_run(fake)
    assert not any(" solution delete " in e for e in fake.events)
    assert statuses(fake)["teardown: delete solution"] == "ok"


def test_unsaved_evidence_is_a_message() -> None:
    class Full(Fake):
        def save(self, folder: Path, files: object) -> None:
            raise OSError(28, "No space left on device")

    code, lines = full_run(Full())
    assert code == 0
    assert "Evidence not written: No space left on device" in lines


@pytest.mark.parametrize(
    ("output", "found"),
    [
        ("[]", False),
        ('Connected to x\n[{"SolutionUniqueName": "ledgerpower"}]', True),
        ('[{"FriendlyName": "LedgerPower"}]', True),
        ('[{"SolutionUniqueName": "ledgerpower_api"}]', False),
    ],
)
def test_solution_list_reading(output: str, found: bool) -> None:
    assert has_solution(output) is found


@pytest.mark.parametrize("output", ["", "no json", "[1]", "{}", "[", "[x]"])
def test_an_unreadable_solution_list_is_an_error(output: str) -> None:
    with pytest.raises(ProofError, match="^cannot read the solution list$"):
        has_solution(output)


def test_connector_ids_come_from_lines_with_the_title() -> None:
    other = "99999999-0000-0000-0000-000000000000"
    text = f"{other} another\n{NEW_CONNECTOR.upper()} My Title\n"
    assert ids_for(text, "my title") == {NEW_CONNECTOR}


def test_org_who_for_another_host_stops_the_run() -> None:
    class Other(Fake):
        def command(self, argv: object) -> str:
            assert isinstance(argv, list)
            out = super().command(argv)
            return out.replace("https://", "https://x") if "who" in argv else out

    fake = Other()
    full_run(fake)
    assert statuses(fake)["check the environment"] == "failed"
    assert deletes(fake) == ["dotnet tool run pac auth clear"]


def test_requests_go_only_to_three_hosts() -> None:
    fake = Fake()
    full_run(fake)
    web = [e.split()[1] for e in fake.events if not e.startswith("dotnet ")]
    web = [url for url in web if url.startswith("http")]
    assert len(web) > 30
    assert {urlsplit(url).netloc for url in web} == {
        "login.microsoftonline.com",
        HOST,
        "api.contoso-test.net",
    }


def test_a_bad_seed_amount_is_a_failed_step() -> None:
    class Bad(Fake):
        def seed_rows(self, folder: Path) -> list[dict[str, str]]:
            rows = super().seed_rows(folder)
            rows[3]["amount_cents"] = "9" * 5000
            return rows

    fake = Bad()
    full_run(fake)
    assert statuses(fake)["load seed rows"] == "failed"
    assert statuses(fake)["teardown: delete rows"] == "ok"


@given(st.text(max_size=60))
def test_any_solution_list_is_read_or_refused(text: str) -> None:
    for output in (text, f"[{text}]", f'[{{"a": {text}}}]'):
        try:
            assert has_solution(output) in (True, False)
        except ProofError as error:
            assert str(error) == "cannot read the solution list"
