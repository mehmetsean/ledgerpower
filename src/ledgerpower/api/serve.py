import argparse
import asyncio
import sys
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
from ledgerpower.synthmap import SynthError

HOST = "127.0.0.1"
DEFAULT_PORT = 8000
SOCKET_SECONDS = 10


def handler_for(app: ASGIApp) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        timeout = SOCKET_SECONDS
        default_request_version = "HTTP/1.0"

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
            body = error_body("bad_request", "the request is not valid")
            asyncio.run(send_json(self.reply, code, body, "GET"))

        def version_string(self) -> str:
            return "ledgerpower"

    return Handler


def make_server(app: ASGIApp, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((HOST, port), handler_for(app))


def port_number(text: str) -> int:
    if not text.isascii() or not text.isdigit() or len(text) > 5 or int(text) > 65535:
        raise argparse.ArgumentTypeError("port must be a whole number up to 65535")
    return int(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ledgerpower.api.serve")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--port", type=port_number, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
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
    sys.exit(main())
