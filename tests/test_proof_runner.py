import io
import re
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


def exact(message: str) -> str:
    return f"^{re.escape(message)}$"


def test_only_the_proof_runner_can_send_requests() -> None:
    source = Path(__file__).resolve().parent.parent / "src" / "ledgerpower"
    wanted = re.compile(
        r"(?m)^\s*(import|from) (urllib\.request|http\.client|requests|httpx)\b"
    )
    found = [
        path.relative_to(source).as_posix()
        for path in sorted(source.rglob("*.py"))
        if wanted.search(path.read_text(encoding="utf-8"))
    ]
    assert found == ["proof/runner.py"]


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
    assert seen["stdin"] == subprocess.DEVNULL and seen["capture_output"] is True
    with pytest.raises(ProofError, match=exact("exit code 1: " + "o" * 500 + "e")):
        runner.command(["bad"])


@pytest.mark.parametrize(
    ("raised", "message"),
    [
        (subprocess.TimeoutExpired("secret", 1), "command timed out"),
        (
            FileNotFoundError(2, "No such file"),
            "command could not start: No such file",
        ),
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
    with pytest.raises(ProofError, match=exact(message)):
        RealRunner(tmp_path).command(["x", "secret"])


def test_terminal_inherits_the_console(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    def fake(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.update(kwargs)
        return subprocess.CompletedProcess(argv, int("bad" in argv))

    monkeypatch.setenv("LEDGERPOWER_CLIENT_SECRET", "x")
    monkeypatch.setattr(subprocess, "run", fake)
    runner = RealRunner(tmp_path)
    runner.terminal(["good"])
    assert set(seen) == {"cwd", "env", "timeout", "check"}
    assert "LEDGERPOWER_CLIENT_SECRET" not in seen["env"]
    with pytest.raises(ProofError, match=exact("exit code 1: see the console")):
        runner.terminal(["bad"])


@pytest.mark.parametrize(
    ("raised", "message"),
    [
        (subprocess.TimeoutExpired("secret", 1), "command timed out"),
        (OSError(2, "No such file"), "command could not start: No such file"),
    ],
)
def test_terminal_errors_are_clean(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raised: Exception,
    message: str,
) -> None:
    def fake(*args: object, **kwargs: object) -> None:
        raise raised

    monkeypatch.setattr(subprocess, "run", fake)
    with pytest.raises(ProofError, match=exact(message)):
        RealRunner(tmp_path).terminal(["x"])


def test_ask_reads_a_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def reply(text: str) -> str:
        asked.append(text)
        return "typed"

    monkeypatch.setattr("builtins.input", reply)
    assert RealRunner(tmp_path).ask("Host: ") == "typed"
    assert asked == ["Host: "]


@pytest.mark.parametrize("raised", [EOFError(), OSError("x"), ValueError("closed")])
def test_ask_without_input_gives_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raised: Exception
) -> None:
    def reply(text: str) -> str:
        raise raised

    monkeypatch.setattr("builtins.input", reply)
    assert RealRunner(tmp_path).ask("Host: ") == ""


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
    down = "request failed: <urlopen error down>"
    with pytest.raises(ProofError, match=exact(down)):
        runner.request("GET", "https://a.example/down", {}, None)
    with pytest.raises(ProofError, match=exact("only https requests are sent")):
        runner.request("GET", "http://a.example/", {}, None)
    assert len(seen) == 3


def test_redirects_are_not_followed(tmp_path: Path) -> None:
    handlers = vars(RealRunner(tmp_path).opener)["handlers"]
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
    runner.write_text(folder / "filled-settings.json", "x")
    runner.write_text(folder / "apiDefinition.swagger.json", "y")
    runner.remove_folder(folder)
    assert not folder.exists()
    runner.save(tmp_path / "evidence" / "t", {"r.json": "{}"})
    assert (tmp_path / "evidence" / "t" / "r.json").read_text("utf-8") == "{}"
    taken = tmp_path / "evidence" / "t"
    with pytest.raises(
        FileExistsError, match=exact(f"[Errno 17] File exists: '{taken}'")
    ):
        runner.save(taken, {})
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


@pytest.mark.parametrize("extra", ["file", ".DS_Store", "link", "folder"])
def test_a_temp_folder_with_anything_else_is_left(tmp_path: Path, extra: str) -> None:
    folder = tmp_path / "t"
    folder.mkdir()
    (folder / "filled-settings.json").write_text("x", encoding="utf-8")
    target = tmp_path / "target"
    target.write_text("keep", encoding="utf-8")
    if extra == "link":
        (folder / "apiDefinition.swagger.json").symlink_to(target)
    elif extra == "folder":
        (folder / "apiDefinition.swagger.json").mkdir()
    else:
        (folder / extra).write_bytes(b"x")
    before = sorted(p.name for p in folder.iterdir())
    message = "the temp folder holds something else; left as it is"
    with pytest.raises(ProofError, match=exact(message)):
        RealRunner(tmp_path).remove_folder(folder)
    assert sorted(p.name for p in folder.iterdir()) == before
    assert target.read_text(encoding="utf-8") == "keep"


def test_a_linked_temp_folder_is_left(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real)
    message = "the temp folder holds something else; left as it is"
    with pytest.raises(ProofError, match=exact(message)):
        RealRunner(tmp_path).remove_folder(tmp_path / "link")
    assert real.is_dir() and (tmp_path / "link").is_symlink()
