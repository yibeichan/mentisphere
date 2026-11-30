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
from starlette.responses import FileResponse, PlainTextResponse, Response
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


def _safe_file(root: Path, rel: str, allow_symlinks: bool) -> Path | None:
    """The regular file `root/rel`, or None. Rejects symlinks (data) or escapes from root (all)."""
    parts = rel.split("/")
    cur = root
    for part in parts:
        cur = cur / part
        try:
            st = os.lstat(cur)
        except OSError:
            return None
        if stat.S_ISLNK(st.st_mode) and not allow_symlinks:
            return None
    try:
        real = Path(os.path.realpath(cur))
        if not real.is_relative_to(Path(os.path.realpath(root))):
            return None
        if not stat.S_ISREG(os.stat(real).st_mode):
            return None
    except OSError:
        return None
    return real if allow_symlinks else cur


class HostCheck:
    """Reject a Host header that is not one of `allowed` (DNS rebinding defense)."""

    def __init__(self, app: ASGIApp, allowed: frozenset[str] | None):
        self.app, self.allowed = app, allowed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and self.allowed is not None:
            host = ""
            for k, v in scope["headers"]:
                if k == b"host":
                    host = v.decode("latin-1").lower()
                    break
            name = host[: host.index("]") + 1] if host.startswith("[") and "]" in host else host.split(":")[0]
            name = name.strip("[]")
            if name not in self.allowed:
                await PlainTextResponse("bad host\n", status_code=421)(scope, receive, send)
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
        rel = request.path_params["path"]
        if not is_layout_path(rel):
            return _not_found()
        file = _safe_file(data_root, rel, allow_symlinks=False)
        if file is None:
            return _not_found()
        return FileResponse(file, media_type=content_type(rel), headers={"Cache-Control": "no-cache"})

    async def api_route(request: Request) -> Response:
        return _not_found()

    async def front_route(request: Request) -> Response:
        rel = request.path_params.get("path", "")
        if "\0" in rel or "\\" in rel or any(p in ("..", ".") for p in rel.split("/")):
            return _not_found()
        if rel and not rel.endswith("/"):
            file = _safe_file(front_root, rel, allow_symlinks=True)
            if file is not None:
                return FileResponse(file, media_type=content_type(rel))
            if "." in rel.rsplit("/", 1)[-1]:
                return _not_found()  # a missing asset is a 404, not the app page
        index = _safe_file(front_root, "index.html", allow_symlinks=True)
        if index is None:
            return _not_found()
        return FileResponse(index, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    routes = [
        Route("/data", api_route, methods=["GET", "HEAD"]),
        Route("/data/{path:path}", data_route, methods=["GET", "HEAD"]),
        Route("/api", api_route, methods=["GET", "HEAD"]),
        Route("/api/{path:path}", api_route, methods=["GET", "HEAD"]),
        Route("/{path:path}", front_route, methods=["GET", "HEAD"]),
    ]
    app: ASGIApp = Starlette(routes=routes)
    app = HostCheck(app, allowed_hosts)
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


def serve(data_dir: Path, frontend_dir: Path, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
          uds: str | None = None, allow_remote: bool = False) -> None:
    import sys

    import uvicorn

    if uds is None and not is_loopback(host) and not allow_remote:
        raise MentiError(
            f"refusing to listen on {host}: not a loopback address. The server has no login; "
            "pass --allow-remote only if you accept that anyone who can reach the port can read the data folder")
    remote = uds is None and not is_loopback(host)
    app = create_app(data_dir, frontend_dir, None if remote else frozenset(LOOPBACK_NAMES))
    if remote:
        print(f"warning: listening on {host}:{port} without authentication; the data folder is readable "
              "by anyone who can reach this port", file=sys.stderr)
    if uds is not None:
        sock = _bind_unix_socket(uds)
        print(f"menti: serving on unix socket {uds}", file=sys.stderr)
        try:
            uvicorn.run(app, fd=sock.fileno(), log_level="warning")
        finally:
            sock.close()
            try:
                os.unlink(uds)
            except OSError:
                pass
    else:
        shown = f"[{host}]" if ":" in host else host
        print(f"menti: serving on http://{shown}:{port}/", file=sys.stderr)
        uvicorn.run(app, host=host, port=port, log_level="warning")
