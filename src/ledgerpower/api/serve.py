import argparse
import asyncio
import contextlib
import socket
import sys
import threading
from collections.abc import Callable, MutableMapping, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from ledgerpower.api.app import (
    ASGIApp,
    ConfigError,
    create_app,
    error_body,
    send_json,
)
from ledgerpower.output import run_cli
from ledgerpower.pac import clean
from ledgerpower.synthmap import SynthError

HOST = "127.0.0.1"
DEFAULT_PORT = 8000
SOCKET_SECONDS = 10
REQUEST_SECONDS: float = 15
MAX_CONNECTIONS = 16
DRAIN_BYTES = 1_000_000


def handler_for(app: ASGIApp) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        timeout = SOCKET_SECONDS
        default_request_version = "HTTP/1.0"
        raw_requestline: bytes

        def setup(self) -> None:
            super().setup()
            self.deadline = threading.Timer(REQUEST_SECONDS, self.cut)
            self.deadline.daemon = True
            self.deadline.start()

        def cut(self) -> None:
            with contextlib.suppress(OSError):
                self.connection.shutdown(socket.SHUT_RDWR)

        def handle(self) -> None:
            with contextlib.suppress(ConnectionError):
                super().handle()

        def finish(self) -> None:
            try:
                super().finish()
                self.drain()
            finally:
                self.deadline.cancel()

        def drain(self) -> None:
            left = DRAIN_BYTES
            with contextlib.suppress(OSError):
                self.connection.shutdown(socket.SHUT_WR)
                while left > 0:
                    part = self.connection.recv(min(left, 65536))
                    if not part:
                        break
                    left -= len(part)

        def __getattr__(self, name: str) -> Callable[[], None]:
            if name.startswith("do_"):
                return self.bridge
            raise AttributeError(name)

        def bridge(self) -> None:
            target = self.requestline.split()[1]
            path, _, query = target.partition("?")
            scope: dict[str, Any] = {
                "type": "http",
                "method": self.command,
                "path": unquote(path),
                "query_string": query.encode("latin-1"),
                "headers": [
                    (name.lower().encode("latin-1"), value.encode("latin-1"))
                    for name, value in self.headers.items()
                ],
            }

            async def run() -> None:
                await app(scope, self.receive, self.reply)

            asyncio.run(run())

        async def receive(self) -> MutableMapping[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def reply(self, message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start":
                self.send_response(message["status"])
                for name, value in message["headers"]:
                    self.send_header(name.decode("latin-1"), value.decode("latin-1"))
                self.end_headers()
            else:
                self.wfile.write(message["body"])

        def send_error(
            self, code: int, message: str | None = None, explain: str | None = None
        ) -> None:
            body = error_body(400, "the request is not valid")
            first = self.raw_requestline.split(maxsplit=1)[:1]
            method = "HEAD" if first == [b"HEAD"] else "GET"
            asyncio.run(send_json(self.reply, code, body, method))

        def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
            command, path = "-", "-"
            if self.command:
                command, path = self.command, self.path.partition("?")[0]
            self.log_message('"%s %s" %s', clean(command), clean(path), code)

        def version_string(self) -> str:
            return "ledgerpower"

    return Handler


class LocalServer(ThreadingHTTPServer):
    def __init__(
        self, port: int, handler: type[BaseHTTPRequestHandler], connections: int
    ) -> None:
        super().__init__((HOST, port), handler)
        self.slots = threading.BoundedSemaphore(connections)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def make_server(
    app: ASGIApp, port: int, connections: int = MAX_CONNECTIONS
) -> ThreadingHTTPServer:
    return LocalServer(port, handler_for(app), connections)


def port_number(text: str) -> int:
    if not text.isascii() or not text.isdigit() or len(text) > 5 or int(text) > 65535:
        raise argparse.ArgumentTypeError("port must be a whole number up to 65535")
    return int(text)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m ledgerpower.api.serve")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--port", type=port_number, default=DEFAULT_PORT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        app = create_app(args.data)
        server = make_server(app, args.port)
    except (ConfigError, SynthError) as error:
        print(f"Error: {error}")
        return 1
    except OSError:
        print("Error: cannot listen on the port")
        return 1
    print(f"Serving http://{HOST}:{server.server_port} (local use only)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main()))
