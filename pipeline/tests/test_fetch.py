# SPDX-License-Identifier: Apache-2.0
import hashlib
import http.client
import io
import urllib.request

import pytest

from mentisphere_pipeline.fetch import FetchError, _HttpsOnly, fetch_file, fetch_sources, open_https
from mentisphere_pipeline.sources import SourceError, load_sources

PAYLOAD = b"synthetic file content"
SHA = hashlib.sha256(PAYLOAD).hexdigest()


class FakeResponse(io.BytesIO):
    def __init__(self, data: bytes, length: str | None = None):
        super().__init__(data)
        self.headers = {} if length is None else {"Content-Length": length}


def opener(data=PAYLOAD, length=None, calls=None):
    def open_url(url, timeout):
        if calls is not None:
            calls.append((url, timeout))
        return FakeResponse(data, length)
    return open_url


def test_download_verifies_and_renames(tmp_path):
    dest = tmp_path / "key" / "sub" / "a.bin"
    calls = []
    assert fetch_file("https://example.org/a", dest, SHA, open_url=opener(calls=calls)) == "downloaded"
    assert dest.read_bytes() == PAYLOAD
    assert calls == [("https://example.org/a", 60.0)]
    assert [p.name for p in dest.parent.iterdir()] == ["a.bin"]


def test_wrong_checksum_leaves_nothing(tmp_path):
    dest = tmp_path / "k" / "a.bin"
    with pytest.raises(FetchError, match="sha256"):
        fetch_file("https://example.org/a", dest, "0" * 64, open_url=opener())
    assert list((tmp_path / "k").iterdir()) == []


def test_existing_file_with_right_checksum_is_kept(tmp_path):
    dest = tmp_path / "a.bin"
    dest.write_bytes(PAYLOAD)
    def never(url, timeout):
        raise AssertionError("must not download")
    assert fetch_file("https://example.org/a", dest, SHA, open_url=never) == "kept"


def test_existing_file_with_wrong_checksum_is_an_error_and_untouched(tmp_path):
    dest = tmp_path / "a.bin"
    dest.write_bytes(b"other")
    with pytest.raises(FetchError, match="not overwriting"):
        fetch_file("https://example.org/a", dest, SHA, open_url=opener())
    assert dest.read_bytes() == b"other"


def test_existing_symlink_refused(tmp_path):
    target = tmp_path / "t.bin"
    target.write_bytes(PAYLOAD)
    link = tmp_path / "a.bin"
    link.symlink_to(target)
    with pytest.raises(FetchError, match="regular file"):
        fetch_file("https://example.org/a", link, SHA, open_url=opener())


def test_size_cap_on_header_and_on_stream(tmp_path):
    with pytest.raises(FetchError, match="limit"):
        fetch_file("https://example.org/a", tmp_path / "a", SHA,
                   open_url=opener(length="1000"), max_bytes=10)
    with pytest.raises(FetchError, match="more than"):
        fetch_file("https://example.org/a", tmp_path / "b", SHA, open_url=opener(), max_bytes=10)
    assert list(tmp_path.iterdir()) == []


def test_network_error_is_a_fetch_error(tmp_path):
    def broken(url, timeout):
        raise TimeoutError("timed out")
    with pytest.raises(FetchError, match="download failed"):
        fetch_file("https://example.org/a", tmp_path / "a", SHA, open_url=broken)
    assert list(tmp_path.iterdir()) == []


def test_interrupted_transfer_is_a_fetch_error(tmp_path):
    class Dropped(FakeResponse):
        def read(self, size=-1):
            raise http.client.IncompleteRead(b"part")
    with pytest.raises(FetchError, match="download failed"):
        fetch_file("https://example.org/a", tmp_path / "k" / "a", SHA, open_url=lambda url, timeout: Dropped(b""))
    assert list((tmp_path / "k").iterdir()) == []


def test_non_https_refused_before_any_connection():
    with pytest.raises(FetchError, match="non-https"):
        open_https("http://example.org/a", 1.0)


def test_redirect_to_http_refused():
    handler = _HttpsOnly()
    req = urllib.request.Request("https://example.org/a")
    with pytest.raises(FetchError, match="non-https"):
        handler.redirect_request(req, None, 302, "Found", {}, "http://example.org/b")
    new = handler.redirect_request(req, None, 302, "Found", {}, "https://example.org/b")
    assert new.full_url == "https://example.org/b"


MANIFEST = f"""
sources:
  - key: files-src
    kind: atlas
    name: Test
    version: "1"
    space: fsLR-32k
    license: &lic
      name: L
      url: https://example.org/l
      local_use: true
      copy_between_own_machines: true
      redistribute: true
      attribution: Credit
      audited: 2026-11-16
    citation: &cit
      text: Author A (2020) Title. Journal 1:1-2
      doi: null
    acquisition:
      mode: fetch
      files:
        - filename: sub/a.bin
          url: https://example.org/a.bin
          sha256: {SHA}
        - filename: b.bin
          url: https://example.org/b.bin
          sha256: {SHA}
  - key: no-checksum
    kind: atlas
    name: Test
    version: "1"
    space: fsLR-32k
    license: *lic
    citation: *cit
    acquisition:
      mode: fetch
      url: https://example.org/c.bin
      sha256: null
  - key: by-hand
    kind: atlas
    name: Test
    version: "1"
    space: fsLR-32k
    license: *lic
    citation: *cit
    acquisition:
      mode: manual
      instructions_url: https://example.org/how
      filename: d.bin
      sha256: {SHA}
"""


@pytest.fixture
def sources(tmp_path):
    path = tmp_path / "sources.yaml"
    path.write_text(MANIFEST, encoding="utf-8")
    return load_sources(path)


def test_fetch_sources_all_skips_unbuildable_and_manual(sources, tmp_path):
    out = tmp_path / "dl"
    lines = fetch_sources(sources, out, open_url=opener())
    assert lines[:2] == ["files-src/sub/a.bin: downloaded", "files-src/b.bin: downloaded"]
    assert lines[2].startswith("no-checksum: skipped, not buildable")
    assert len(lines) == 3
    assert (out / "files-src" / "sub" / "a.bin").read_bytes() == PAYLOAD
    assert not (out / "by-hand").exists()
    assert fetch_sources(sources, out, ["files-src"], open_url=opener()) == [
        "files-src/sub/a.bin: kept", "files-src/b.bin: kept"]


def test_fetch_sources_named_key_errors(sources, tmp_path):
    with pytest.raises(SourceError, match="unknown source key"):
        fetch_sources(sources, tmp_path, ["nope"], open_url=opener())
    with pytest.raises(SourceError, match="manual source"):
        fetch_sources(sources, tmp_path, ["by-hand"], open_url=opener())
    with pytest.raises(SourceError, match="no sha256"):
        fetch_sources(sources, tmp_path, ["no-checksum"], open_url=opener())


def test_cli_fetch_sources(tmp_path, capsys):
    from mentisphere_pipeline.cli import main
    path = tmp_path / "sources.yaml"
    path.write_text(MANIFEST.replace(f"sha256: {SHA}\n        - filename: b.bin", "sha256: null\n        - filename: b.bin"),
                    encoding="utf-8")
    out = tmp_path / "dl"
    assert main(["fetch-sources", "--sources-dir", str(out), "--manifest", str(path), "nope"]) == 1
    assert "unknown source key" in capsys.readouterr().err
    assert main(["fetch-sources", "--sources-dir", str(out), "--manifest", str(path), "files-src"]) == 1
    assert "a.bin" not in capsys.readouterr().out
    assert not out.exists()
