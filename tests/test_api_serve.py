import asyncio
import http.client
import json
import re
import socket
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from ledgerpower.api.app import API_KEY_ENV
from ledgerpower.api.serve import (
    HOST,
    handler_for,
    main,
    make_server,
    port_number,
)
from tests.api_support import KEY, hand_data, make_app


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ThreadingHTTPServer]:
    app = make_app(hand_data(tmp_path_factory.mktemp("serve")))
    made = make_server(app, 0)
    thread = threading.Thread(target=made.serve_forever, daemon=True)
    thread.start()
    yield made
    made.shutdown()
    made.server_close()
    thread.join(timeout=5)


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
