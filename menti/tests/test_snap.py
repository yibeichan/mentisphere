# SPDX-License-Identifier: Apache-2.0
"""`menti snap` without a browser: arguments, output file, request answering and refusals."""
from __future__ import annotations

import asyncio
import errno
import json
import os
import re
import sys
from pathlib import Path

import pytest

import menti.snap as snap
from menti.cli import main
from menti.data import MentiError
from menti.server import create_app

PNG = b"\x89PNG\r\n\x1a\nnot really"


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    folder = tmp_path / "dist"
    folder.mkdir()
    (folder / "index.html").write_text("<html>app</html>")
    return folder


@pytest.fixture
def shots(monkeypatch) -> list[str]:
    """Stands in for the browser; records the queries it was asked to render."""
    asked: list[str] = []

    async def capture(app, query, **kwargs):
        asked.append(query)
        return PNG, True

    monkeypatch.setattr(snap, "capture", capture)
    return asked


def run(demo: Path, dist: Path, out: Path, *extra: str) -> int:
    return main(["--data", str(demo), "snap", "--frontend", str(dist), "-o", str(out), *extra])


ARGS = ["demo:L_2", "demo:L_1", "--view", "medial", "--hemi", "left", "--surface", "midthickness",
        "--base-url", "https://example.org/app"]


def test_json_is_that_of_show_plus_path_and_size(demo, dist, shots, tmp_path, capsys):
    assert main(["--data", str(demo), "show", *ARGS]) == 0
    shown = json.loads(capsys.readouterr().out)
    out = tmp_path / "a.png"
    assert run(demo, dist, out, *ARGS, "--width", "1100", "--height", "750") == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc == {**shown, "path": str(out), "width": 1100, "height": 750, "sandboxed": True}
    assert shots == [shown["url"].split("?", 1)[1]]
    assert out.read_bytes() == PNG and os.listdir(tmp_path).count("a.png") == 1


def test_text_output_is_the_path(demo, dist, shots, tmp_path, capsys):
    out = tmp_path / "a.png"
    assert run(demo, dist, out, "--text") == 0
    assert capsys.readouterr().out == f"{out}\n"


@pytest.mark.parametrize("extra,message", [
    (["--overlay", "results/z.pscalar.nii"], "does not draw overlays"),
    (["demo:nosuch"], "unknown region id"),
    (["--atlas", "nosuch"], "unknown atlas"),
])
def test_bad_request_stops_before_the_browser(demo, dist, shots, tmp_path, capsys, extra, message):
    out = tmp_path / "a.png"
    assert run(demo, dist, out, *extra) == 2
    assert message in capsys.readouterr().err
    assert not out.exists() and shots == []


def test_existing_file_is_kept_unless_forced(demo, dist, shots, tmp_path, capsys):
    out = tmp_path / "a.png"
    out.write_bytes(b"keep")
    assert run(demo, dist, out) == 2
    assert "--force" in capsys.readouterr().err
    assert out.read_bytes() == b"keep" and shots == []
    assert run(demo, dist, out, "--force") == 0
    assert out.read_bytes() == PNG


@pytest.mark.parametrize("name,message", [("nosuch/a.png", "does not exist"), ("a.jpg", "must end in .png"),
                                          ("folder.png", "is a folder")])
def test_output_path_is_checked_first(demo, dist, shots, tmp_path, capsys, name, message):
    (tmp_path / "folder.png").mkdir()
    assert run(demo, dist, tmp_path / name, "--force") == 2
    assert message in capsys.readouterr().err
    assert shots == [] and not (tmp_path / "nosuch").exists()


@pytest.mark.parametrize("option,value", [("--width", "1023"), ("--width", "4097"), ("--height", "699"),
                                          ("--timeout", "0"), ("--timeout", "601"), ("--width", "1100.5")])
def test_size_and_timeout_limits(demo, dist, shots, tmp_path, option, value):
    with pytest.raises(SystemExit) as exc:
        run(demo, dist, tmp_path / "a.png", option, value)
    assert exc.value.code == 2 and shots == []


def test_failed_capture_leaves_nothing(demo, dist, tmp_path, monkeypatch, capsys):
    async def capture(app, query, **kwargs):
        raise MentiError("not captured: the browser page crashed")

    monkeypatch.setattr(snap, "capture", capture)
    before = sorted(os.listdir(tmp_path))
    assert run(demo, dist, tmp_path / "a.png") == 2
    assert "crashed" in json.loads(capsys.readouterr().out)["error"]
    assert sorted(os.listdir(tmp_path)) == before


@pytest.mark.parametrize("links", [True, False], ids=["hard links", "no hard links"])
def test_write_does_not_replace_a_file_made_meanwhile(tmp_path, monkeypatch, links):
    if not links:
        def refuse(*a, **kw):
            raise PermissionError(1, "not supported")
        monkeypatch.setattr(os, "link", refuse)
    out = tmp_path / "a.png"
    snap.write_output(out, PNG, force=False)
    assert out.read_bytes() == PNG
    with pytest.raises(MentiError, match="exists"):
        snap.write_output(out, b"other", force=False)
    assert out.read_bytes() == PNG and os.listdir(tmp_path) == ["a.png"]


def test_force_replaces_a_link_not_its_target(tmp_path):
    target = tmp_path / "target"
    target.write_bytes(b"keep")
    out = tmp_path / "a.png"
    out.symlink_to(target)
    snap.write_output(out, PNG, force=True)
    assert target.read_bytes() == b"keep" and not out.is_symlink() and out.read_bytes() == PNG


def test_without_playwright_snap_says_what_to_install_and_show_works(demo, dist, tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "playwright.async_api", None)
    assert run(demo, dist, tmp_path / "a.png") == 2
    assert "menti[snap]" in capsys.readouterr().err
    assert main(["--data", str(demo), "show", "demo:L_1"]) == 0


def test_requests_are_answered_by_the_server_with_its_path_checks(demo, dist):
    (demo / "secret.txt").write_text("secret")
    app = create_app(demo, dist, frozenset({snap.HOST}))

    def get(path):
        return asyncio.run(snap.call_app(app, "GET", snap.ORIGIN + path))

    status, headers, body = get("/data/catalog.json")
    assert status == 200 and body == (demo / "catalog.json").read_bytes()
    assert headers["content-type"] == "application/json"
    assert get("/?v=1")[2] == b"<html>app</html>"
    for path in ("/data/secret.txt", "/data/%2e%2e/secret.txt", "/data//catalog.json"):
        assert get(path)[0] == 404, path


class Route:
    def __init__(self, url: str, method: str = "GET"):
        self.request = type("Request", (), {"url": url, "method": method})()
        self.done: list = []

    async def abort(self, code):
        self.done.append("abort")

    async def fulfill(self, status, headers, body):
        self.done.append(status)


@pytest.mark.parametrize("url,method", [
    ("https://example.org/x.js", "GET"), ("http://127.0.0.1:8765/data/catalog.json", "GET"),
    ("https://menti.invalid/", "GET"), ("http://menti.invalid:81/", "GET"),
    ("http://menti.invalid@example.org/", "GET"), ("http://menti.invalid/data/catalog.json", "POST"),
])
def test_other_requests_are_refused_and_reported(demo, dist, url, method):
    async def go():
        state = snap._Page(create_app(demo, dist, frozenset({snap.HOST})))
        route = Route(url, method)
        await state.route(route)
        return route.done, state.failure.done() and state.failure.result(), state.pending

    done, failure, pending = asyncio.run(go())
    assert done == ["abort"] and "refused" in failure and pending == 0


def test_playwright_pin_matches_the_frontend():
    root = Path(__file__).resolve().parents[2]
    lock = json.loads((root / "package-lock.json").read_text())
    frontend = lock["packages"]["node_modules/@playwright/test"]["version"]
    pin = re.search(r'snap = \["playwright>=(\d+\.\d+),', (root / "menti/pyproject.toml").read_text())
    assert pin and frontend.startswith(pin.group(1) + ".")


def launcher(error: str | None):
    """A stand-in for Playwright whose sandboxed launch fails with `error`."""
    launches: list[bool] = []

    async def launch(args, chromium_sandbox):
        launches.append(chromium_sandbox)
        if chromium_sandbox and error:
            raise RuntimeError(error)
        return "browser"

    chromium = type("Chromium", (), {"launch": staticmethod(launch)})()
    return type("Playwright", (), {"chromium": chromium})(), launches


def test_the_sandbox_is_turned_off_only_when_chromium_needs_it():
    playwright, launches = launcher(None)
    assert asyncio.run(snap._launch(playwright, [])) == ("browser", True) and launches == [True]
    playwright, launches = launcher("FATAL: No usable sandbox! If this is a Debian system ...")
    assert asyncio.run(snap._launch(playwright, [])) == ("browser", False) and launches == [True, False]
    playwright, launches = launcher("Executable doesn't exist at /x/chrome")
    with pytest.raises(RuntimeError):
        asyncio.run(snap._launch(playwright, []))
    assert launches == [True]


@pytest.mark.parametrize("error,message", [
    ("Executable doesn't exist at /x/headless_shell", "playwright install chromium"),
    ("Host system is missing dependencies to run browsers.", "playwright install-deps"),
    ("chrome: error while loading shared libraries: libnss3.so", "playwright install-deps"),
    ("something else", "did not start: something else"),
])
def test_launch_errors_say_what_to_install(error, message):
    assert message in str(snap._launch_error(RuntimeError(error)))


@pytest.mark.parametrize("step", ["mkstemp", "fsync", "link"])
def test_a_full_disk_leaves_no_file(demo, dist, shots, tmp_path, monkeypatch, capsys, step):
    def full(*a, **kw):
        raise OSError(errno.EDQUOT, "Disk quota exceeded")

    out_dir = tmp_path / "shots"
    out_dir.mkdir()
    if step == "mkstemp":
        monkeypatch.setattr(snap.tempfile, "mkstemp", full)
    elif step == "fsync":  # the bytes are written but cannot be stored
        monkeypatch.setattr(os, "fsync", full)
    else:  # neither a hard link nor a rename can add the name
        monkeypatch.setattr(os, "link", full)
        monkeypatch.setattr(os, "replace", full)
    assert run(demo, dist, out_dir / "a.png") == 2
    assert "Disk quota exceeded" in capsys.readouterr().err
    assert os.listdir(out_dir) == []


@pytest.mark.parametrize("mask,mode", [(0o022, 0o644), (0o027, 0o640)])
def test_the_file_mode_follows_the_umask(tmp_path, mask, mode):
    old = os.umask(mask)
    try:
        snap.write_output(tmp_path / "a.png", PNG, force=False)
    finally:
        os.umask(old)
    assert (tmp_path / "a.png").stat().st_mode & 0o777 == mode


def test_a_too_long_name_and_an_unwritable_folder_are_reported_before_the_browser(demo, dist, shots, tmp_path, capsys):
    assert run(demo, dist, tmp_path / ("a" * 300 + ".png")) == 2
    assert "cannot write" in capsys.readouterr().err
    locked = tmp_path / "locked"
    locked.mkdir(mode=0o500)
    if os.access(locked, os.W_OK):
        pytest.skip("folder permissions do not stop this user")
    assert run(demo, dist, locked / "a.png") == 2
    assert "cannot write" in capsys.readouterr().err and shots == []


def test_interrupt_is_exit_2_with_a_message(demo, dist, tmp_path, monkeypatch, capsys):
    async def capture(app, query, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(snap, "capture", capture)
    assert run(demo, dist, tmp_path / "a.png") == 2
    assert "interrupted" in capsys.readouterr().err and not (tmp_path / "a.png").exists()
