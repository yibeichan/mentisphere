# SPDX-License-Identifier: Apache-2.0
"""`menti serve`: a local, read-only HTTP server for a built data folder and the built app.

Contract: `GET /data/<layout path>` returns a file of the data folder (layout version 0,
only the paths listed in LAYOUT_PATTERNS); every other path outside `/data/` and `/api/`
serves the built frontend, with `index.html` for unknown extension-less paths.

This is a trust boundary: the request path is untrusted input that selects a local file.
"""
from __future__ import annotations

import os
import re
import socket
import stat
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from .data import Data, MentiError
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


def open_regular(root: Path, rel: str) -> tuple[int, os.stat_result] | None:
    """Open `root/rel` and return (fd, fstat), or None.

    No component may be a symlink (O_NOFOLLOW at every step, relative to the parent's fd), and the
    file must be a regular file with a single hard link, so nothing outside the folder can be
    reached by a link inside it. The caller serves from the returned fd, not by reopening the path.
    """
    parts = rel.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    try:
        dirfd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        for part in parts[:-1]:
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dirfd)
            os.close(dirfd)
            dirfd = nxt
        # O_NONBLOCK: opening a FIFO must not hang the server.
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=dirfd)
    except OSError:
        return None
    finally:
        os.close(dirfd)
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        os.close(fd)
        return None
    return fd, st


class FdResponse:
    """Streams an already opened file descriptor (closed when the response ends)."""

    def __init__(self, fd: int, size: int, media_type: str, head_only: bool,
                 headers: dict[str, str] | None = None):
        self.fd, self.size, self.media_type, self.head_only = fd, size, media_type, head_only
        self.headers = headers or {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            headers = [(b"content-type", self.media_type.encode()), (b"content-length", str(self.size).encode())]
            headers += [(k.lower().encode(), v.encode()) for k, v in self.headers.items()]
            await send({"type": "http.response.start", "status": 200, "headers": headers})
            remaining = 0 if self.head_only else self.size
            while remaining > 0:
                chunk = await run_in_threadpool(os.read, self.fd, min(remaining, 1 << 16))
                if not chunk:
                    break
                remaining -= len(chunk)
                await send({"type": "http.response.body", "body": chunk, "more_body": remaining > 0})
            if remaining == 0 and self.size > 0 and not self.head_only:
                return
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            os.close(self.fd)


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
    """404 for a request path with a control character, before any routing."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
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
        return FdResponse(opened[0], opened[1].st_size, content_type(rel), request.method == "HEAD",
                          {"Cache-Control": "no-cache"})

    async def api_route(request: Request) -> Response:
        return _not_found()

    async def front_route(request: Request) -> Response:
        rel = request.scope["path"].removeprefix("/")
        parts = rel.split("/")
        if "\0" in rel or "\\" in rel or any(p in ("..", ".") or p.startswith(".") for p in parts) \
                or rel.endswith(".map"):
            return _not_found()  # dotfiles and source maps are never served
        head = request.method == "HEAD"
        if rel and not rel.endswith("/"):
            opened = open_regular(front_root, rel)
            if opened is not None:
                return FdResponse(opened[0], opened[1].st_size, content_type(rel), head)
            if "." in parts[-1]:
                return _not_found()  # a missing asset is a 404, not the app page
        opened = open_regular(front_root, "index.html")
        if opened is None:
            return _not_found()
        return FdResponse(opened[0], opened[1].st_size, "text/html; charset=utf-8", head,
                          {"Cache-Control": "no-cache"})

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


def _run_uvicorn(app: ASGIApp, what: str, **kwargs: Any) -> None:
    """uvicorn.run, with its exits mapped to MentiError (it calls sys.exit(1) or sys.exit(3))."""
    import uvicorn

    try:
        uvicorn.run(app, log_level="warning", **kwargs)
    except SystemExit as exc:
        if exc.code not in (0, None):
            raise MentiError(f"server failed to start on {what} (uvicorn exit {exc.code}); "
                             "is the port or socket already in use?") from None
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
            print(f"menti: serving on http://{shown}:{port}/", file=sys.stderr)
            _run_uvicorn(app, f"{shown}:{port}", host=host, port=port)
    except _Terminated:
        pass  # SIGTERM is a normal way to stop
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
