# SPDX-License-Identifier: Apache-2.0
"""Read a built data folder (layout version 0) and nothing else."""
from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

LAYOUT_VERSION = 0
HEMIS = ("L", "R")


class MentiError(Exception):
    """A user-facing failure; the CLI prints it and exits with code 2."""


def resolve_data_dir(arg: str | None) -> Path:
    value = arg or os.environ.get("MENTI_DATA")
    if not value:
        raise MentiError("no data folder: pass --data <dir> or set MENTI_DATA")
    root = Path(value).expanduser()
    if not root.is_dir():
        raise MentiError(f"data folder does not exist: {root}")
    return root


def open_regular(root: Path, rel: str, single_link: bool = True) -> tuple[int, os.stat_result] | None:
    """Open `root/rel` and return (fd, fstat), or None.

    No component may be a symlink (O_NOFOLLOW at every step, relative to the parent's fd), and the
    file must be a regular file with a single hard link (unless `single_link` is False), so nothing outside the folder can be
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
    if not stat.S_ISREG(st.st_mode) or (single_link and st.st_nlink != 1):
        os.close(fd)
        return None
    return fd, st


def read_regular(root: Path, rel: str) -> bytes:
    """Bytes of `root/rel`, a regular file reached without a symlink and without blocking
    (a FIFO or a link is an error, not a hang or a redirect)."""
    path = root / rel
    opened = open_regular(root, rel, single_link=False)
    if opened is None:
        if not os.path.lexists(path):
            raise MentiError(f"missing file: {path}")
        raise MentiError(f"{path} is not a regular file (symbolic links, pipes and other special files are refused)")
    with os.fdopen(opened[0], "rb") as fh:
        return fh.read()


def _read_json(root: Path, rel: str) -> Any:
    try:
        return json.loads(read_regular(root, rel))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise MentiError(f"invalid JSON in {root / rel}: {exc}") from None


@dataclass(frozen=True)
class Atlas:
    key: str
    name: str
    kind: str
    template: str | None
    space: str
    citation: str | None


class Data:
    def __init__(self, root: Path):
        self.root = root
        manifest = _read_json(root, "build-manifest.json")
        if not isinstance(manifest, dict):
            raise MentiError("build-manifest.json is not a JSON object")
        if manifest.get("layout_version") != LAYOUT_VERSION:
            raise MentiError(
                f"unsupported layout_version {manifest.get('layout_version')!r} in "
                f"build-manifest.json (expected {LAYOUT_VERSION})"
            )
        if "complete" not in manifest or not isinstance(manifest["complete"], bool):
            raise MentiError("build-manifest.json has no boolean 'complete' field")
        if not manifest["complete"]:
            raise MentiError(
                f"data folder {root} is an unfinished build (complete is false); rebuild it"
            )
        catalog = _read_json(root, "catalog.json")
        if not isinstance(catalog, dict):
            raise MentiError("catalog.json is not a JSON object")
        if catalog.get("layout_version") != LAYOUT_VERSION:
            raise MentiError(
                f"unsupported layout_version {catalog.get('layout_version')!r} "
                f"in {root / 'catalog.json'} (expected {LAYOUT_VERSION})"
            )
        self.demo = bool(catalog.get("demo"))
        self.atlases, self.regions = _parse_catalog(catalog)

    def table(self, atlas: str) -> dict[int, dict[str, Any]]:
        """Label table by index. Duplicate indices are a data error."""
        path = self.root / "labels" / atlas / "table.json"
        rows = _read_json(self.root, f"labels/{atlas}/table.json")
        if not isinstance(rows, list):
            raise MentiError(f"{path} is not a JSON list")
        out: dict[int, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict) or not all(
                    k in row for k in ("index", "label", "id", "name")):
                raise MentiError(f"{path}: every row needs index, label, id and name")
            try:
                idx = int(row["index"])
            except (TypeError, ValueError):
                raise MentiError(f"{path}: non-integer index {row['index']!r}") from None
            if idx in out:
                raise MentiError(f"atlas {atlas}: duplicate label index {idx} in table.json")
            if row.get("hemisphere") not in ("L", "R", None):
                raise MentiError(f"atlas {atlas}: bad hemisphere in table row {idx}")
            out[idx] = row
        return out

    def coords(self, template: str, hemi: str, surface: str = "midthickness") -> np.ndarray:
        rel = f"surfaces/{template}/{hemi}.{surface}.coords.bin"
        path = self.root / rel
        raw = np.frombuffer(read_regular(self.root, rel), dtype="<f4")
        if raw.size % 3 or raw.size == 0:
            raise MentiError(f"{path}: size is not a multiple of 3 float32 values")
        return raw.reshape(-1, 3).astype(np.float64)

    def labels(self, atlas: str, template: str, hemi: str) -> np.ndarray:
        rel = f"labels/{atlas}/{template}/{hemi}.labels.bin"
        raw = read_regular(self.root, rel)
        if len(raw) % 4:
            raise MentiError(f"{self.root / rel}: size is not a multiple of 4 bytes (int32 labels)")
        return np.frombuffer(raw, dtype="<i4")

    def volume_path(self, atlas: str, space: str) -> Path:
        return self.root / "volumes" / atlas / f"{space}.nii.gz"

    def volume_bytes(self, atlas: str, space: str) -> bytes:
        """The volume file's bytes (gzip), read like the JSON files: no symlinks, no pipes."""
        return read_regular(self.root, f"volumes/{atlas}/{space}.nii.gz")


def _parse_catalog(catalog: dict[str, Any]) -> tuple[dict[str, Atlas], list[dict[str, Any]]]:
    atlases_raw, regions = catalog.get("atlases"), catalog.get("regions")
    if not isinstance(atlases_raw, list) or not isinstance(regions, list):
        raise MentiError("catalog.json needs 'atlases' and 'regions' lists")
    atlases: dict[str, Atlas] = {}
    for a in atlases_raw:
        if not isinstance(a, dict) or not all(k in a for k in ("key", "kind", "space")):
            raise MentiError("catalog.json: every atlas needs key, kind and space")
        atlases[a["key"]] = Atlas(a["key"], a.get("name") or a["key"], a["kind"],
                                  a.get("template"), a["space"], a.get("citation"))
        if a["kind"] not in ("surface", "volume"):
            raise MentiError(f"atlas {a['key']}: unknown kind {a['kind']!r}")
        if a["kind"] == "surface" and not a.get("template"):
            raise MentiError(f"surface atlas {a['key']} has no template")
    for r in regions:
        if not isinstance(r, dict) or not all(k in r for k in ("id", "atlas", "label", "name")):
            raise MentiError("catalog.json: every region needs id, atlas, label and name")
    return atlases, regions


def debug_enabled() -> bool:
    """MENTI_DEBUG is on for 1, true or yes (any case); anything else is off."""
    return os.environ.get("MENTI_DEBUG", "").strip().casefold() in ("1", "true", "yes")
