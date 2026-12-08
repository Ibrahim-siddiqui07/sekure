"""Test doubles for the package registry: a canned fetcher (no sockets) and a local HTTP server (real urllib)."""
from __future__ import annotations

import gzip
import http.server
import socket
import threading
import time
from contextlib import contextmanager
from typing import Iterator

from sekure.security import pkg_registry


class FakeRegistry:
    """Replaces `pkg_registry._open`. Routes map a URL to (status, headers, body chunks) or an exception."""

    def __init__(self, routes: dict[str, object] | None = None, default: object = None) -> None:
        self.routes = dict(routes or {})
        self.default = default
        self.calls: list[str] = []

    def __call__(self, url: str, headers: dict[str, str], timeout: float) -> pkg_registry.Reply:
        self.calls.append(url)
        route = self.routes.get(url, self.default)
        if route is None:
            raise AssertionError(f"no fake route for {url}")
        if isinstance(route, BaseException):
            raise route
        status, reply_headers, chunks = route  # type: ignore[misc] - a 3-tuple once the exception case is out
        pending = list(chunks)

        def read(_n: int) -> bytes:
            return pending.pop(0) if pending else b""

        return pkg_registry.Reply(status, {k.lower(): v for k, v in reply_headers.items()}, read, lambda: None)


def chunked(body: bytes, size: int) -> list[bytes]:
    return [body[i:i + size] for i in range(0, len(body), size)] or [b""]


def gz(body: bytes) -> bytes:
    return gzip.compress(body)


class _Handler(http.server.BaseHTTPRequestHandler):
    routes: dict[str, tuple[int, dict[str, str], list[bytes]]] = {}
    seen: list[tuple[str, dict[str, str]]] = []

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        self.seen.append((self.path, dict(self.headers.items())))
        status, headers, chunks = self.routes.get(self.path, (404, {}, [b"not found"]))
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(sum(len(c) for c in chunks)))
        self.end_headers()
        for chunk in chunks:
            self.wfile.write(chunk)
            self.wfile.flush()

    def log_message(self, *_args: object) -> None:
        pass


class _QuietServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        pass  # a client that stops reading mid-body (a cap was hit) is expected


@contextmanager
def local_server(routes: dict[str, tuple[int, dict[str, str], list[bytes]]]) -> Iterator[tuple[str, list]]:
    """A threaded HTTP server on 127.0.0.1 (ephemeral port). Yields (base URL, list of (path, headers) seen)."""
    handler = type("Handler", (_Handler,), {"routes": routes, "seen": []})
    server = _QuietServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/", handler.seen
    finally:
        server.shutdown()
        server.server_close()


@contextmanager
def silent_server() -> Iterator[int]:
    """Accepts connections and never answers (a hung registry or proxy). Yields the port."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    held: list[socket.socket] = []
    stop = threading.Event()

    def accept() -> None:
        sock.settimeout(0.1)
        while not stop.is_set():
            try:
                conn, _ = sock.accept()
                held.append(conn)
            except OSError:
                continue

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield sock.getsockname()[1]
    finally:
        stop.set()
        thread.join(1)
        for conn in held:
            conn.close()
        sock.close()


def closed_port() -> int:
    """A port with nothing listening (bound, then released)."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    time.sleep(0.01)
    return port
