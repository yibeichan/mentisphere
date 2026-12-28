# SPDX-License-Identifier: Apache-2.0
"""`menti snap` with a real headless Chromium on the synthetic demo dataset.

Needs the snap extra, Chromium, the pipeline package and a built frontend; skipped with the reason
when one is missing. With MENTI_SNAP_REQUIRE=1 (CI) a missing one is a failure.
MENTI_SNAP_FRONTEND names the built frontend (default: frontend/dist of the checkout).
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from menti.cli import main
from menti.data import MentiError
from menti.server import create_app, default_frontend_dir


def unavailable(reason: str) -> None:
    if os.environ.get("MENTI_SNAP_REQUIRE") == "1":
        pytest.fail(f"browser tests are required here: {reason}", pytrace=False)
    pytest.skip(reason, allow_module_level=True)


try:
    import numpy as np
    import playwright.async_api
    from mentisphere_pipeline.demo import build_demo
    from PIL import Image
except ImportError as exc:
    unavailable(f"not installed: {exc.name} (uv run --extra snap --with ../pipeline)")

import menti.snap as snap  # noqa: E402

# Resolves after two frames of the page.
FRAMES = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"


@pytest.fixture(scope="module")
def frontend() -> Path:
    folder = Path(os.environ.get("MENTI_SNAP_FRONTEND") or default_frontend_dir())
    if not (folder / "index.html").is_file():
        unavailable(f"no built frontend at {folder}")

    async def launch():
        async with playwright.async_api.async_playwright() as p:
            await (await snap._launch(p, list(snap.BROWSER_ARGS)))[0].close()

    try:
        asyncio.run(launch())
    except Exception as exc:
        unavailable(f"Chromium does not start: {str(exc)[:300]}")
    return folder


@pytest.fixture(scope="module")
def data(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("snap") / "data"
    build_demo(folder)
    return folder


def take(data: Path, frontend: Path, out: Path, *args: str) -> int:
    return main(["--data", str(data), "snap", "--frontend", str(frontend), "-o", str(out), *args])


def image(path: Path):
    return Image.open(path).convert("RGB")


def parcel_pixels(path: Path) -> dict[str, int]:
    """Pixels with the hue of two demo parcels of the right lateral view, in the middle of the canvas."""
    im = image(path)
    crop = im.crop((im.width // 6, im.height // 4, im.width // 2, 3 * im.height // 4))
    counts = {"lime": 0, "purple": 0}
    for r, g, b in zip(*[iter(crop.tobytes())] * 3):
        if g > 90 and g > r * 1.05 and r > b * 2:  # demo:R_8, #bcf60c
            counts["lime"] += 1
        elif b > 90 and r > g * 2 and b > r:  # demo:R_5, #911eb4
            counts["purple"] += 1
    return counts


RIGHT = ["--atlas", "demo", "--hemi", "right"]


def test_snapshot_shows_the_requested_parcel(data, frontend, tmp_path, capsys):
    plain, again, selected, other = (tmp_path / f"{n}.png" for n in ("plain", "again", "selected", "other"))
    assert take(data, frontend, plain, *RIGHT) == 0
    assert take(data, frontend, again, *RIGHT) == 0
    capsys.readouterr()
    assert take(data, frontend, selected, "demo:R_8", *RIGHT) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["state"]["ids"] == ["demo:R_8"] and (doc["width"], doc["height"]) == image(selected).size

    before, after = parcel_pixels(plain), parcel_pixels(selected)
    assert before["lime"] > 2000 and before["purple"] > 2000, before
    assert after["lime"] > 2000 and after["purple"] < 50, after  # the others are faded
    assert plain.read_bytes() == again.read_bytes()  # so a difference below comes from the view
    assert take(data, frontend, other, "--atlas", "demo", "--hemi", "left") == 0
    assert other.read_bytes() != plain.read_bytes()


def test_views_surfaces_and_sizes(data, frontend, tmp_path):
    lateral, medial, mid = (tmp_path / f"{n}.png" for n in ("lateral", "medial", "mid"))
    args = ["demo:L_2", "--hemi", "left", "--width", "1024", "--height", "700"]
    assert take(data, frontend, lateral, *args) == 0
    assert take(data, frontend, medial, *args, "--view", "medial") == 0
    assert take(data, frontend, mid, *args, "--surface", "midthickness") == 0
    assert image(lateral).size == (1024, 700)
    assert len({p.read_bytes() for p in (lateral, medial, mid)}) == 3


@pytest.mark.parametrize("args,message", [
    (["demo:R_8", "--hemi", "left"], "pass --hemi right"),
    (["demo:R_8", "--view", "medial"], "pass --hemi right"),
    (["demo:L_2"], "pass --hemi left"),  # behind the right hemisphere in the default view
    (["--surface", "veryinflated"], "veryinflated surface"),
    (["demo-sub:blob_2", "--hemi", "left"], "pass --hemi right"),
    (["demo-sub:blob_2", "--view", "medial"], "pass --hemi right"),
    (["demo-sub:blob_1", "demo-sub:blob_2", "--hemi", "left"], "--view superior"),
])
def test_what_cannot_be_shown_leaves_no_file(data, frontend, tmp_path, capsys, args, message):
    assert take(data, frontend, tmp_path / "a.png", *args) == 2
    assert message in capsys.readouterr().err
    assert os.listdir(tmp_path) == []


def blob_pixels(path: Path) -> dict[str, int]:
    """Pixels with the full color of the left (red) and right (green) demo blobs, in the middle of the canvas."""
    im = image(path)
    crop = im.crop((0, im.height // 8, im.width // 2, 3 * im.height // 4))
    counts = {"red": 0, "green": 0}
    for r, g, b in zip(*[iter(crop.tobytes())] * 3):
        if r - g > 70 and r - b > 40:
            counts["red"] += 1
        elif g - r > 50 and g - b > 40:
            counts["green"] += 1
    return counts


def test_regions_of_a_volume_atlas(data, frontend, tmp_path):
    plain, selected, lateral, middle = (tmp_path / f"{n}.png" for n in ("plain", "selected", "lateral", "middle"))
    assert take(data, frontend, plain, "--atlas", "demo-sub", "--view", "superior") == 0
    assert take(data, frontend, selected, "demo-sub:blob_1", "--view", "superior") == 0
    before, after = blob_pixels(plain), blob_pixels(selected)
    assert before["red"] > 200 and before["green"] > 200, before
    assert after["red"] > 200 and after["green"] < 20, after  # the others are faded
    # a selected region shows through what covers it, so a left region is in sight from the right
    assert take(data, frontend, lateral, "demo-sub:blob_1") == 0
    # blob_3 has no hemisphere and is drawn with either
    assert take(data, frontend, middle, "demo-sub:blob_3", "--hemi", "left") == 0


def test_a_missing_region_mesh_leaves_no_file(data, frontend, tmp_path, capsys):
    broken = tmp_path / "data"
    shutil.copytree(data, broken)
    (broken / "subcortex/demo-sub/blob_2.glb").unlink()
    assert take(broken, frontend, tmp_path / "a.png", "demo-sub:blob_1", "--view", "superior") == 2
    assert "the mesh of region demo-sub:blob_2 is not in the data folder" in capsys.readouterr().err
    assert not (tmp_path / "a.png").exists()


def test_broken_data_leaves_no_file(data, frontend, tmp_path, capsys):
    broken = tmp_path / "data"
    shutil.copytree(data, broken)
    (broken / "labels/demo/demo-surf/R.labels.bin").unlink()
    assert take(broken, frontend, tmp_path / "a.png") == 2
    assert "labels of atlas demo are not in the data folder" in capsys.readouterr().err
    assert not (tmp_path / "a.png").exists()


def capture(data: Path, frontend: Path, query: str, **kwargs) -> bytes:
    app = create_app(data, frontend, frozenset({snap.HOST}))
    options = {"width": 800, "height": 600, "timeout": 30, **kwargs}
    return asyncio.run(snap.capture(app, query, **options))[0]


@pytest.mark.parametrize("query,message", [
    ("v=1&colour=red", "unknown parameter ignored"),
    ("v=1&ids=demo:nosuch", "not a region of the drawn atlas"),
    ("v=1&atlas=nosuch", "not in this data folder"),
    ("v=1&view=sideways", "unknown view"),
    ("v=2", "newer URL version"),
    ("v=1&overlay=a.nii", "does not draw overlays"),
])
def test_a_link_notice_is_an_error(data, frontend, query, message):
    with pytest.raises(MentiError, match=message):
        capture(data, frontend, query)


def test_no_data_is_an_error(data, frontend, tmp_path):
    broken = tmp_path / "data"
    shutil.copytree(data, broken)

    async def remove(page):  # the folder is checked at start; it disappears before the page reads it
        (broken / "catalog.json").unlink()
        (broken / "build-manifest.json").unlink()
        await page.reload()

    with pytest.raises(MentiError, match="no data"):
        capture(broken, frontend, "v=1", on_page=remove)


def test_webgl_failure(data, frontend):
    with pytest.raises(MentiError, match="WebGL is not available"):
        capture(data, frontend, "v=1", browser_args=("--disable-3d-apis",))


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_browser_crash(data, frontend):
    # Killed, not crashed with the Page.crash command: on some systems (GitHub's runners) Chromium then
    # reports no crash for more than 30 seconds.
    async def crash(page):
        renderers = browser_processes(os.getpid(), kind=b"--type=renderer")
        assert renderers
        for pid in renderers:
            os.kill(pid, signal.SIGKILL)
        await asyncio.sleep(1)

    with pytest.raises(MentiError, match="the browser page crashed"):
        capture(data, frontend, "v=1", on_page=crash)


def page_with(tmp_path: Path, state: str | None = "ready", query: str = "v=1", script: str = "") -> Path:
    """A frontend that only writes the readiness marker, for the cases a working app never produces."""
    folder = tmp_path / "fake"
    folder.mkdir(exist_ok=True)
    marker = "" if state is None else (
        f'<div id="menti-scene" data-state="{state}" data-problems="[]" data-query="{query}"></div>')
    (folder / "index.html").write_text(f"<!doctype html><body>{marker}<script>{script}</script></body>")
    return folder


def test_the_marker_decides(data, frontend, tmp_path):
    assert capture(data, page_with(tmp_path), "v=1").startswith(b"\x89PNG")
    with pytest.raises(MentiError, match="the page shows"):
        capture(data, page_with(tmp_path, query="v=1&amp;view=medial"), "v=1")
    with pytest.raises(MentiError, match=r"timed out after 3 s \(raise --timeout.*\): the view was not drawn"):
        capture(data, page_with(tmp_path, state="loading"), "v=1", timeout=3)
    with pytest.raises(MentiError, match="no readiness marker"):
        capture(data, page_with(tmp_path, state=None), "v=1", timeout=3)


@pytest.mark.parametrize("script,message", [
    ("fetch('https://example.org/collect').catch(() => {})", "refused: GET https://example.org/collect"),
    ("fetch('http://127.0.0.1:9/x').catch(() => {})", "refused"),
    ("new Image().src = 'http://example.org/pixel.png'", "refused"),
    ("new WebSocket('ws://example.org/live')", "WebSocket"),
    ("fetch('/data/catalog.json', {method: 'POST'}).catch(() => {})", "refused: POST"),
    ("throw new Error('boom')", "boom"),
    ("console.error('THREE.WebGLProgram: Shader Error')", "3D renderer failed"),
])
def test_anything_unexpected_on_the_page_is_an_error(data, frontend, tmp_path, script, message):
    # The marker says ready, so only the check of the script can fail the capture.
    with pytest.raises(MentiError, match=message):
        capture(data, page_with(tmp_path, script=script), "v=1")


def process_tree(root: int) -> set[int]:
    parents = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            parents[int(stat.parent.name)] = int(stat.read_text().rsplit(")", 1)[1].split()[1])
        except OSError:
            pass
    pids = {root}
    while more := {p for p, parent in parents.items() if parent in pids} - pids:
        pids |= more
    return pids


def browser_processes(root: int, kind: bytes | None = None) -> list[int]:
    """The Chromium processes below `root` with the argument `kind`; without it, the main ones only."""
    found = []
    for pid in process_tree(root):
        try:
            command = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            continue
        if kind in command if kind else b"--remote-debugging-pipe" in command and b"--type=" not in command:
            found.append(pid)
    return found


def listening_tcp_ports() -> set[int]:
    """TCP ports on which this process or one of its descendants listens."""
    inodes = set()
    for pid in process_tree(os.getpid()):
        for fd in Path(f"/proc/{pid}/fd").glob("*"):
            try:
                inodes.add(os.readlink(fd).removeprefix("socket:[").rstrip("]"))
            except OSError:
                pass
    rows = [line.split() for name in ("tcp", "tcp6") for line in Path(f"/proc/net/{name}").read_text().splitlines()[1:]]
    return {int(r[1].rsplit(":", 1)[1], 16) for r in rows if r[3] == "0A" and r[9] in inodes}


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_nothing_listens_on_a_port(data, frontend):
    seen: list[set[int]] = []
    with socket.socket() as control:
        control.bind(("127.0.0.1", 0))
        control.listen()
        port = control.getsockname()[1]

        async def look(page):
            seen.append(listening_tcp_ports())

        capture(data, frontend, "v=1", on_page=look)
    assert seen == [{port}]  # the control is found, and nothing else


def test_missing_browser_says_what_to_install(data, frontend, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path / "none"))
    assert take(data, frontend, tmp_path / "a.png") == 2
    assert "playwright install chromium" in capsys.readouterr().err
    assert not (tmp_path / "a.png").exists()


def test_a_chromium_that_cannot_use_its_sandbox_runs_without_it(frontend):
    async def launch():
        async with playwright.async_api.async_playwright() as p:
            # Takes both sandbox mechanisms away, as on a system that restricts user namespaces.
            args = [*snap.BROWSER_ARGS, "--disable-namespace-sandbox", "--disable-setuid-sandbox"]
            browser, sandboxed = await snap._launch(p, args)
            await browser.close()
            return sandboxed

    assert asyncio.run(launch()) is False


def test_the_marker_is_loading_while_a_data_file_is_still_on_its_way(data, frontend):
    """The app's own marker, without the wait of `snap` for open requests."""
    app = create_app(data, frontend, frozenset({snap.HOST}))
    gates: dict[str, asyncio.Event] = {}
    seen: list[str] = []

    async def gated(scope, receive, send):
        if gate := gates.get(scope["path"]):
            await gate.wait()
        await app(scope, receive, send)

    async def hold_back(page):
        async def frames_then_state():
            for _ in range(30):
                await page.evaluate(FRAMES)
            seen.append((await page.evaluate(snap._READ))["state"])

        async def released(path, action):
            gates[path] = asyncio.Event()  # the file is not answered until released
            await action()
            await frames_then_state()
            gates.pop(path).set()
            await page.wait_for_function(snap._SETTLED)
            await frames_then_state()

        await released("/data/labels/demo/demo-surf/R.labels.bin", page.reload)  # the first scene
        button = page.get_by_role("button", name="Midthickness")
        await released("/data/surfaces/demo-surf/L.midthickness.glb", button.click)  # a newer one
        await page.get_by_role("button", name="Inflated").click()  # back to the view of the link

    asyncio.run(snap.capture(gated, "v=1", width=800, height=600, timeout=30, on_page=hold_back))
    assert seen == ["loading", "ready", "loading", "ready"]


async def script_done(page):
    """Wait for a fake page to set `window.done`, then give its packets time to arrive."""
    await page.wait_for_function("() => window.done === true")
    await asyncio.sleep(1)


def received(sock: socket.socket) -> bool:
    sock.setblocking(False)
    try:
        sock.accept() if sock.type == socket.SOCK_STREAM else sock.recvfrom(2048)
    except BlockingIOError:
        return False
    return True


@pytest.mark.parametrize("kind", ["script file", "blob"])
def test_a_worker_web_socket_reaches_nothing(data, frontend, tmp_path, kind):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        code = (f"const s = new WebSocket('ws://127.0.0.1:{listener.getsockname()[1]}/'); "
                "s.onopen = s.onclose = () => postMessage('over')")
        source = "'/worker.js'" if kind == "script file" else (
            f"URL.createObjectURL(new Blob([{json.dumps(code)}], {{type: 'text/javascript'}}))")
        folder = page_with(tmp_path, script=f"new Worker({source}).onmessage = () => {{ window.done = true }}")
        (folder / "worker.js").write_text(code)
        capture(data, folder, "v=1", on_page=script_done)
        assert not received(listener)


def test_web_rtc_reaches_nothing(data, frontend, tmp_path):
    with socket.socket(type=socket.SOCK_DGRAM) as udp, socket.socket() as tcp:
        udp.bind(("127.0.0.1", 0))
        tcp.bind(("127.0.0.1", 0))
        tcp.listen()
        servers = json.dumps([
            {"urls": f"stun:127.0.0.1:{udp.getsockname()[1]}"},
            {"urls": f"turn:127.0.0.1:{tcp.getsockname()[1]}?transport=tcp", "username": "u", "credential": "p"}])
        script = (f"const pc = new RTCPeerConnection({{iceServers: {servers}}}); pc.createDataChannel('x'); "
                  "pc.onicegatheringstatechange = () => { if (pc.iceGatheringState === 'complete') window.done = true }; "
                  "setTimeout(() => { window.done = true }, 5000); "
                  "pc.createOffer().then(offer => pc.setLocalDescription(offer))")
        capture(data, page_with(tmp_path, script=script), "v=1", on_page=script_done)
        assert not received(udp) and not received(tcp)


def test_the_picture_waits_for_requests_that_are_still_open(data, frontend, tmp_path):
    """The "Very inflated" button appears only when its HEAD requests are answered, after the scene."""
    full = tmp_path / "data"
    shutil.copytree(data, full)
    for file in (full / "surfaces/demo-surf").glob("*.inflated.*"):
        shutil.copy(file, file.with_name(file.name.replace("inflated", "veryinflated")))
    app = create_app(full, frontend, frozenset({snap.HOST}))

    async def slow_head(scope, receive, send):
        if scope["method"] == "HEAD":
            await asyncio.sleep(2)
        await app(scope, receive, send)

    options = {"width": 1280, "height": 800, "timeout": 30}
    quick = asyncio.run(snap.capture(app, "v=1", **options))[0]
    assert asyncio.run(snap.capture(slow_head, "v=1", **options))[0] == quick
    # The control: without the button the picture is another one.
    assert capture(data, frontend, "v=1", width=1280, height=800) != quick


def test_ready_comes_after_the_scene_was_drawn(data, frontend):
    seen: list[list[int]] = []
    record = """
      window.draws = 0; window.drawsAtReady = []
      for (const type of [WebGL2RenderingContext, WebGLRenderingContext]) {
        const draw = type.prototype.drawElements
        type.prototype.drawElements = function (...args) { window.draws++; return draw.apply(this, args) }
      }
      new MutationObserver(() => {
        if (document.getElementById('menti-scene')?.dataset.state === 'ready') window.drawsAtReady.push(window.draws)
      }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-state'] })
    """

    async def watch(page):
        await page.add_init_script(record)
        await page.reload()
        await page.wait_for_function("() => window.drawsAtReady.length > 0")
        seen.append(await page.evaluate("() => window.drawsAtReady"))

    capture(data, frontend, "v=1", on_page=watch)
    assert seen[0][0] >= 2, seen  # both hemispheres, at least once


def test_a_context_lost_after_the_scene_was_drawn_is_an_error(data, frontend):
    async def lose(page):
        await page.wait_for_function(snap._SETTLED)
        await page.evaluate("""() => { const c = document.querySelector('canvas')
          ;(c.getContext('webgl2') || c.getContext('webgl')).getExtension('WEBGL_lose_context').loseContext() }""")
        await page.wait_for_function("() => document.getElementById('menti-scene').dataset.state === 'error'",
                                     timeout=10_000)

    with pytest.raises(MentiError, match="WebGL context was lost"):
        capture(data, frontend, "v=1", on_page=lose)


def test_a_scene_without_triangles_is_an_error(data, frontend, tmp_path):
    from mentisphere_pipeline.buildio import write_glb

    empty = tmp_path / "data"
    shutil.copytree(data, empty)
    vertices = np.fromfile(empty / "surfaces/demo-surf/L.inflated.coords.bin", dtype="<f4").reshape(-1, 3)
    for hemi in "LR":
        write_glb(empty / f"surfaces/demo-surf/{hemi}.inflated.glb", vertices, np.zeros((0, 3), dtype=np.uint32))
    with pytest.raises(MentiError, match="nothing was drawn"):
        capture(empty, frontend, "v=1")


def test_a_view_that_changes_during_the_picture_is_not_kept(data, frontend):
    async def change_after_screenshot(page):
        screenshot = page.screenshot

        async def then_loading(**kwargs):
            png = await screenshot(**kwargs)
            await page.evaluate("() => { document.getElementById('menti-scene').dataset.state = 'loading' }")
            return png

        page.screenshot = then_loading

    with pytest.raises(MentiError, match="timed out"):
        capture(data, frontend, "v=1", timeout=5, on_page=change_after_screenshot)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_a_browser_that_is_killed(data, frontend):
    async def kill(page):
        for pid in browser_processes(os.getpid()):
            os.kill(pid, signal.SIGKILL)
        await asyncio.sleep(1)

    with pytest.raises(MentiError, match="the browser stopped|the browser page crashed"):
        capture(data, frontend, "v=1", on_page=kill)


def test_downloads_are_refused(data, frontend, tmp_path):
    async def download(page):
        async with page.expect_download() as event:
            await page.evaluate("""() => { const a = document.createElement('a'); a.href = 'data:text/plain,x'
              a.download = 'x.txt'; document.body.append(a); a.click() }""")
        with pytest.raises(playwright.async_api.Error):
            await (await event.value).path()

    capture(data, page_with(tmp_path), "v=1", on_page=download)


def command(data: Path, frontend: Path, out: Path, *args: str) -> list[str]:
    return [sys.executable, "-m", "menti.cli", "--data", str(data), "snap", "--frontend", str(frontend),
            "-o", str(out), *args]


def messages(stderr: str) -> list[str]:
    return [line for line in stderr.splitlines() if "cannot use its sandbox" not in line]


def test_a_large_picture_leaves_stderr_empty(data, frontend, tmp_path):
    run = subprocess.run(command(data, frontend, tmp_path / "a.png", "--width", "4096", "--height", "4096"),
                         capture_output=True, text=True, timeout=120)
    assert run.returncode == 0 and messages(run.stderr) == [], run.stderr


def test_the_timeout_is_kept_closely_and_prints_one_message(data, frontend, tmp_path):
    started = time.monotonic()
    run = subprocess.run(command(data, frontend, tmp_path / "a.png", "--width", "4096", "--height", "4096",
                                 "--timeout", "1"), capture_output=True, text=True, timeout=120)
    took = time.monotonic() - started
    assert run.returncode == 2 and len(messages(run.stderr)) == 1 and "--timeout" in run.stderr, run.stderr
    assert took < 8, took
    assert os.listdir(tmp_path) == []


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_ctrl_c_is_exit_2_without_a_traceback(data, frontend, tmp_path):
    out = tmp_path / "shots"
    out.mkdir()
    process = subprocess.Popen(command(data, page_with(tmp_path, state="loading"), out / "a.png"),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        deadline = time.monotonic() + 60
        while not browser_processes(process.pid):
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.1)
        time.sleep(2)  # let the page load; the marker never leaves "loading"
        os.killpg(process.pid, signal.SIGINT)
        _, stderr = process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
    assert process.returncode == 2, stderr
    assert "menti: error: interrupted" in stderr and "Traceback" not in stderr, stderr
    assert os.listdir(out) == []


# The canvas learns of every size after its first one late: 1.5 s later, or, while `window.held` is a
# list, not before the test runs what is in it.
LATE_RESIZE = """
  const Observer = window.ResizeObserver
  window.ResizeObserver = class extends Observer {
    constructor(callback) {
      let first = true
      super((...args) => {
        const tell = () => callback(...args)
        if (first) { first = false; tell() } else if (window.held) window.held.push(tell)
        else setTimeout(tell, 1500)
      })
    }
  }
"""
RELEASE = "() => { const held = window.held; window.held = null; held.forEach((tell) => tell()) }"
CANVAS_FILLS = """() => { const canvas = document.querySelector('canvas')
  const a = canvas.getBoundingClientRect(), b = canvas.parentElement.parentElement.getBoundingClientRect()
  return [a.width, a.height, b.width, b.height] }"""
ADD_BANNER = """const banner = document.createElement('div'); banner.style.height = '60px'
  document.querySelector('main').prepend(banner)"""


@pytest.mark.parametrize("change", ["while loading", "after the scene was drawn"])
def test_no_picture_before_the_canvas_has_the_size_of_its_container(data, frontend, change):
    sizes: list[list[float]] = []
    states: list[str] = []

    async def late(page):
        await page.add_init_script(LATE_RESIZE)
        await page.reload()  # the "Loading" banner disappears after the scene arrives
        if change == "after the scene was drawn":
            await page.wait_for_function(snap._SETTLED)
            # Read in the same task as the change: no frame and no event in between.
            changed = f"() => {{ window.held = []; {ADD_BANNER}; return ({snap._READ})() }}"
            states.append((await page.evaluate(changed))["state"])
            for _ in range(3):
                await page.evaluate(FRAMES)
            states.append(await page.evaluate("() => document.getElementById('menti-scene').dataset.state"))
            await page.evaluate(RELEASE)
        screenshot = page.screenshot

        async def measured(**kwargs):
            sizes.append(await page.evaluate(CANVAS_FILLS))
            return await screenshot(**kwargs)

        page.screenshot = measured

    capture(data, frontend, "v=1", width=1280, height=800, on_page=late)
    assert len(sizes) == 1 and sizes[0][:2] == sizes[0][2:], sizes
    assert states == ([] if change == "while loading" else ["loading", "loading"])


def test_a_layout_change_just_before_the_picture_takes_it_again(data, frontend):
    taken: list[bytes] = []

    async def change_first(page):
        await page.add_init_script(LATE_RESIZE)
        await page.reload()
        screenshot = page.screenshot

        async def changed_first(**kwargs):
            if not taken:
                await page.evaluate(f"() => {{ window.held = []; {ADD_BANNER} }}")
            taken.append(await screenshot(**kwargs))  # the first one: new layout, old canvas
            if len(taken) == 1:
                for _ in range(3):
                    await page.evaluate(FRAMES)
                await page.evaluate(RELEASE)
                await page.wait_for_function(snap._SETTLED)  # the canvas has caught up
            return taken[-1]

        page.screenshot = changed_first

    png = capture(data, frontend, "v=1", width=1280, height=800, on_page=change_first)
    assert len(taken) == 2 and png == taken[1] != taken[0]


def test_a_layout_that_never_settles_is_a_timeout(data, frontend):
    async def keep_changing(page):
        screenshot = page.screenshot

        async def changed_first(**kwargs):
            await page.evaluate("""() => { const old = document.getElementById('extra')
              if (old) return old.remove()
              const banner = document.createElement('div'); banner.id = 'extra'; banner.style.height = '60px'
              document.querySelector('main').prepend(banner) }""")
            return await screenshot(**kwargs)

        page.screenshot = changed_first

    with pytest.raises(MentiError, match="timed out after 15 s.*kept changing while the picture was taken"):
        capture(data, frontend, "v=1", timeout=15, on_page=keep_changing)


def test_ids_on_both_hemispheres_get_one_way_to_see_them(data, frontend, tmp_path, capsys):
    ids = ["demo:L_2", "demo:R_2"]
    assert take(data, frontend, tmp_path / "a.png", *ids) == 2
    assert "--view superior" in capsys.readouterr().err
    assert take(data, frontend, tmp_path / "a.png", *ids, "--view", "superior") == 0
