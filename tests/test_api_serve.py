import asyncio
import http.client
import json
import re
import shlex
import socket
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from ledgerpower.api.app import (
    API_KEY_ENV,
    KEY_HEADER,
    PLACEHOLDER_KEY,
    ASGIApp,
)
from ledgerpower.api.serve import (
    DEFAULT_PORT,
    DRAIN_BYTES,
    HOST,
    MAX_CONNECTIONS,
    REQUEST_SECONDS,
    SOCKET_SECONDS,
    build_parser,
    handler_for,
    main,
    make_server,
    port_number,
)
from tests.api_support import KEY, call, hand_data, make_app

ROOT = Path(__file__).resolve().parent.parent
BAD_BODY = {"error": {"code": "bad_request", "message": "the request is not valid"}}
LINE_LIMIT = 65536


@contextmanager
def running(app: ASGIApp, **options: int) -> Iterator[ThreadingHTTPServer]:
    made = make_server(app, 0, **options)
    thread = threading.Thread(target=made.serve_forever, daemon=True)
    thread.start()
    try:
        yield made
    finally:
        made.shutdown()
        made.server_close()
        thread.join(timeout=5)


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ThreadingHTTPServer]:
    app = make_app(hand_data(tmp_path_factory.mktemp("serve")))
    with running(app) as made:
        yield made


def fetch(
    server: ThreadingHTTPServer, path: str, key: str | None = KEY, method: str = "GET"
) -> tuple[int, bytes]:
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=5)
    try:
        headers = {} if key is None else {"X-API-Key": key}
        connection.request(method, path, headers=headers)
        reply = connection.getresponse()
        return reply.status, reply.read()
    finally:
        connection.close()


def test_server_listens_on_loopback_only(server: ThreadingHTTPServer) -> None:
    assert server.server_address[0] == "127.0.0.1"


def test_real_request_over_a_socket(server: ThreadingHTTPServer) -> None:
    url = f"http://{HOST}:{server.server_port}/invoices?status=paid"
    request = urllib.request.Request(url, headers={"X-API-Key": KEY})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=5) as reply:
        body = json.loads(reply.read())
        assert reply.status == 200
        assert reply.headers["content-type"] == "application/json"
    assert [i["invoice_id"] for i in body["items"]] == ["I-1"]


def test_percent_codes_are_decoded_once(server: ThreadingHTTPServer) -> None:
    status, body = fetch(server, "/invoices/I%2D2")
    assert status == 200
    assert json.loads(body)["invoice_id"] == "I-2"
    assert fetch(server, "/invoices/I%252D2")[0] == 400


@pytest.mark.parametrize(
    ("path", "key", "method", "status"),
    [
        ("/invoices", None, "GET", 401),
        ("/invoices", "wrong-key-0123456789", "GET", 401),
        ("/invoices/I-9", KEY, "GET", 404),
        ("//invoices", KEY, "GET", 404),
        ("/aging", KEY, "GET", 400),
        ("/aging?as_of=2025-02-01", KEY, "GET", 200),
        ("/invoices", KEY, "POST", 405),
        ("/invoices", KEY, "OPTIONS", 405),
        ("/invoices", KEY, "BREW", 405),
        ("/invoices", KEY, "HEAD", 405),
    ],
)
def test_statuses_over_a_socket(
    server: ThreadingHTTPServer,
    path: str,
    key: str | None,
    method: str,
    status: int,
) -> None:
    got, body = fetch(server, path, key, method)
    assert got == status
    if method == "HEAD":
        assert body == b""
    else:
        json.loads(body)


@pytest.mark.parametrize("size", [1, 70_000, DRAIN_BYTES])
def test_post_with_a_body_gets_405(server: ThreadingHTTPServer, size: int) -> None:
    connection = http.client.HTTPConnection(HOST, server.server_port, timeout=10)
    try:
        connection.request(
            "POST", "/invoices", body=b"a" * size, headers={"X-API-Key": KEY}
        )
        reply = connection.getresponse()
        assert reply.status == 405
        assert json.loads(reply.read())["error"]["code"] == "method_not_allowed"
    finally:
        connection.close()


def raw(server: ThreadingHTTPServer, data: bytes) -> bytes:
    with socket.create_connection((HOST, server.server_port), timeout=5) as sock:
        sock.sendall(data)
        sock.shutdown(socket.SHUT_WR)
        chunks = []
        while part := sock.recv(4096):
            chunks.append(part)
    return b"".join(chunks)


def test_malformed_request_line_gets_the_json_error_shape(
    server: ThreadingHTTPServer,
) -> None:
    reply = raw(server, b"GET / extra HTTP/1.1 more\r\n\r\n")
    head, _, body = reply.partition(b"\r\n\r\n")
    assert b" 400 " in head.split(b"\r\n")[0]
    assert json.loads(body) == {
        "error": {"code": "bad_request", "message": "the request is not valid"}
    }


@pytest.mark.parametrize("data", [b"", b"\r\n", b"\n", b" \r\n", b" \t \r\n"])
def test_empty_request_line_is_closed_without_an_answer(
    server: ThreadingHTTPServer, data: bytes
) -> None:
    assert raw(server, data) == b""


def too_long(start: bytes) -> bytes:
    return start + b"a" * (LINE_LIMIT + 1 - len(start))


PARSE_FAILURES = [
    (400, b"%s / extra HTTP/1.1 more\r\n"),
    (400, b"%s / HTTP/x\r\n"),
    (414, too_long(b"%s /")),
    (431, b"%s / HTTP/1.1\r\n" + too_long(b"A: ")),
    (505, b"%s / HTTP/2.0\r\n"),
]


@pytest.mark.parametrize("method", [b"GET", b"HEAD"])
@pytest.mark.parametrize(("status", "template"), PARSE_FAILURES)
def test_parse_failures_over_a_socket(
    server: ThreadingHTTPServer, status: int, template: bytes, method: bytes
) -> None:
    data = template.replace(b"%s", method)
    if status == 414:
        data = too_long(method + b" /")
    reply = raw(server, data)
    head, _, body = reply.partition(b"\r\n\r\n")
    assert head.split(b"\r\n")[0].split()[1] == str(status).encode()
    if method == b"HEAD":
        assert body == b""
    else:
        assert json.loads(body) == BAD_BODY


def test_slow_request_is_cut_off(
    server: ThreadingHTTPServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ledgerpower.api.serve.REQUEST_SECONDS", 0.5)
    started = time.monotonic()
    with socket.create_connection((HOST, server.server_port), timeout=5) as sock:
        sock.sendall(b"GET /invoices HTTP/1.1\r\nA: ")
        sock.settimeout(0.05)
        closed = False
        while not closed and time.monotonic() - started < 5:
            try:
                sock.sendall(b"a")
                closed = sock.recv(4096) == b""
            except TimeoutError:
                continue
            except OSError:
                closed = True
    took = time.monotonic() - started
    assert closed
    assert 0.4 < took < 4
    assert fetch(server, "/invoices")[0] == 200


def test_silent_connection_is_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ledgerpower.api.serve.SOCKET_SECONDS", 0.3)
    app = make_app(hand_data(tmp_path))
    with running(app) as made:
        started = time.monotonic()
        with socket.create_connection((HOST, made.server_port), timeout=5) as sock:
            assert sock.recv(4096) == b""
    assert 0.2 < time.monotonic() - started < 4


def retried(made: ThreadingHTTPServer, request: bytes) -> bytes:
    deadline = time.monotonic() + 5
    reply = b""
    while not reply and time.monotonic() < deadline:
        try:
            reply = raw(made, request)
        except OSError:
            reply = b""
    return reply


def test_connections_over_the_cap_are_closed(tmp_path: Path) -> None:
    app = make_app(hand_data(tmp_path))
    request = b"GET /invoices HTTP/1.0\r\nX-API-Key: " + KEY.encode() + b"\r\n\r\n"
    with running(app, connections=1) as made:
        address = (HOST, made.server_port)
        with socket.create_connection(address, timeout=5):
            with socket.create_connection(address, timeout=5) as second:
                assert second.recv(4096) == b""
        for _ in range(2):
            assert retried(made, request).startswith(b"HTTP/1.0 200")


def test_slot_is_freed_when_a_thread_cannot_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: object) -> None:
        raise RuntimeError("no thread")

    made = make_server(make_app(hand_data(tmp_path)), 0, connections=1)
    try:
        monkeypatch.setattr(ThreadingHTTPServer, "process_request", boom)
        for _ in range(2):
            with socket.socket() as sock:
                with pytest.raises(RuntimeError, match=f"^{re.escape('no thread')}$"):
                    made.process_request(sock, (HOST, 1))
    finally:
        made.server_close()


@pytest.mark.parametrize("error", [BrokenPipeError, ConnectionResetError])
def test_client_that_leaves_during_the_reply_gives_no_traceback(
    server: ThreadingHTTPServer,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: type[ConnectionError],
) -> None:
    calls: list[int] = []

    def gone(self: object, data: bytes) -> int:
        calls.append(len(data))
        raise error("gone")

    monkeypatch.setattr("socketserver._SocketWriter.write", gone)
    request = b"GET /invoices HTTP/1.0\r\n\r\n"
    assert raw(server, request) == b""
    assert raw(server, b"GET / HTTP/2.0\r\n") == b""
    assert len(calls) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_client_that_resets_during_the_read_gives_no_traceback(
    server: ThreadingHTTPServer,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[int] = []

    def reset(self: BaseHTTPRequestHandler) -> None:
        calls.append(1)
        raise ConnectionResetError("reset")

    monkeypatch.setattr(BaseHTTPRequestHandler, "handle_one_request", reset)
    assert raw(server, b"") == b""
    assert calls == [1]
    assert "Traceback" not in capsys.readouterr().err


def test_access_log_has_the_path_without_the_query(
    server: ThreadingHTTPServer, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert fetch(server, "/vendors/V-1?token=hidden-value")[0] == 400
    raw(server, b"GET /x?token=hidden-value more words HTTP/1.1\r\n")
    raw(server, b"GET /x\x1b[31m?token=hidden-value HTTP/1.0\r\n\r\n")
    log = capsys.readouterr().err
    assert '"GET /vendors/V-1" 400' in log
    assert '"- -" 400' in log
    assert re.search(r'"GET /x\\+x1b\[31m" 401', log)
    assert "hidden-value" not in log
    assert "?" not in log
    assert "\x1b" not in log


def test_documented_server_limits_are_the_limits() -> None:
    assert (MAX_CONNECTIONS, REQUEST_SECONDS, SOCKET_SECONDS) == (16, 15, 10)
    assert DRAIN_BYTES == 1_000_000
    for name in ("SECURITY.md", "docs/adr/0003-hand-written-swagger.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert f"at most {MAX_CONNECTIONS} connections" in text, name
        assert f"after {REQUEST_SECONDS} seconds" in text, name
        assert f"silent for {SOCKET_SECONDS} seconds" in text, name
    security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert f"drops up to {DRAIN_BYTES} bytes" in security


def setup_run_section() -> str:
    text = (ROOT / "docs" / "setup.md").read_text(encoding="utf-8")
    return text.split("## Run the API on your machine")[1].split("\n## ")[0]


def test_setup_commands_match_the_code(tmp_path: Path) -> None:
    section = setup_run_section()
    commands = re.findall(r"(?m)^[0-9]\. [^`\n]*`([^`]+)`$", section)
    assert len(commands) == 4
    data, key, start, ask = (shlex.split(command) for command in commands)
    spec = (ROOT / "docs" / "spec.md").read_text(encoding="utf-8")
    assert f"\n{shlex.join(data).removeprefix('.venv/bin/')}\n" in spec
    assert key == ["export", f"{API_KEY_ENV}={PLACEHOLDER_KEY}"]
    assert start[:3] == [".venv/bin/python", "-m", "ledgerpower.api.serve"]
    options = build_parser().parse_args(start[3:])
    assert options.data == Path(data[data.index("--out") + 1])
    assert options.port == DEFAULT_PORT
    assert f"port {DEFAULT_PORT} is taken, add `--port 0`" in section
    assert build_parser().parse_args([*start[3:], "--port", "0"]).port == 0
    assert ask[:2] == ["curl", "-H"]
    name, value = ask[2].split(": ")
    assert name.lower().encode() == KEY_HEADER
    assert value == f"${API_KEY_ENV}"
    url = urlsplit(ask[3])
    assert (url.scheme, url.hostname, url.port) == ("http", HOST, DEFAULT_PORT)
    app = make_app(hand_data(tmp_path))
    assert call(app, url.path, url.query).status == 200
    for status in ("400", "414", "431", "505"):
        assert status in section
    assert (
        "A request line that is empty or holds only whitespace is closed with no"
        " answer" in section
    )
    assert "100 or more header lines" in section


@pytest.mark.parametrize(("lines", "status"), [(99, b"401"), (100, b"431")])
def test_header_line_limit(
    server: ThreadingHTTPServer, lines: int, status: bytes
) -> None:
    headers = b"".join(b"A%d: b\r\n" % n for n in range(lines))
    reply = raw(server, b"GET /aging HTTP/1.1\r\n" + headers + b"\r\n")
    assert reply.split(b"\r\n")[0].split()[1] == status


def test_handler_has_no_other_made_up_attributes(tmp_path: Path) -> None:
    handler = handler_for(make_app(hand_data(tmp_path)))
    name = "nothing"
    with pytest.raises(AttributeError, match=f"^{re.escape(name)}$"):
        getattr(handler.__new__(handler), name)


def test_handler_gives_an_empty_request_body(tmp_path: Path) -> None:
    handler = handler_for(make_app(hand_data(tmp_path)))
    receive = vars(handler)["receive"]

    async def go() -> object:
        return await receive(handler.__new__(handler))

    assert asyncio.run(go()) == {
        "type": "http.request",
        "body": b"",
        "more_body": False,
    }


def test_main_refuses_a_weak_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(API_KEY_ENV, "short")
    assert main(["--data", str(hand_data(tmp_path))]) == 1
    assert capsys.readouterr().out == (
        "Error: LEDGERPOWER_API_KEY must be set to 16 to 128 visible ASCII characters\n"
    )


def test_main_reports_bad_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(API_KEY_ENV, KEY)
    assert main(["--data", str(tmp_path)]) == 1
    assert capsys.readouterr().out == "Error: vendors.csv: cannot open the file\n"


def test_main_reports_a_busy_port(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    server: ThreadingHTTPServer,
) -> None:
    monkeypatch.setenv(API_KEY_ENV, KEY)
    args = ["--data", str(hand_data(tmp_path)), "--port", str(server.server_port)]
    assert main(args) == 1
    assert capsys.readouterr().out == "Error: cannot listen on the port\n"


@pytest.mark.parametrize("port", ["-1", "65536", "x"])
def test_bad_port_is_a_usage_error(port: str) -> None:
    with pytest.raises(SystemExit, match=f"^{re.escape('2')}$"):
        main(["--data", ".", "--port", port])


def test_largest_port_number_is_accepted() -> None:
    assert port_number("65535") == 65535
    assert port_number("0") == 0


def test_main_serves_until_interrupted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def stop(self: ThreadingHTTPServer, poll_interval: float = 0.5) -> None:
        raise KeyboardInterrupt

    monkeypatch.setenv(API_KEY_ENV, KEY)
    monkeypatch.setattr(ThreadingHTTPServer, "serve_forever", stop)
    assert main(["--data", str(hand_data(tmp_path)), "--port", "0"]) == 0
    assert capsys.readouterr().out.startswith("Serving http://127.0.0.1:")
