# SPDX-License-Identifier: Apache-2.0
"""`menti serve`: path handling, content types, headers and real listeners."""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest

from conftest import build_demo
from menti.cli import main
from menti.data import MentiError
from menti.server import create_app, is_layout_path, serve

SECRET = b"SECRET-OUTSIDE-THE-DATA-ROOT"
LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
GLB = b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 8
NII = gzip.compress(b"fake nifti bytes")


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Path]:
    """Demo data folder with extra files, a fake dist, and files outside both."""
    data = build_demo(tmp_path / "data")
    (data / "surfaces/demo-surf/L.inflated.glb").write_bytes(GLB)
    (data / "subcortex/demo-sub").mkdir(parents=True)
    (data / "subcortex/demo-sub/V_2.glb").write_bytes(GLB)
    (data / "volumes/demo-sub/demo.nii.gz").write_bytes(NII)
    # Files that exist under the data root but are not layout paths.
    (data / "secret.txt").write_bytes(SECRET)
    (data / ".hidden.json").write_bytes(SECRET)
    (data / "surfaces/demo-surf/notes.txt").write_bytes(SECRET)
    (data / "labels/demo/extra.json").write_bytes(SECRET)
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside/secret.json").write_bytes(SECRET)
    (tmp_path / "outside/R.inflated.glb").write_bytes(SECRET)
    (tmp_path / "outside/labeldir").mkdir()
    (tmp_path / "outside/labeldir/table.json").write_bytes(SECRET)
    # Symlinks: out of the root, into the root, and a directory link.
    (data / "surfaces/demo-surf/R.inflated.glb").symlink_to(tmp_path / "outside/R.inflated.glb")
    (data / "surfaces/demo-surf/L.midthickness.glb").symlink_to(data / "surfaces/demo-surf/L.inflated.glb")
    (data / "labels/linked").symlink_to(tmp_path / "outside/labeldir")
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>")
    (dist / "assets/app.js").write_text("console.log(1)")
    (dist / "assets/app.css").write_text("body{}")
    (tmp_path / "dist-secret.txt").write_bytes(SECRET)
    (dist / "leak.txt").symlink_to(tmp_path / "dist-secret.txt")
    (dist / ".env").write_text("TOKEN=1")
    (dist / "assets/.hidden").write_text("x")
    (dist / "assets/app.js.map").write_text("{}")
    # Hard links to a file outside each folder: no symlink to refuse, only a link count above 1.
    os.link(tmp_path / "outside/secret.json", data / "surfaces/demo-surf/R.hard.glb")
    os.link(tmp_path / "dist-secret.txt", dist / "assets/hard.js")
    return {"data": data, "dist": dist, "root": tmp_path}


@pytest.fixture
def app(world):
    return create_app(world["data"], world["dist"], LOOPBACK)


def call(app, target: str, method: str = "GET", host: str | None = "127.0.0.1:8765",
         extra_headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    """Drive the ASGI app with a hand-built scope, decoding the path the way uvicorn does,
    so encoded forms reach the app without an HTTP client normalizing them first."""
    raw_path, _, query = target.partition("?")
    headers = [(b"host", host.encode())] if host is not None else []
    headers += [(k.lower().encode(), v.encode()) for k, v in (extra_headers or {}).items()]
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
             "scheme": "http", "path": unquote(raw_path), "raw_path": raw_path.encode(),
             "query_string": query.encode(), "root_path": "", "headers": headers,
             "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8765)}
    out: dict = {"status": None, "headers": {}, "body": b""}

    sent_request = False

    async def receive():
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.sleep(3600)  # a live client sends nothing more; the response task ends first

    async def send(message):
        if message["type"] == "http.response.start":
            out["status"] = message["status"]
            out["headers"] = {k.decode().lower(): v.decode() for k, v in message["headers"]}
        elif message["type"] == "http.response.body":
            out["body"] += message.get("body", b"")

    asyncio.run(app(scope, receive, send))
    return out["status"], out["headers"], out["body"]


# --- served files: a positive control for each type -----------------------------------------

SERVED = [
    ("/data/catalog.json", "application/json"),
    ("/data/build-manifest.json", "application/json"),
    ("/data/surfaces/demo-surf/L.inflated.glb", "model/gltf-binary"),
    ("/data/surfaces/demo-surf/L.midthickness.coords.bin", "application/octet-stream"),
    ("/data/labels/demo/demo-surf/L.labels.bin", "application/octet-stream"),
    ("/data/labels/demo/table.json", "application/json"),
    ("/data/volumes/demo-sub/demo.nii.gz", "application/gzip"),
    ("/data/subcortex/demo-sub/V_2.glb", "model/gltf-binary"),
]


@pytest.mark.parametrize("target,ctype", SERVED, ids=[s[0] for s in SERVED])
def test_layout_file_served_unchanged(app, world, target, ctype):
    status, headers, body = call(app, target)
    assert status == 200
    assert body == (world["data"] / target.removeprefix("/data/")).read_bytes() and body
    assert headers["content-type"] == ctype
    assert headers["x-content-type-options"] == "nosniff"
    assert not any(k.startswith("access-control-") for k in headers)


def test_head_returns_headers_without_body(app):
    status, headers, body = call(app, "/data/catalog.json", method="HEAD")
    assert status == 200 and body == b"" and headers["content-type"] == "application/json"


FRONTEND = [
    ("/", "text/html; charset=utf-8", b"<html>app</html>"),
    ("/index.html", "text/html; charset=utf-8", b"<html>app</html>"),
    ("/?v=1&atlas=demo&ids=demo:L_1", "text/html; charset=utf-8", b"<html>app</html>"),
    ("/some/unknown/route", "text/html; charset=utf-8", b"<html>app</html>"),
    ("/assets/app.js", "text/javascript; charset=utf-8", b"console.log(1)"),
    ("/assets/app.css", "text/css; charset=utf-8", b"body{}"),
]


@pytest.mark.parametrize("target,ctype,body", FRONTEND, ids=[f[0] for f in FRONTEND])
def test_frontend_served(app, target, ctype, body):
    status, headers, got = call(app, target)
    assert (status, got) == (200, body)
    assert headers["content-type"] == ctype and headers["x-content-type-options"] == "nosniff"


# --- rejected path forms ----------------------------------------------------------------

REJECTED_DATA = [
    # traversal, plain and encoded
    "/data/../secret.txt", "/data/%2e%2e/secret.txt", "/data/%2E%2E/secret.txt", "/data/.%2e/secret.txt",
    "/data/%2e%2e%2fsecret.txt", "/data/surfaces/../secret.txt",
    "/data/surfaces/%2e%2e/%2e%2e/outside/secret.json", "/data/surfaces/demo-surf/..%2fL.inflated.glb",
    "/data/surfaces/demo-surf/../demo-surf/L.inflated.glb", "/data/./catalog.json",
    "/data/catalog.json/..", "/data/..%5ccatalog.json",
    # backslashes
    "/data/surfaces\\demo-surf\\L.inflated.glb", "/data/surfaces%5Cdemo-surf%5CL.inflated.glb",
    "/data/..\\secret.txt", "/data/catalog.json\\",
    # absolute paths and empty segments
    "/data//etc/passwd", "/data/%2fetc/passwd", "/data//catalog.json",
    "/data/surfaces//demo-surf/L.inflated.glb",
    # NUL bytes
    "/data/catalog.json%00", "/data/catalog.json%00.glb", "/data/%00/catalog.json",
    # directories and listings
    "/data", "/data/", "/data/surfaces", "/data/surfaces/", "/data/surfaces/demo-surf",
    "/data/surfaces/demo-surf/", "/data/labels/demo/", "/data/volumes",
    # inside the data root, not a layout path
    "/data/secret.txt", "/data/.hidden.json", "/data/surfaces/demo-surf/notes.txt",
    "/data/labels/demo/extra.json", "/data/labels/demo/demo-surf/L.labels.bin.bak",
    "/data/surfaces/demo-surf/L.inflated.glb.txt", "/data/surfaces/demo-surf/X.inflated.glb",
    "/data/surfaces/demo-surf/L.inflated.coords.bin.gz",
    # case, trailing parts, wrong depth
    "/data/Catalog.json", "/data/catalog.json/", "/data/catalog.json/extra", "/data/catalog.JSON",
    "/data/surfaces/L.inflated.glb", "/data/labels/demo/demo-surf/extra/L.labels.bin",
    # symlinks: out of the root, inside the root, and a directory link
    "/data/surfaces/demo-surf/R.inflated.glb", "/data/surfaces/demo-surf/L.midthickness.glb",
    "/data/labels/linked/table.json",
    # missing layout files
    "/data/surfaces/demo-surf/R.veryinflated.glb", "/data/volumes/nosuch/demo.nii.gz",
    # unusual characters
    "/data/catalog.json%20", "/data/cat%0aalog.json", "/data/surfaces/demo-surf/L.inflated.glb;x",
    "/data/%e2%80%ae/catalog.json", "/data/" + "a" * 600,
    # control characters, encoded and raw (Starlette's route regex alone would strip a trailing newline)
    "/data/catalog.json%0A", "/data/catalog.json%0a%0a", "/data/catalog.json%0D", "/data/catalog.json%09",
    "/data/catalog.json%7F", "/data/cat%09alog.json", "/data/catalog.json\n", "/data/catalog.json\r\n",
    "/data/surfaces/demo-surf/L.inflated.glb%0A", "/data/labels/demo/table.json%0A",
    # hard link to a file outside the folder
    "/data/surfaces/demo-surf/R.hard.glb",
]


@pytest.mark.parametrize("target", REJECTED_DATA)
def test_rejected_data_path(app, target):
    status, headers, body = call(app, target)
    assert status == 404, (status, body[:60])
    assert SECRET not in body
    assert headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
def test_only_get_and_head(app, method):
    status, headers, _ = call(app, "/data/catalog.json", method=method)
    assert status == 405
    assert not any(k.startswith("access-control-") for k in headers)


REJECTED_FRONTEND = [
    "/../dist-secret.txt", "/%2e%2e/dist-secret.txt", "/assets/../../dist-secret.txt",
    "/assets/%2e%2e/%2e%2e/dist-secret.txt", "/assets/..%2f..%2fdist-secret.txt",
    "/assets\\..\\..\\dist-secret.txt", "/assets/app.js%00", "/leak.txt",  # symlink out of dist
    "/assets/missing.js", "/missing.png",
    "/api/regions", "/api/", "/api",
    "/.env", "/assets/.hidden", "/.git/config", "/assets/app.js.map", "/assets/app.js%0A", "/%0A", "/%09",
    "/assets/hard.js",  # hard link to a file outside dist
]


@pytest.mark.parametrize("target", REJECTED_FRONTEND)
def test_rejected_frontend_path(app, target):
    status, _, body = call(app, target)
    assert status == 404, (status, body[:60])
    assert SECRET not in body


def test_no_file_outside_layout_is_ever_served(app, world):
    """Every file in the data folder: served exactly when it is a regular layout file."""
    data = world["data"]
    for p in sorted(data.rglob("*")):
        rel = p.relative_to(data).as_posix()
        status, _, body = call(app, f"/data/{rel}")
        expect = p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1 and not any(
            q.is_symlink() for q in p.parents if data in q.parents) and is_layout_path(rel)
        assert (status == 200) == expect, rel
        if status == 200:
            assert body == p.read_bytes()


# --- headers --------------------------------------------------------------------------------

def test_no_cors_even_with_origin_header(app):
    for target in ("/data/catalog.json", "/", "/data/secret.txt"):
        _, headers, _ = call(app, target, extra_headers={"Origin": "http://evil.example"})
        assert not any(k.startswith("access-control-") for k in headers)
    status, headers, _ = call(app, "/data/catalog.json", method="OPTIONS",
                              extra_headers={"Origin": "http://evil.example",
                                             "Access-Control-Request-Method": "GET"})
    assert status == 405 and not any(k.startswith("access-control-") for k in headers)


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.1:8765", "localhost:8765", "LOCALHOST", "[::1]:8765"])
def test_loopback_hosts_accepted(app, host):
    assert call(app, "/data/catalog.json", host=host)[0] == 200


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8765", "127.0.0.1.evil.example", "0.0.0.0:8765",
                                  "testserver", "", None, "localhost@evil.example", "[::2]:80",
                                  "localhost:80@evil.com", "[::1]evil", " localhost", "localhost ", "localhost:",
                                  "localhost:123456", "127.0.0.1:80x", "localhost:80:80", "[::1", "::1"])
def test_foreign_hosts_refused(app, host):
    status, headers, body = call(app, "/data/catalog.json", host=host)
    assert status == 421 and b"{" not in body
    assert headers["x-content-type-options"] == "nosniff"


def test_host_check_off_for_remote(world):
    remote = create_app(world["data"], world["dist"], None)
    assert call(remote, "/data/catalog.json", host="lab.example:8765")[0] == 200


# --- refusing to start ----------------------------------------------------------------------

def test_incomplete_data_folder_refused(world):
    m = json.loads((world["data"] / "build-manifest.json").read_text())
    m["complete"] = False
    (world["data"] / "build-manifest.json").write_text(json.dumps(m))
    with pytest.raises(MentiError, match="unfinished build"):
        create_app(world["data"], world["dist"])


@pytest.mark.parametrize("victim", ["build-manifest.json", "catalog.json"])
def test_missing_or_invalid_data_files_refused(world, victim):
    (world["data"] / victim).write_text("{not json")
    with pytest.raises(MentiError):
        create_app(world["data"], world["dist"])
    (world["data"] / victim).unlink()
    with pytest.raises(MentiError, match="missing file"):
        create_app(world["data"], world["dist"])


def test_layout_version_mismatch_refused(world):
    m = json.loads((world["data"] / "build-manifest.json").read_text())
    m["layout_version"] = 9
    (world["data"] / "build-manifest.json").write_text(json.dumps(m))
    with pytest.raises(MentiError, match="layout_version"):
        create_app(world["data"], world["dist"])


def test_frontend_without_index_refused(world, tmp_path):
    empty = tmp_path / "empty-dist"
    empty.mkdir()
    with pytest.raises(MentiError, match="no built frontend"):
        create_app(world["data"], empty)
    with pytest.raises(MentiError, match="no built frontend"):
        create_app(world["data"], tmp_path / "nosuch")


@pytest.mark.parametrize("host", ["0.0.0.0", "192.0.2.1", "example.org", "::", ""])
def test_non_loopback_host_refused(world, host):
    with pytest.raises(MentiError, match="--allow-remote"):
        serve(world["data"], world["dist"], host=host, port=1)


def test_cli_refuses_remote_host_and_incomplete_folder(world, capsys):
    base = ["--data", str(world["data"]), "serve", "--frontend", str(world["dist"])]
    assert main([*base, "--host", "0.0.0.0"]) == 2
    assert "--allow-remote" in capsys.readouterr().err
    m = json.loads((world["data"] / "build-manifest.json").read_text())
    m["complete"] = False
    (world["data"] / "build-manifest.json").write_text(json.dumps(m))
    assert main(base) == 2
    assert "unfinished build" in capsys.readouterr().err


def _fake_run(seen):
    """Stands in for uvicorn.run: records the app, the options and the address of the bound socket."""
    def run(app, **kw):
        seen.update(app=app, kw=kw)
        with socket.socket(fileno=os.dup(kw["fd"])) as s:
            seen["addr"] = s.getsockname()
    return run


def test_allow_remote_warns_and_drops_host_check(world, monkeypatch, capsys):
    import uvicorn
    seen = {}
    monkeypatch.setattr(uvicorn, "run", _fake_run(seen))
    port = _free_port()
    serve(world["data"], world["dist"], host="0.0.0.0", port=port, allow_remote=True)
    assert "without authentication" in capsys.readouterr().err
    assert seen["addr"] == ("0.0.0.0", port)
    assert call(seen["app"], "/data/catalog.json", host="lab.example")[0] == 200


def test_default_binds_loopback(world, monkeypatch, capsys):
    import uvicorn
    from menti.cli import build_parser
    defaults = build_parser().parse_args(["serve"])
    assert (defaults.host, defaults.port) == ("127.0.0.1", 8765)
    seen = {}
    monkeypatch.setattr(uvicorn, "run", _fake_run(seen))
    port = _free_port()
    assert main(["--data", str(world["data"]), "serve", "--frontend", str(world["dist"]),
                 "--port", str(port)]) == 0
    assert seen["addr"] == ("127.0.0.1", port)
    assert "warning" not in capsys.readouterr().err
    assert call(seen["app"], "/data/catalog.json", host="lab.example")[0] == 421


def test_server_limits_are_set(world, monkeypatch):
    import uvicorn
    from menti.server import KEEP_ALIVE_SECONDS, MAX_CONNECTIONS, MAX_HEADER_BYTES
    seen = {}
    monkeypatch.setattr(uvicorn, "run", _fake_run(seen))
    serve(world["data"], world["dist"], port=_free_port())
    kw = seen["kw"]
    assert kw["timeout_keep_alive"] == KEEP_ALIVE_SECONDS <= 10
    assert kw["h11_max_incomplete_event_size"] == MAX_HEADER_BYTES <= 65536
    assert kw["limit_concurrency"] == MAX_CONNECTIONS and kw["http"].__name__ == "Protocol"


def test_uds_path_that_is_a_file_refused(world, tmp_path):
    f = tmp_path / "not-a-socket"
    f.write_text("x")
    with pytest.raises(MentiError, match="not a socket"):
        serve(world["data"], world["dist"], uds=str(f))


# --- real listeners -------------------------------------------------------------------------

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(world, *extra: str) -> subprocess.Popen:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.Popen(
        [sys.executable, "-m", "menti.cli", "--data", str(world["data"]), "serve",
         "--frontend", str(world["dist"]), *extra],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)


def _stop(proc: subprocess.Popen) -> str:
    proc.terminate()
    try:
        _, err = proc.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        _, err = proc.communicate()
    return err.decode()


def _wait(get, proc: subprocess.Popen):
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            raise AssertionError(f"server exited early: {proc.stderr.read().decode()}")
        try:
            return get()
        except (httpx.TransportError, OSError):
            time.sleep(0.1)
    raise AssertionError("server did not come up")


def _raw_get(port: int, target: str) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
        s.sendall(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode())
        chunks = []
        while chunk := s.recv(65536):
            chunks.append(chunk)
    return b"".join(chunks)


def test_real_tcp_server(world):
    port = _free_port()
    proc = _start(world, "--port", str(port))
    try:
        url = f"http://127.0.0.1:{port}"
        r = _wait(lambda: httpx.get(f"{url}/data/catalog.json"), proc)
        assert r.status_code == 200 and r.headers["content-type"] == "application/json"
        assert r.content == (world["data"] / "catalog.json").read_bytes()
        assert r.headers["x-content-type-options"] == "nosniff"
        glb = httpx.get(f"{url}/data/surfaces/demo-surf/L.inflated.glb")
        assert glb.headers["content-type"] == "model/gltf-binary" and glb.content == GLB
        assert httpx.get(f"{url}/?v=1&atlas=demo").text == "<html>app</html>"
        # Raw requests, so the client does not normalize the path first.
        for target in ("/data/%2e%2e/secret.txt", "/data/../secret.txt", "/data/surfaces/%2E%2E/catalog.json",
                       "/data/catalog.json%00", "/data/surfaces\\demo-surf\\L.inflated.glb",
                       "/data/secret.txt", "/data/surfaces/demo-surf/", "/%2e%2e/dist-secret.txt"):
            reply = _raw_get(port, target)
            assert reply.startswith(b"HTTP/1.1 404") or reply.startswith(b"HTTP/1.1 400"), (target, reply[:80])
            assert SECRET not in reply
        # A rebinding page carries its own Host header.
        bad = httpx.get(f"{url}/data/catalog.json", headers={"Host": "evil.example"})
        assert bad.status_code == 421
    finally:
        err = _stop(proc)
    assert "Traceback" not in err


def test_real_unix_socket_server(world):
    sock_dir = tempfile.mkdtemp(prefix="menti-uds-")  # short path: UDS paths are limited to ~100 bytes
    sock = os.path.join(sock_dir, "s.sock")
    proc = _start(world, "--uds", sock)
    try:
        def get():
            with httpx.Client(transport=httpx.HTTPTransport(uds=sock), base_url="http://localhost") as c:
                return c.get("/data/labels/demo/demo-surf/L.labels.bin")
        r = _wait(get, proc)
        assert r.status_code == 200
        assert r.content == (world["data"] / "labels/demo/demo-surf/L.labels.bin").read_bytes()
        assert r.headers["content-type"] == "application/octet-stream"
        assert stat.S_IMODE(os.stat(sock).st_mode) == 0o600
        with httpx.Client(transport=httpx.HTTPTransport(uds=sock), base_url="http://localhost") as c:
            assert c.get("/data/secret.txt").status_code == 404
    finally:
        _stop(proc)
        shutil.rmtree(sock_dir, ignore_errors=True)


def test_demo_built_by_the_pipeline_is_served(tmp_path):
    """If the pipeline package is importable, serve its real demo build; else skip."""
    demo_mod = pytest.importorskip("mentisphere_pipeline.demo")
    out = tmp_path / "demo"
    demo_mod.build_demo(out)
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html></html>")
    app = create_app(out, dist, LOOPBACK)
    for rel in demo_mod.expected_files():
        status, _, body = call(app, f"/data/{rel}")
        assert status == 200 and body == (out / rel).read_bytes(), rel


def test_unix_socket_stale_replaced_live_refused():
    from menti.server import _bind_unix_socket
    d = tempfile.mkdtemp(prefix="menti-uds-")
    path = os.path.join(d, "s.sock")
    try:
        first = _bind_unix_socket(path)
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        with pytest.raises(MentiError, match="in use"):
            _bind_unix_socket(path)
        first.close()  # the file stays behind, as after a crash
        second = _bind_unix_socket(path)
        second.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)


# --- review round 1 ---------------------------------------------------------------------------

def test_open_regular_serves_the_file_that_was_opened(world):
    """The fd stays on the checked file when the path is replaced afterwards (no reopen by path)."""
    from menti.server import open_regular
    fd, st = open_regular(world["data"], "catalog.json")
    try:
        path = world["data"] / "catalog.json"
        path.unlink()
        path.symlink_to(world["root"] / "outside/secret.json")
        assert SECRET not in os.read(fd, 1 << 20)
    finally:
        os.close(fd)


def test_open_regular_refuses_fifo_without_blocking(world):
    from menti.server import open_regular
    os.mkfifo(world["data"] / "pipe")
    assert open_regular(world["data"], "pipe") is None
    assert open_regular(world["data"], "../outside/secret.json") is None
    assert open_regular(world["data"], "surfaces/demo-surf/R.hard.glb") is None


def test_large_file_streams_in_chunks_and_head_has_length(app, world):
    big = os.urandom(300_000)
    (world["data"] / "subcortex/demo-sub/V_7.glb").write_bytes(big)
    status, headers, body = call(app, "/data/subcortex/demo-sub/V_7.glb")
    assert status == 200 and body == big and headers["content-length"] == str(len(big))
    status, headers, body = call(app, "/data/subcortex/demo-sub/V_7.glb", method="HEAD")
    assert body == b"" and headers["content-length"] == str(len(big))


def test_port_in_use_exits_2_with_error_message(world):
    """Run as a subprocess: the exit code is what a caller sees (uvicorn itself exits 1 or 3)."""
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        for flags in ([], ["--text"]):
            proc = _start(world, "--port", str(port), *flags)
            out, err = proc.communicate(timeout=60)
            assert proc.returncode == 2, (out, err)
            assert b"menti: error: port" in err and b"is already in use" in err
            assert b"serving on" not in err  # nothing is announced before the bind succeeds
            if flags:
                assert out == b""
            else:
                assert "already in use" in json.loads(out)["error"]


@pytest.mark.parametrize("port", ["0", "65536", "99999", "-1", "abc", ""])
def test_bad_port_refused(world, port, capsys, monkeypatch):
    import uvicorn
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: pytest.fail("server started on a bad port"))
    with pytest.raises(SystemExit) as exc:
        main(["--data", str(world["data"]), "serve", "--frontend", str(world["dist"]), "--port", port])
    assert exc.value.code == 2
    with pytest.raises(MentiError, match="port"):
        serve(world["data"], world["dist"], port=0)


def test_ipv6_host_with_brackets(world, monkeypatch, capsys):
    import uvicorn
    try:
        with socket.socket(socket.AF_INET6) as probe:
            probe.bind(("::1", 0))
    except OSError:
        pytest.skip("no IPv6 loopback")
    seen = {}
    monkeypatch.setattr(uvicorn, "run", _fake_run(seen))
    port = _free_port()
    assert main(["--data", str(world["data"]), "serve", "--frontend", str(world["dist"]), "--host", "[::1]",
                 "--port", str(port)]) == 0
    assert seen["addr"][:2] == ("::1", port)
    assert f"serving on http://[::1]:{port}/" in capsys.readouterr().err


def test_unlink_only_our_socket():
    from menti.server import _bind_unix_socket, socket_identity, unlink_if_ours
    d = tempfile.mkdtemp(prefix="menti-uds-")
    path = os.path.join(d, "s.sock")
    try:
        sock = _bind_unix_socket(path)
        ident = socket_identity(path)
        assert unlink_if_ours(path, ident) and not os.path.lexists(path)
        sock.close()
        # replaced by a regular file, and by another socket: both are left alone
        Path(path).write_text("not ours")
        assert not unlink_if_ours(path, ident) and Path(path).read_text() == "not ours"
        os.unlink(path)
        other = _bind_unix_socket(path)
        assert not unlink_if_ours(path, (ident[0], ident[1] + 1)) and os.path.lexists(path)
        other.close()
        assert not unlink_if_ours(os.path.join(d, "missing"), ident)
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.mark.parametrize("sig_name", ["SIGTERM", "SIGINT"])
def test_unix_socket_removed_on_signal(world, sig_name):
    import signal
    sock_dir = tempfile.mkdtemp(prefix="menti-uds-")
    sock = os.path.join(sock_dir, "s.sock")
    proc = _start(world, "--uds", sock)
    try:
        def get():
            with httpx.Client(transport=httpx.HTTPTransport(uds=sock), base_url="http://localhost") as c:
                return c.get("/data/catalog.json")
        assert _wait(get, proc).status_code == 200
        proc.send_signal(getattr(signal, sig_name))
        proc.wait(timeout=20)
        assert not os.path.lexists(sock), "socket file left behind"
        assert proc.returncode == 0
    finally:
        if proc.poll() is None:
            _stop(proc)
        shutil.rmtree(sock_dir, ignore_errors=True)


def test_permission_denied_is_not_reported_as_in_use(world):
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 1))
            pytest.skip("privileged ports are bindable here")
        except PermissionError:
            pass
        except OSError:
            pytest.skip("port 1 unavailable for another reason")
    proc = _start(world, "--port", "1")
    out, err = proc.communicate(timeout=60)
    assert proc.returncode == 2 and b"permission denied" in err and b"already in use" not in err


def test_failed_bind_announces_nothing(world, capsys):
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        with pytest.raises(MentiError, match="already in use"):
            serve(world["data"], world["dist"], port=busy.getsockname()[1])
    assert "serving on" not in capsys.readouterr().err


# --- review round 2 ---------------------------------------------------------------------------

def test_oversized_headers_refused_with_431(app):
    status, headers, _ = call(app, "/data/catalog.json", extra_headers={"X-Big": "a" * 20000})
    assert status == 431 and headers["x-content-type-options"] == "nosniff"
    many = {f"X-{i}": "v" * 100 for i in range(200)}
    assert call(app, "/data/catalog.json", extra_headers=many)[0] == 431
    assert call(app, "/data/catalog.json", extra_headers={"X-Ok": "a" * 2000})[0] == 200


@pytest.fixture
def threaded_server(world, monkeypatch):
    """The real protocol class and limits, in-process, so a timeout can be shortened for the test."""
    import threading

    import uvicorn

    import menti.server as srv
    monkeypatch.setattr(srv, "REQUEST_TIMEOUT_SECONDS", 1)
    port = _free_port()
    config = uvicorn.Config(srv.create_app(world["data"], world["dist"], LOOPBACK), host="127.0.0.1", port=port,
                            http=srv.request_protocol(), log_level="warning",
                            h11_max_incomplete_event_size=srv.MAX_HEADER_BYTES,
                            limit_concurrency=srv.MAX_CONNECTIONS)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started
    yield port
    server.should_exit = True
    thread.join(timeout=20)


def _closed_within(sock: socket.socket, seconds: float) -> bool:
    sock.settimeout(seconds)
    try:
        return sock.recv(100) == b""
    except socket.timeout:
        return False
    except ConnectionError:
        return True


def test_half_sent_request_is_dropped(threaded_server):
    port = threaded_server
    with socket.create_connection(("127.0.0.1", port)) as c:
        c.sendall(b"GET /data/catalog.json HTTP/1.1\r\nHost: 127.0.0.1\r\n")
        assert _closed_within(c, 6), "server kept a half-sent request open"


def test_dribbled_request_is_dropped_at_the_deadline(threaded_server):
    port = threaded_server
    start = time.time()
    with socket.create_connection(("127.0.0.1", port)) as c:
        c.sendall(b"GET /data/catalog.json HTTP/1.1\r\nHost: 127.0.0.1\r\n")
        closed = False
        while time.time() - start < 6 and not closed:
            try:
                c.sendall(b"X: 1\r\n")
            except OSError:
                closed = True
                break
            closed = _closed_within(c, 0.2)
        assert closed and time.time() - start < 5, "a client sending a byte at a time kept the connection open"


def test_complete_requests_and_keep_alive_still_work(threaded_server):
    port = threaded_server
    with httpx.Client(base_url=f"http://127.0.0.1:{port}") as c:
        assert c.get("/data/catalog.json").status_code == 200
        time.sleep(0.3)
        assert c.get("/data/catalog.json").status_code == 200  # same connection, within the deadline
        assert c.get("/data/catalog.json", headers={"X-Big": "a" * 20000}).status_code == 431


def test_stops_reading_when_the_client_disconnects(world):
    from menti.server import FdResponse, open_regular
    path = world["data"] / "subcortex/demo-sub/V_7.glb"
    path.write_bytes(b"x" * 8_000_000)
    fd, st = open_regular(world["data"], "subcortex/demo-sub/V_7.glb")
    sent = {"bytes": 0}
    messages = iter([{"type": "http.request", "body": b"", "more_body": False}])

    async def receive():
        try:
            return next(messages)
        except StopIteration:
            await asyncio.sleep(0.02)
            return {"type": "http.disconnect"}

    async def send(message):
        sent["bytes"] += len(message.get("body", b""))
        await asyncio.sleep(0.005)

    asyncio.run(FdResponse(fd, st.st_size, "model/gltf-binary", False)({"type": "http"}, receive, send))
    assert 0 < sent["bytes"] < 8_000_000
    with pytest.raises(OSError):
        os.fstat(fd)  # closed


def test_etag_and_last_modified_allow_revalidation(app, world):
    status, headers, body = call(app, "/data/catalog.json")
    etag, modified = headers["etag"], headers["last-modified"]
    assert status == 200 and etag.startswith('W/"') and modified.endswith("GMT")
    status, headers, body = call(app, "/data/catalog.json", extra_headers={"If-None-Match": etag})
    assert (status, body) == (304, b"") and headers["etag"] == etag
    assert call(app, "/data/catalog.json", extra_headers={"If-None-Match": f'"x", {etag}'})[0] == 304
    assert call(app, "/data/catalog.json", extra_headers={"If-None-Match": '"other"'})[0] == 200
    assert call(app, "/data/catalog.json", extra_headers={"If-Modified-Since": modified})[0] == 304
    assert call(app, "/data/catalog.json", extra_headers={"If-Modified-Since": "Mon, 01 Jan 2001 00:00:00 GMT"})[0] == 200
    assert call(app, "/data/catalog.json", extra_headers={"If-Modified-Since": "garbage"})[0] == 200
    # If-None-Match wins over If-Modified-Since
    assert call(app, "/data/catalog.json", extra_headers={"If-None-Match": '"other"', "If-Modified-Since": modified})[0] == 200
    # a changed file gets a new validator and a full response
    path = world["data"] / "catalog.json"
    path.write_bytes(path.read_bytes() + b" ")
    assert call(app, "/data/catalog.json", extra_headers={"If-None-Match": etag})[0] == 200
    # the frontend too
    _, fh, _ = call(app, "/assets/app.js")
    assert call(app, "/assets/app.js", extra_headers={"If-None-Match": fh["etag"]})[0] == 304


# --- startup validation does not follow links or block on pipes ---------------------------------

def _alarm(seconds: int = 15):
    import signal

    def handler(signum, frame):
        raise AssertionError("blocked reading a special file")
    signal.signal(signal.SIGALRM, handler)
    signal.alarm(seconds)


@pytest.fixture
def alarm():
    import signal
    _alarm()
    yield
    signal.alarm(0)


@pytest.mark.parametrize("victim", ["catalog.json", "build-manifest.json"])
@pytest.mark.parametrize("kind", ["fifo", "symlink"])
@pytest.mark.parametrize("command", ["show", "serve", "resolve"])
def test_startup_refuses_links_and_pipes(demo, world_dist, alarm, capsys, victim, kind, command):
    path = demo / victim
    if kind == "fifo":
        path.unlink()
        os.mkfifo(path)
    else:
        real = demo.parent / f"real-{victim}"
        path.rename(real)
        path.symlink_to(real)
    argv = {"show": ["show", "demo:L_1"], "resolve": ["resolve", "x"],
            "serve": ["serve", "--frontend", str(world_dist), "--port", str(_free_port())]}[command]
    start = time.time()
    assert main(["--data", str(demo), *argv, "--text"]) == 2
    assert "not a regular file" in capsys.readouterr().err
    assert time.time() - start < 5


def test_create_app_refuses_symlinked_catalog(world):
    real = world["root"] / "real-catalog.json"
    (world["data"] / "catalog.json").rename(real)
    (world["data"] / "catalog.json").symlink_to(real)
    with pytest.raises(MentiError, match="not a regular file"):
        create_app(world["data"], world["dist"])


def test_symlinked_or_piped_label_table_refused(demo, alarm):
    from menti.data import Data
    table = demo / "labels/demo/table.json"
    real = demo.parent / "real-table.json"
    table.rename(real)
    table.symlink_to(real)
    with pytest.raises(MentiError, match="not a regular file"):
        Data(demo).table("demo")
    table.unlink()
    os.mkfifo(table)
    with pytest.raises(MentiError, match="not a regular file"):
        Data(demo).table("demo")
    table.unlink()
    with pytest.raises(MentiError, match="missing file"):
        Data(demo).table("demo")


def test_hard_linked_catalog_is_still_readable_by_the_lookup_commands(demo):
    """Only serving refuses hard links; resolve and at read data folders that dedup files."""
    from menti.data import Data
    os.link(demo / "catalog.json", demo.parent / "second-name.json")
    assert Data(demo).regions


@pytest.fixture
def world_dist(tmp_path):
    dist = tmp_path / "fe-dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html></html>")
    return dist


# --- review round 3 ---------------------------------------------------------------------------

def test_silent_connections_do_not_lock_the_server_out(threaded_server):
    from menti.server import MAX_CONNECTIONS
    port = threaded_server
    silent = [socket.create_connection(("127.0.0.1", port)) for _ in range(MAX_CONNECTIONS + 12)]
    try:
        time.sleep(3)  # past the (shortened) request deadline
        r = httpx.get(f"http://127.0.0.1:{port}/data/catalog.json", timeout=10)
        assert r.status_code == 200
        assert all(_closed_within(c, 2) for c in silent[:10]), "silent connections stayed open"
    finally:
        for c in silent:
            c.close()


def test_idle_keep_alive_connection_still_closes_and_requests_still_work(threaded_server):
    port = threaded_server
    with socket.create_connection(("127.0.0.1", port)) as c:
        c.sendall(b"GET /data/catalog.json HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        c.settimeout(5)
        assert c.recv(100000).startswith(b"HTTP/1.1 200")


@pytest.mark.parametrize("kind", ["labels", "coords", "volume"])
@pytest.mark.parametrize("how", ["symlink", "fifo"])
def test_lookup_data_files_refuse_links_and_pipes(demo, alarm, capsys, kind, how):
    rel, atlas = {"labels": ("labels/demo/demo-surf/L.labels.bin", "demo"),
                  "coords": ("surfaces/demo-surf/L.midthickness.coords.bin", "demo"),
                  "volume": ("volumes/demo-sub/demo.nii.gz", "demo-sub")}[kind]
    path = demo / rel
    if how == "fifo":
        path.unlink()
        os.mkfifo(path)
    else:
        real = demo.parent / "real-copy.bin"
        path.rename(real)
        path.symlink_to(real)
    code = main(["--data", str(demo), "at", "-2,0.2,0", "--space", "demo", "--atlas", atlas])
    out = capsys.readouterr().out
    assert code == 2 and "not a regular file" in out


def test_fd_closed_only_after_a_cancelled_read_returns(world, monkeypatch):
    from menti.server import FdResponse, open_regular
    fd, st = open_regular(world["data"], "catalog.json")
    real_read = os.read
    started, release = threading.Event(), threading.Event()

    def slow_read(f, n):
        if f == fd:
            started.set()
            release.wait(10)
        return real_read(f, n)

    monkeypatch.setattr(os, "read", slow_read)

    async def scenario():
        async def receive():
            await asyncio.sleep(3600)

        async def send(message):
            pass

        task = asyncio.ensure_future(FdResponse(fd, st.st_size, "application/json", False)({"type": "http"}, receive, send))
        while not started.is_set():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        os.fstat(fd)  # the worker thread is still reading: the fd must still be open
        release.set()
        for _ in range(100):
            await asyncio.sleep(0.02)
            try:
                os.fstat(fd)
            except OSError:
                return True
        return False

    assert asyncio.run(scenario()), "fd leaked after the read returned"


def test_labels_file_with_a_partial_int32_is_refused(demo, capsys):
    path = demo / "labels/demo/demo-surf/L.labels.bin"
    path.write_bytes(path.read_bytes() + b"\x00\x00")
    code = main(["--data", str(demo), "at", "-2,0.2,0", "--space", "demo", "--atlas", "demo"])
    out = capsys.readouterr().out
    assert code == 2 and "multiple of 4" in out
