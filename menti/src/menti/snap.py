# SPDX-License-Identifier: Apache-2.0
"""`menti snap`: render the view a `menti show` link opens to a PNG, headless.

No port or socket is opened. The page is loaded from an origin that does not exist, and its requests
are answered in this process by the `menti serve` application, with its path checks. Anything else
the page asks for is refused and fails the snapshot. What a web worker or WebRTC would send past
these handlers is stopped by the browser arguments, without failing the snapshot.

The picture is taken only when the page reports the requested view as drawn (the `#menti-scene`
element of the frontend). Every other outcome is a MentiError, and no file is written.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qsl, unquote, urlsplit

from .data import MentiError

# `.invalid` never resolves (RFC 2606).
HOST = "menti.invalid"
ORIGIN = f"http://{HOST}"

DEFAULT_WIDTH, DEFAULT_HEIGHT, DEFAULT_TIMEOUT = 1280, 800, 60.0
# Below the lower limits the side panel and the controls cover much of the brain.
WIDTH_RANGE, HEIGHT_RANGE, TIMEOUT_RANGE = (1024, 4096), (700, 4096), (1, 600)
CLOSE_SECONDS = 2.0

BROWSER_ARGS = (
    # No name or address resolves. This alone stops a WebSocket opened by a web worker.
    "--host-resolver-rules=MAP * ~NOTFOUND",
    # WebRTC would otherwise send UDP to any address.
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--no-proxy-server",
    # Software WebGL, so a node without a GPU draws the same picture.
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
)

INSTALL_PACKAGE = ("menti snap needs the snap extra: install 'menti[snap]' (in a checkout: "
                   "uv run --extra snap menti snap ...)")
INSTALL_BROWSER = ("Chromium is not installed: run `playwright install chromium` (in a checkout: "
                   "uv run --extra snap playwright install chromium); PLAYWRIGHT_BROWSERS_PATH sets where it goes")
INSTALL_LIBRARIES = ("Chromium is missing system libraries: run `playwright install-deps chromium` "
                     "(needs administrator rights)")

_SANDBOX_FAILURE = re.compile(r"no usable sandbox|sandboxing failed|without --no-sandbox|setuid sandbox", re.IGNORECASE)

# The readiness marker as it holds now. A view drawn at another size than the canvas container has at
# this moment is not on screen yet: the canvas learns of a layout change some time after it happens.
_READ = """() => { const m = document.getElementById('menti-scene')
  if (!m) return null
  let state = m.dataset.state
  const rect = document.querySelector('canvas')?.parentElement.getBoundingClientRect()
  if (state === 'ready' && m.dataset.size) {
    const [width, height] = JSON.parse(m.dataset.size)
    if (!rect || Math.abs(rect.width - width) >= 1 || Math.abs(rect.height - height) >= 1) state = 'loading'
  }
  return { state, problems: JSON.parse(m.dataset.problems), query: m.dataset.query,
    size: m.dataset.size ?? null, frame: m.dataset.frame ?? null,
    box: rect ? [rect.x, rect.y, rect.width, rect.height] : null } }"""
_SETTLED = f"() => {{ const scene = ({_READ})(); return !!scene && scene.state !== 'loading' }}"
_WEBGL = """() => { const c = document.createElement('canvas');
  return !!(c.getContext('webgl2') || c.getContext('webgl')) }"""


async def call_app(app: Any, method: str, url: str) -> tuple[int, dict[str, str], bytes]:
    """One request to the ASGI application, with the scope uvicorn would build for it."""
    parts = urlsplit(url)
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
             "scheme": "http", "path": unquote(parts.path), "raw_path": parts.path.encode(),
             "query_string": parts.query.encode(), "root_path": "",
             "headers": [(b"host", HOST.encode())], "client": ("127.0.0.1", 0), "server": (HOST, 80)}
    status, headers, chunks = 500, {}, []
    requested = False

    async def receive() -> dict[str, Any]:
        nonlocal requested
        if not requested:
            requested = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.Event().wait()  # the client never disconnects; the response cancels this
        raise AssertionError("unreachable")

    async def send(message: dict[str, Any]) -> None:
        nonlocal status, headers
        if message["type"] == "http.response.start":
            status = message["status"]
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in message["headers"]}
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    await app(scope, receive, send)
    return status, headers, b"".join(chunks)


class _Page:
    """What went wrong on a page, and which of its requests are still being answered."""

    def __init__(self, app: Any):
        self.app = app
        self.pending = 0
        self.idle = asyncio.Event()
        self.idle.set()
        self.failure: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    def fail(self, message: str) -> None:
        if not self.failure.done():
            self.failure.set_result(message)

    async def route(self, route: Any) -> None:
        request = route.request
        self.pending += 1
        self.idle.clear()
        try:
            parts = urlsplit(request.url)
            if (parts.scheme, parts.netloc) != ("http", HOST) or request.method not in ("GET", "HEAD"):
                self.fail(f"the page made a request that was refused: {request.method} {request.url[:200]}")
                await route.abort("blockedbyclient")
                return
            status, headers, body = await call_app(self.app, request.method, request.url)
            await route.fulfill(status=status, headers=headers, body=body)
        except Exception as exc:  # a page that is closing, or an unreadable data file
            self.fail(f"could not answer {request.url[:200]}: {type(exc).__name__}: {exc}")
        finally:
            self.pending -= 1
            if not self.pending:
                self.idle.set()

    async def web_socket(self, socket: Any) -> None:
        self.fail(f"the page opened a WebSocket, which was refused: {socket.url[:200]}")
        await socket.close()

    def console(self, message: Any) -> None:
        # three.js reports a shader or renderer failure here and goes on with a wrong picture.
        if message.type == "error" and message.text.startswith("THREE."):
            self.fail(f"the 3D renderer failed: {message.text[:300]}")


async def _drawn(page: Any, state: _Page) -> dict[str, Any]:
    """The marker once the page has settled: ready or error, with no request still open."""
    while True:
        await page.wait_for_function(_SETTLED, timeout=0)
        await state.idle.wait()
        marker = await page.evaluate(_READ)
        if not state.pending and marker and marker["state"] != "loading":
            return marker


def _check(marker: dict[str, Any] | None, query: str) -> None:
    if marker is None:
        raise MentiError("the page lost its readiness marker")
    if marker["state"] != "ready":
        raise MentiError("not captured: " + ("; ".join(marker["problems"]) or f"the view is {marker['state']}"))
    if parse_qsl(marker["query"]) != parse_qsl(query):
        raise MentiError(f"not captured: the page shows ?{marker['query']}, not ?{query}")


async def _launch(playwright: Any, args: list[str]) -> tuple[Any, bool]:
    """(browser, sandboxed). The sandbox is turned off only when Chromium cannot start with it."""
    try:
        return await playwright.chromium.launch(args=args, chromium_sandbox=True), True
    except Exception as exc:
        if not _SANDBOX_FAILURE.search(str(exc)):
            raise
    return await playwright.chromium.launch(args=args, chromium_sandbox=False), False


def _launch_error(exc: Exception) -> MentiError:
    text = str(exc)
    if "Executable doesn't exist" in text:
        return MentiError(INSTALL_BROWSER)
    if "missing dependencies" in text or "error while loading shared libraries" in text:
        return MentiError(INSTALL_LIBRARIES)
    return MentiError(f"Chromium did not start: {text[:600]}")


async def _open_page(browser: Any, state: _Page, width: int, height: int) -> Any:
    """A page whose requests are all answered or refused by `state`, which also hears its failures."""
    context = await browser.new_context(viewport={"width": width, "height": height},
                                        device_scale_factor=1, accept_downloads=False)
    await context.route("**/*", state.route)
    await context.route_web_socket("**/*", state.web_socket)
    page = await context.new_page()
    page.on("crash", lambda _: state.fail("the browser page crashed"))
    page.on("pageerror", lambda error: state.fail(f"the page raised an error: {str(error)[:300]}"))
    page.on("console", state.console)
    browser.on("disconnected", lambda _: state.fail("the browser stopped"))
    return page


async def capture(app: Any, query: str, *, width: int, height: int, timeout: float,
                  browser_args: tuple[str, ...] = (),
                  on_page: Callable[[Any], Awaitable[None]] | None = None) -> tuple[bytes, bool]:
    """(PNG bytes, sandboxed) of the app at `?query`. `browser_args` and `on_page` are for tests."""
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        raise MentiError(INSTALL_PACKAGE) from None

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    late = f"timed out after {timeout:g} s (raise --timeout if the machine or the data is slow)"
    # Browser calls still open when a capture ends. They are not cancelled: they fail when the browser
    # is gone, and are awaited then, so that no error is left unread.
    left: list[asyncio.Future[Any]] = []

    async def before_deadline(awaitable: Awaitable[Any], doing: str) -> Any:
        task = asyncio.ensure_future(awaitable)
        left.append(task)
        await asyncio.wait({task}, timeout=max(deadline - loop.time(), 0))
        if not task.done():
            raise MentiError(f"{late} while {doing}")
        return task.result()

    try:
        async with async_playwright() as playwright:
            try:
                browser, sandboxed = await before_deadline(
                    _launch(playwright, [*BROWSER_ARGS, *browser_args]), "starting Chromium")
            except MentiError:
                raise
            except Exception as exc:
                raise _launch_error(exc) from None
            page = None
            try:
                state = _Page(app)
                page = await before_deadline(_open_page(browser, state, width, height), "opening the page")

                retaken = False

                async def render() -> bytes:
                    nonlocal retaken
                    await page.goto(f"{ORIGIN}/?{query}", wait_until="load", timeout=0)
                    if not await page.evaluate(_WEBGL):
                        raise MentiError("WebGL is not available in the headless browser")
                    if on_page is not None:
                        await on_page(page)
                    # A picture is kept only if the drawn view and its canvas are the same before and
                    # after it: a layout change in between can mix the new layout with the old canvas.
                    while True:
                        before = await _drawn(page, state)
                        _check(before, query)
                        png = await page.screenshot(animations="disabled", caret="hide", timeout=0)
                        if await page.evaluate(_READ) == before:
                            return png
                        retaken = True

                work = asyncio.ensure_future(render())
                left.append(work)
                await asyncio.wait({work, state.failure}, timeout=max(deadline - loop.time(), 0),
                                   return_when=asyncio.FIRST_COMPLETED)
                # A recorded failure wins over a picture and over the error it caused in `render`.
                if state.failure.done():
                    raise MentiError(f"not captured: {state.failure.result()}")
                if not work.done():
                    why = "the view kept changing while the picture was taken" if retaken else await _why_late(page)
                    raise MentiError(f"{late}: {why}")
                try:
                    return work.result(), sandboxed
                except MentiError:
                    raise
                except Exception as exc:
                    raise MentiError(f"not captured: browser error: {str(exc)[:400]}") from None
            finally:
                closing = asyncio.ensure_future(_close(page, browser))
                left.append(closing)
                await asyncio.wait({closing}, timeout=CLOSE_SECONDS)
    finally:
        if left:
            _, stuck = await asyncio.wait(left, timeout=1)
            for task in stuck:
                task.cancel()
            await asyncio.gather(*left, return_exceptions=True)


async def _close(page: Any, browser: Any) -> None:
    """The page first: it stops drawing, and a large canvas closes much faster."""
    try:
        if page is not None:
            await page.close()
    finally:
        await browser.close()


async def _why_late(page: Any) -> str:
    try:
        reading = asyncio.ensure_future(page.evaluate(_READ))
        reading.add_done_callback(lambda task: task.cancelled() or task.exception())
        done, _ = await asyncio.wait({reading}, timeout=1)
        if not done:
            return "the browser did not answer"
        marker = reading.result()
    except Exception:
        return "the browser did not answer"
    if marker is None:
        return ("the page has no readiness marker; is the built frontend older than this menti? "
                "Run `npm run build` in frontend/")
    return "the view was not drawn"


def check_output(out: Path, force: bool) -> None:
    """Refuse an output path before any work is done."""
    if out.suffix.lower() != ".png":
        raise MentiError(f"the output file must end in .png: {out}")
    try:
        if not out.parent.is_dir():
            raise MentiError(f"the output folder does not exist: {out.parent}")
        try:
            os.lstat(out)  # also refuses a name that is too long
        except FileNotFoundError:
            pass
        else:
            if out.is_dir():
                raise MentiError(f"the output path is a folder: {out}")
            if not force:
                raise MentiError(f"{out} exists; pass --force to replace it")
        fd, probe = tempfile.mkstemp(prefix=".menti-snap-", suffix=".tmp", dir=out.parent)
        os.close(fd)
        os.unlink(probe)
    except OSError as exc:
        raise MentiError(f"cannot write {out}: {exc.strerror or exc}") from None


def write_output(out: Path, data: bytes, force: bool) -> None:
    """Write the whole file or nothing. Without `force` an existing file is never replaced."""
    try:
        fd, temp = tempfile.mkstemp(prefix=".menti-snap-", suffix=".tmp", dir=out.parent)
        try:
            with os.fdopen(fd, "wb") as fh:
                mask = os.umask(0o077)
                os.umask(mask)
                os.fchmod(fh.fileno(), 0o666 & ~mask)  # mkstemp makes 0600
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            if force:
                os.replace(temp, out)
            else:
                _move_new(temp, out)
        finally:
            if os.path.lexists(temp):
                os.unlink(temp)
    except FileExistsError:
        raise MentiError(f"{out} exists; pass --force to replace it") from None
    except OSError as exc:
        raise MentiError(f"cannot write {out}: {exc.strerror or exc}") from None


def _move_new(temp: str, out: Path) -> None:
    """Rename `temp` to `out`, failing if `out` exists."""
    try:
        os.link(temp, out)  # atomic, and refuses an existing name
    except FileExistsError:
        raise
    except OSError:  # a file system without hard links: check, then rename
        if os.path.lexists(out):
            raise FileExistsError from None
        os.replace(temp, out)


def snapshot(data_dir: Path, frontend_dir: Path, url: str, out: Path, *, width: int, height: int,
             timeout: float, force: bool) -> bool:
    """Write the PNG of the view `url` opens. Returns False when Chromium ran without its sandbox."""
    check_output(out, force)
    from .server import create_app

    app = create_app(data_dir, frontend_dir, frozenset({HOST}))
    png, sandboxed = asyncio.run(capture(app, urlsplit(url).query, width=width, height=height, timeout=timeout))
    if not sandboxed:
        print("menti: warning: Chromium cannot use its sandbox here; it ran without it", file=sys.stderr)
    write_output(out, png, force)
    return sandboxed
