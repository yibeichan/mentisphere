# SPDX-License-Identifier: Apache-2.0
"""`menti snap` with a real headless Chromium on the synthetic demo dataset.

Needs the snap extra, Chromium, the pipeline package and a built frontend; skipped with the reason
when one is missing. With MENTI_SNAP_REQUIRE=1 (CI) a missing one is a failure.
MENTI_SNAP_FRONTEND names the built frontend (default: frontend/dist of the checkout).
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
import socket
import sys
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
    import playwright.async_api
    from mentisphere_pipeline.demo import build_demo
    from PIL import Image
except ImportError as exc:
    unavailable(f"not installed: {exc.name} (uv run --extra snap --with ../pipeline)")

import menti.snap as snap  # noqa: E402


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
    assert take(data, frontend, lateral, "demo:L_2", "--width", "800", "--height", "600") == 0
    assert take(data, frontend, medial, "demo:L_2", "--view", "medial", "--width", "800", "--height", "600") == 0
    assert take(data, frontend, mid, "demo:L_2", "--surface", "midthickness", "--width", "800", "--height", "600") == 0
    assert image(lateral).size == (800, 600)
    assert len({p.read_bytes() for p in (lateral, medial, mid)}) == 3


@pytest.mark.parametrize("args,message", [
    (["demo:R_8", "--hemi", "left"], "not on a drawn hemisphere"),
    (["demo:R_8", "--view", "medial"], "not on a drawn hemisphere"),
    (["--surface", "veryinflated"], "veryinflated surface"),
])
def test_what_cannot_be_shown_leaves_no_file(data, frontend, tmp_path, capsys, args, message):
    assert take(data, frontend, tmp_path / "a.png", *args) == 2
    assert message in capsys.readouterr().err
    assert os.listdir(tmp_path) == []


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


def test_browser_crash(data, frontend):
    async def crash(page):
        session = await page.context.new_cdp_session(page)
        asyncio.ensure_future(session.send("Page.crash")).add_done_callback(lambda f: f.exception())
        await asyncio.sleep(1)

    with pytest.raises(MentiError, match="crash"):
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
    with pytest.raises(MentiError, match="timed out after 3 s: the view was not drawn"):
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


def listening_tcp_ports() -> set[int]:
    """TCP ports on which this process or one of its descendants listens."""
    parents = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            parents[int(stat.parent.name)] = int(stat.read_text().rsplit(")", 1)[1].split()[1])
        except OSError:
            pass
    pids = {os.getpid()}
    while more := {p for p, parent in parents.items() if parent in pids} - pids:
        pids |= more
    inodes = set()
    for pid in pids:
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
                await page.evaluate(snap._FRAMES)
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
