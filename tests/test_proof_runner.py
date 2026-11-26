import io
import subprocess
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from ledgerpower.proof.runner import (
    NoRedirect,
    ProofError,
    RealRunner,
    Reply,
    child_env,
)


def test_children_never_get_the_proof_variables() -> None:
    env = child_env(
        {"LEDGERPOWER_CLIENT_SECRET": "x", "ledgerpower_api_key": "y", "PATH": "p"}
    )
    assert env["PATH"] == "p"
    assert not any(k.upper().startswith("LEDGERPOWER_") for k in env)
    assert env["PP_TOOLS_TELEMETRY_OPTOUT"] == "1"


def test_command_returns_output_and_full_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    def fake(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.update(kwargs)
        code = 1 if "bad" in argv else 0
        return subprocess.CompletedProcess(argv, code, "o" * 500, "e")

    monkeypatch.setenv("LEDGERPOWER_CLIENT_SECRET", "x")
    monkeypatch.setattr(subprocess, "run", fake)
    runner = RealRunner(tmp_path)
    assert runner.command(["good"]) == "o" * 500 + "e"
    assert "LEDGERPOWER_CLIENT_SECRET" not in seen["env"]
    assert seen["cwd"] == tmp_path and "shell" not in seen
    with pytest.raises(ProofError, match="^exit code 1: " + "o" * 500):
        runner.command(["bad"])


@pytest.mark.parametrize(
    ("raised", "message"),
    [
        (subprocess.TimeoutExpired("secret", 1), "^command timed out$"),
        (FileNotFoundError(2, "No such file"), "^command could not start: No such"),
    ],
)
def test_command_errors_hold_no_argument(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raised: Exception,
    message: str,
) -> None:
    def fake(*args: object, **kwargs: object) -> None:
        raise raised

    monkeypatch.setattr(subprocess, "run", fake)
    with pytest.raises(ProofError, match=message):
        RealRunner(tmp_path).command(["x", "secret"])


class Response(io.BytesIO):
    status = 200


def test_request_over_a_fake_opener(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = RealRunner(tmp_path)
    seen: list[urllib.request.Request] = []

    def answer(request: urllib.request.Request, timeout: int) -> Response:
        seen.append(request)
        if "missing" in request.full_url:
            raise urllib.error.HTTPError(
                request.full_url, 404, "no", Message(), io.BytesIO(b"gone")
            )
        if "down" in request.full_url:
            raise urllib.error.URLError("down")
        return Response(b"hi")

    monkeypatch.setattr(runner.opener, "open", answer)
    assert runner.request("GET", "https://a.example/", {}, None) == Reply(200, b"hi")
    assert seen[0].get_method() == "GET"
    reply = runner.request("DELETE", "https://a.example/missing", {}, None)
    assert reply == Reply(404, b"gone")
    with pytest.raises(ProofError, match="request failed"):
        runner.request("GET", "https://a.example/down", {}, None)
    with pytest.raises(ProofError, match="only https"):
        runner.request("GET", "http://a.example/", {}, None)
    assert len(seen) == 3


def test_redirects_are_not_followed(tmp_path: Path) -> None:
    handlers = RealRunner(tmp_path).opener.handlers  # type: ignore[attr-defined]
    found = [h for h in handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert [type(h) for h in found] == [NoRedirect]
    request = urllib.request.Request("https://a.example/")
    handler: Any = NoRedirect()
    moved = handler.redirect_request(
        request, io.BytesIO(), 302, "x", Message(), "https://b.example/"
    )
    assert moved is None


def test_file_actions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = RealRunner(tmp_path)
    runner.write_text(tmp_path / "a", "text")
    assert runner.read_text(tmp_path / "a") == "text"
    runner.copy(tmp_path / "a", tmp_path / "out" / "b")
    assert (tmp_path / "out" / "b").read_text("utf-8") == "text"
    folder = runner.temp_folder()
    assert folder.is_dir() and not folder.is_relative_to(tmp_path / "out")
    runner.remove_folder(folder)
    assert not folder.exists()
    runner.save(tmp_path / "evidence" / "t", {"r.json": "{}"})
    assert (tmp_path / "evidence" / "t" / "r.json").read_text("utf-8") == "{}"
    with pytest.raises(FileExistsError):
        runner.save(tmp_path / "evidence" / "t", {})
    (tmp_path / "ap_invoices.csv").write_text(
        "invoice_id,invoice_date,due_date,amount_cents\nA,2025-01-01,2025-02-01,1\n",
        encoding="utf-8",
    )
    assert runner.seed_rows(tmp_path)[0]["invoice_id"] == "A"
    asked: list[str] = []

    def reply(text: str) -> str:
        asked.append(text)
        return ""

    monkeypatch.setattr("builtins.input", reply)
    runner.pause("Click.")
    assert asked == ["Click. Then press Enter. "]
    waited: list[float] = []
    monkeypatch.setattr("time.sleep", waited.append)
    runner.sleep(5)
    assert waited == [5]
