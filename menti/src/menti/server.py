# SPDX-License-Identifier: Apache-2.0
"""`menti serve`: a local, read-only HTTP server for a built data folder and the built app.

Contract: `GET /data/<layout path>` returns a file of the data folder (layout version 0,
only the paths listed in LAYOUT_PATTERNS); every other path outside `/data/` and `/api/`
serves the built frontend, with `index.html` for unknown extension-less paths.

This is a trust boundary: the request path is untrusted input that selects a local file.
"""
from __future__ import annotations

import asyncio
import errno
import os
import re
import socket
import stat
from email.utils import formatdate, parsedate_to_datetime
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from .data import Data, MentiError, open_regular
from .viewurl import DEFAULT_HOST, DEFAULT_PORT

LOOPBACK_NAMES = ("127.0.0.1", "::1", "localhost")

_SEG = r"[A-Za-z0-9][A-Za-z0-9._-]*"
# The paths of the data layout (docs/DATA.md); nothing else under /data/ is served.
LAYOUT_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p) for p in (
    r"build-manifest\.json",
    r"catalog\.json",
    rf"surfaces/{_SEG}/[LR]\.{_SEG}\.glb",
    rf"surfaces/{_SEG}/[LR]\.{_SEG}\.coords\.bin",
    rf"labels/{_SEG}/{_SEG}/[LR]\.labels\.bin",
    rf"labels/{_SEG}/table\.json",
    rf"volumes/{_SEG}/{_SEG}\.nii\.gz",
    rf"subcortex/{_SEG}/{_SEG}\.glb",
))

CONTENT_TYPES = {
    ".json": "application/json",
    ".glb": "model/gltf-binary",
    ".bin": "application/octet-stream",
    ".gz": "application/gzip",  # .nii.gz
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".map": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2",
    ".wasm": "application/wasm",
}


def content_type(name: str) -> str:
    return CONTENT_TYPES.get(os.path.splitext(name)[1].lower(), "application/octet-stream")


def is_layout_path(rel: str) -> bool:
    """True for a relative POSIX path that matches one layout pattern exactly."""
    return (
        len(rel) <= 512
        and "\0" not in rel and "\\" not in rel and ".." not in rel
        and any(p.fullmatch(rel) for p in LAYOUT_PATTERNS)
    )


class FdResponse:
    """Streams an already opened file descriptor (closed when the response ends).

    Stops reading when the client disconnects."""

    def __init__(self, fd: int, size: int, media_type: str, head_only: bool,
                 headers: dict[str, str] | None = None):
        self.fd, self.size, self.media_type, self.head_only = fd, size, media_type, head_only
        self.headers = headers or {}
        self._reading: asyncio.Future[bytes] | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        gone = asyncio.Event()

        async def watch() -> None:
            while True:
                if (await receive())["type"] == "http.disconnect":
                    gone.set()
                    return

        watcher = asyncio.ensure_future(watch())
        try:
            headers = [(b"content-type", self.media_type.encode()), (b"content-length", str(self.size).encode())]
            headers += [(k.lower().encode(), v.encode()) for k, v in self.headers.items()]
            await send({"type": "http.response.start", "status": 200, "headers": headers})
            remaining = 0 if self.head_only else self.size
            while remaining > 0 and not gone.is_set():
                reading = asyncio.ensure_future(run_in_threadpool(os.read, self.fd, min(remaining, 1 << 16)))
                self._reading = reading
                chunk = await asyncio.shield(reading)  # a cancel here leaves the read running; see finally
                if not chunk:
                    break
                remaining -= len(chunk)
                await send({"type": "http.response.body", "body": chunk, "more_body": remaining > 0})
            if remaining > 0 or self.size == 0 or self.head_only:
                await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            watcher.cancel()
            reading = self._reading
            if reading is not None and not reading.done():
                # Cancelled mid-read: the worker thread still uses the fd, so close it only when the read
                # returns (closing now could hand the number to another file the thread would then read).
                reading.add_done_callback(lambda _: os.close(self.fd))
            else:
                os.close(self.fd)


def file_response(request: Request, opened: tuple[int, os.stat_result], media_type: str,
                  headers: dict[str, str] | None = None) -> Response | FdResponse:
    """200 from the open fd, with ETag and Last-Modified; 304 when the client's copy is current."""
    fd, st = opened
    etag = f'W/"{st.st_size:x}-{st.st_mtime_ns:x}"'
    validators = {"ETag": etag, "Last-Modified": formatdate(st.st_mtime, usegmt=True)}
    current = False
    inm = request.headers.get("if-none-match")
    if inm is not None:
        current = inm.strip() == "*" or etag in [t.strip() for t in inm.split(",")]
    else:
        ims = request.headers.get("if-modified-since")
        if ims:
            try:
                current = int(st.st_mtime) <= parsedate_to_datetime(ims).timestamp()
            except (TypeError, ValueError):
                current = False
    if current:
        os.close(fd)
        return Response(status_code=304, headers={**validators, **(headers or {})})
    return FdResponse(fd, st.st_size, media_type, request.method == "HEAD", {**validators, **(headers or {})})


_HOST = re.compile(r"(?P<name>[a-z0-9.]+|\[[0-9a-f:]+\])(?::[0-9]{1,5})?")


class HostCheck:
    """Reject a Host header that is not exactly `host[:port]` with a host in `allowed` (DNS rebinding)."""

    def __init__(self, app: ASGIApp, allowed: frozenset[str] | None):
        self.app, self.allowed = app, allowed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and self.allowed is not None:
            host = ""
            for k, v in scope["headers"]:
                if k == b"host":
                    host = v.decode("latin-1").lower()
                    break
            m = _HOST.fullmatch(host)
            if m is None or m.group("name").strip("[]") not in self.allowed:
                await PlainTextResponse("bad host\n", status_code=421)(scope, receive, send)
                return
        await self.app(scope, receive, send)


class PathGuard:
    """431 for oversized headers, 404 for a request path with a control character, before any routing."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            if sum(len(k) + len(v) + 4 for k, v in scope["headers"]) > MAX_HEADER_BYTES:
                await PlainTextResponse("request headers too large\n", status_code=431)(scope, receive, send)
                return
            raw = scope.get("raw_path") or b""
            text = scope["path"] + raw.decode("latin-1")
            if any(ord(c) < 0x20 or ord(c) == 0x7F for c in text):
                await _not_found()(scope, receive, send)
                return
        await self.app(scope, receive, send)


class SecurityHeaders:
    """nosniff on every response; no CORS headers are ever added."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def wrapped(message: Any) -> None:
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-content-type-options"]
                headers.append((b"x-content-type-options", b"nosniff"))
                message = {**message, "headers": headers}
            await send(message)
        await self.app(scope, receive, wrapped if scope["type"] == "http" else send)


def _not_found() -> Response:
    return PlainTextResponse("not found\n", status_code=404)


def check_frontend_dir(frontend: Path) -> Path:
    if not frontend.is_dir() or not (frontend / "index.html").is_file():
        raise MentiError(
            f"no built frontend at {frontend} (needs index.html): run `npm run build` in frontend/ "
            "or pass --frontend <dir>")
    return frontend.resolve()


def default_frontend_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "frontend" / "dist"


def create_app(data_dir: Path, frontend_dir: Path, allowed_hosts: frozenset[str] | None = None) -> ASGIApp:
    """Validate the folders and build the app. `allowed_hosts` None disables the Host check."""
    Data(data_dir)  # raises MentiError for a missing, unfinished or invalid data folder
    data_root = data_dir.resolve()
    front_root = check_frontend_dir(frontend_dir)

    async def data_route(request: Request) -> Response:
        rel = request.scope["path"].removeprefix("/data/")
        if not is_layout_path(rel):
            return _not_found()
        opened = open_regular(data_root, rel)
        if opened is None:
            return _not_found()
        return file_response(request, opened, content_type(rel), {"Cache-Control": "no-cache"})

    async def api_route(request: Request) -> Response:
        return _not_found()

    async def front_route(request: Request) -> Response:
        rel = request.scope["path"].removeprefix("/")
        parts = rel.split("/")
        if "\0" in rel or "\\" in rel or any(p in ("..", ".") or p.startswith(".") for p in parts) \
                or rel.endswith(".map"):
            return _not_found()  # dotfiles and source maps are never served
        if rel and not rel.endswith("/"):
            opened = open_regular(front_root, rel)
            if opened is not None:
                return file_response(request, opened, content_type(rel), {"Cache-Control": "no-cache"})
            if "." in parts[-1]:
                return _not_found()  # a missing asset is a 404, not the app page
        opened = open_regular(front_root, "index.html")
        if opened is None:
            return _not_found()
        return file_response(request, opened, "text/html; charset=utf-8", {"Cache-Control": "no-cache"})

    routes = [
        Route("/data", api_route, methods=["GET", "HEAD"]),
        Route("/data/{path:path}", data_route, methods=["GET", "HEAD"]),
        Route("/api", api_route, methods=["GET", "HEAD"]),
        Route("/api/{path:path}", api_route, methods=["GET", "HEAD"]),
        Route("/{path:path}", front_route, methods=["GET", "HEAD"]),
    ]
    app: ASGIApp = Starlette(routes=routes)
    app = HostCheck(app, allowed_hosts)
    app = PathGuard(app)
    return SecurityHeaders(app)


def is_loopback(host: str) -> bool:
    return host.strip("[]").lower() in LOOPBACK_NAMES


def _bind_unix_socket(path: str) -> socket.socket:
    """Listening socket readable only by this user from the moment it exists (uvicorn would chmod 666)."""
    if os.path.lexists(path):
        if not stat.S_ISSOCK(os.lstat(path).st_mode):
            raise MentiError(f"--uds path exists and is not a socket: {path}")
        probe = socket.socket(socket.AF_UNIX)
        try:
            probe.connect(path)
        except OSError:
            os.unlink(path)  # stale socket of a dead server
        else:
            raise MentiError(f"--uds path is in use by a running server: {path}")
        finally:
            probe.close()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o177)
    try:
        sock.bind(path)
    except OSError as exc:
        sock.close()
        raise MentiError(f"cannot bind unix socket {path}: {exc}") from None
    finally:
        os.umask(old)
    os.chmod(path, 0o600)
    sock.listen(128)
    return sock


def socket_identity(path: str) -> tuple[int, int]:
    st = os.lstat(path)
    return st.st_dev, st.st_ino


def unlink_if_ours(path: str, identity: tuple[int, int]) -> bool:
    """Remove `path` only if it is still the socket this process bound (same device and inode)."""
    try:
        st = os.lstat(path)
        if stat.S_ISSOCK(st.st_mode) and (st.st_dev, st.st_ino) == identity:
            os.unlink(path)
            return True
    except OSError:
        pass
    return False


class _Terminated(BaseException):
    """SIGTERM, re-raised by uvicorn after its own shutdown; lets `finally` clean up."""


def _on_sigterm(signum: int, frame: Any) -> None:
    raise _Terminated()


# Limits against a local client that holds connections open or sends huge headers.
KEEP_ALIVE_SECONDS = 5  # idle time allowed between requests on one connection
REQUEST_TIMEOUT_SECONDS = 10  # from the first byte of a request to its complete header block
MAX_HEADER_BYTES = 16384  # all request headers together; more is answered with 431
MAX_CONNECTIONS = 128  # open connections; more get 503


def request_protocol() -> type:
    """uvicorn's h11 protocol plus a deadline for the request header block.

    uvicorn times out an idle keep-alive connection, but not a connection that sent half a request,
    so a local client could hold connections open forever."""
    import h11
    from uvicorn.protocols.http.h11_impl import H11Protocol

    class Protocol(H11Protocol):
        _deadline: float | None = None

        def connection_made(self, transport: Any) -> None:
            super().connection_made(transport)
            # A connection that sends nothing is dropped like one that sends half a request.
            self._deadline = self.loop.time() + REQUEST_TIMEOUT_SECONDS
            self.timeout_keep_alive_task = self.loop.call_later(REQUEST_TIMEOUT_SECONDS, self._abort_slow_request)

        def data_received(self, data: bytes) -> None:
            super().data_received(data)
            if self.transport.is_closing():
                return
            if self.conn.their_state is h11.IDLE:  # header block still incomplete
                now = self.loop.time()
                if self._deadline is None:
                    self._deadline = now + REQUEST_TIMEOUT_SECONDS
                self._unset_keepalive_if_required()
                self.timeout_keep_alive_task = self.loop.call_later(
                    max(self._deadline - now, 0), self._abort_slow_request)
            else:
                self._deadline = None

        def _abort_slow_request(self) -> None:
            if not self.transport.is_closing():
                self.transport.close()

    return Protocol


def _bind_tcp_socket(host: str, port: int) -> socket.socket:
    """Listening TCP socket, so a bind failure is reported with its cause before anything is announced."""
    try:
        family, kind, proto, _, addr = socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE)[0]
    except socket.gaierror as exc:
        raise MentiError(f"cannot resolve host {host!r}: {exc}") from None
    sock = socket.socket(family, kind, proto)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(addr)
        sock.listen(128)
    except OSError as exc:
        sock.close()
        if exc.errno == errno.EADDRINUSE:
            raise MentiError(f"port {port} on {host} is already in use") from None
        if exc.errno == errno.EACCES:
            raise MentiError(f"permission denied binding port {port} on {host}") from None
        raise MentiError(f"cannot bind {host}:{port}: {exc.strerror or exc}") from None
    return sock


def _run_uvicorn(app: ASGIApp, what: str, **kwargs: Any) -> None:
    """uvicorn.run with limits, and its exits mapped to MentiError (it calls sys.exit(1) or sys.exit(3))."""
    import uvicorn

    try:
        uvicorn.run(app, log_level="warning", http=request_protocol(), server_header=False,
                    timeout_keep_alive=KEEP_ALIVE_SECONDS, h11_max_incomplete_event_size=MAX_HEADER_BYTES,
                    limit_concurrency=MAX_CONNECTIONS, **kwargs)
    except SystemExit as exc:
        if exc.code not in (0, None):
            raise MentiError(f"server failed on {what} (uvicorn exit {exc.code})") from None
    except OSError as exc:
        raise MentiError(f"server failed on {what}: {exc}") from None


def serve(data_dir: Path, frontend_dir: Path, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
          uds: str | None = None, allow_remote: bool = False) -> None:
    import signal
    import sys

    host = host.strip("[]")  # accept [::1] as well as ::1
    if uds is None and not 1 <= port <= 65535:
        raise MentiError(f"port must be 1 to 65535, got {port}")
    if uds is None and not is_loopback(host) and not allow_remote:
        raise MentiError(
            f"refusing to listen on {host}: not a loopback address. The server has no login; "
            "pass --allow-remote only if you accept that anyone who can reach the port can read the data folder")
    remote = uds is None and not is_loopback(host)
    app = create_app(data_dir, frontend_dir, None if remote else frozenset(LOOPBACK_NAMES))
    if remote:
        print(f"warning: listening on {host}:{port} without authentication; the data folder is readable "
              "by anyone who can reach this port", file=sys.stderr)
    try:
        previous = signal.signal(signal.SIGTERM, _on_sigterm)
    except ValueError:  # not the main thread
        previous = None
    try:
        if uds is not None:
            sock = _bind_unix_socket(uds)
            identity = socket_identity(uds)
            print(f"menti: serving on unix socket {uds}", file=sys.stderr)
            try:
                _run_uvicorn(app, f"unix socket {uds}", fd=sock.fileno())
            finally:
                sock.close()
                unlink_if_ours(uds, identity)
        else:
            shown = f"[{host}]" if ":" in host else host
            tcp = _bind_tcp_socket(host, port)
            print(f"menti: serving on http://{shown}:{port}/", file=sys.stderr)
            try:
                _run_uvicorn(app, f"{shown}:{port}", fd=tcp.fileno())
            finally:
                tcp.close()
    except _Terminated:
        pass  # SIGTERM is a normal way to stop
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
