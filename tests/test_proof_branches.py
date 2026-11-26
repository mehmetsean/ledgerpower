import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from ledgerpower.proof.config import Redactor, load_config
from ledgerpower.proof.runner import Reply
from tests.proof_support import ENV, NEW_CONNECTOR, Fake
from tests.test_proof_run import full_run, result, statuses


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
    assert "fewer than 20 invoices" in detail(fake, "load seed rows")
    assert not any(e.startswith("POST ") and "PROOF" in e for e in fake.events)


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
