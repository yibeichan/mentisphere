# SPDX-License-Identifier: Apache-2.0
"""Download the files of buildable `fetch` sources and verify their checksums.

Files land in `<sources_dir>/<key>/<filename>`. Only https is followed, also across
redirects. A download goes to a temporary file in the target folder and is renamed into
place after its sha256 matches; an existing file is never overwritten.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from .sources import (
    FetchAcquisition,
    NotBuildable,
    Source,
    SourceError,
    assert_buildable,
    source_files,
)

MAX_BYTES = 256 * 1024 * 1024
TIMEOUT_S = 60.0
CHUNK = 1 << 20

OpenUrl = Callable[[str, float], BinaryIO]


class FetchError(ValueError):
    """A download failed or a file on disk does not match its checksum."""


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise FetchError(f"{req.full_url}: redirect to a non-https URL refused: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_https(url: str, timeout: float) -> BinaryIO:
    if not url.lower().startswith("https://"):
        raise FetchError(f"refusing a non-https URL: {url}")
    opener = urllib.request.build_opener(_HttpsOnly)
    return opener.open(url, timeout=timeout)  # type: ignore[return-value]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_file(url: str, dest: Path, sha256: str, *, open_url: OpenUrl = open_https,
               max_bytes: int = MAX_BYTES, timeout: float = TIMEOUT_S) -> str:
    """Fetch one file to `dest`; returns "kept" or "downloaded"."""
    if os.path.lexists(dest):
        if dest.is_symlink() or not dest.is_file():
            raise FetchError(f"{dest} exists and is not a regular file")
        if sha256_of(dest) == sha256:
            return "kept"
        raise FetchError(f"{dest} exists with a different sha256; not overwriting it "
                         "(move it away to download again)")
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".part")
    tmp = Path(tmp_name)
    try:
        digest = hashlib.sha256()
        size = 0
        try:
            with os.fdopen(fd, "wb") as out, open_url(url, timeout) as resp:
                length = resp.headers.get("Content-Length") if hasattr(resp, "headers") else None
                if length is not None and length.isdigit() and int(length) > max_bytes:
                    raise FetchError(f"{url}: {length} bytes is over the {max_bytes} byte limit")
                while chunk := resp.read(CHUNK):
                    size += len(chunk)
                    if size > max_bytes:
                        raise FetchError(f"{url}: more than {max_bytes} bytes; stopped")
                    digest.update(chunk)
                    out.write(chunk)
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise FetchError(f"{url}: download failed: {exc}") from exc
        if digest.hexdigest() != sha256:
            raise FetchError(f"{url}: sha256 is {digest.hexdigest()}, the manifest has {sha256}")
        try:
            os.link(tmp, dest)  # fails if dest appeared meanwhile, never replaces it
        except FileExistsError:
            raise FetchError(f"{dest} appeared during the download; not overwriting it") from None
        return "downloaded"
    finally:
        tmp.unlink(missing_ok=True)


def fetch_sources(sources: list[Source], sources_dir: Path, keys: list[str] | None = None, *,
                  open_url: OpenUrl = open_https, max_bytes: int = MAX_BYTES,
                  timeout: float = TIMEOUT_S) -> list[str]:
    """Fetch every file of the chosen sources; returns one report line per file."""
    by_key = {s.key: s for s in sources}
    chosen = list(by_key.values()) if not keys else []
    for key in keys or []:
        if key not in by_key:
            raise SourceError(f"unknown source key: {key}")
        chosen.append(by_key[key])
    lines: list[str] = []
    for source in chosen:
        explicit = bool(keys)
        if not isinstance(source.acquisition, FetchAcquisition):
            if explicit:
                raise SourceError(f"{source.key}: a manual source; download it yourself, see "
                                  f"{source.acquisition.instructions_url}")
            continue
        try:
            assert_buildable(source)
        except NotBuildable as exc:
            if explicit:
                raise
            lines.append(f"{source.key}: skipped, not buildable: {exc}")
            continue
        for item in source_files(source):
            dest = Path(sources_dir) / source.key / item.filename
            status = fetch_file(item.url, dest, item.sha256, open_url=open_url,
                                max_bytes=max_bytes, timeout=timeout)
            lines.append(f"{source.key}/{item.filename}: {status}")
    return lines
