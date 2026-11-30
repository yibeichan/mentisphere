"""Read a built data folder (layout version 0) and nothing else."""
from __future__ import annotations

import json
import os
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


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        raise MentiError(f"missing file: {path}") from None
    except json.JSONDecodeError as exc:
        raise MentiError(f"invalid JSON in {path}: {exc}") from None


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
        catalog = _read_json(root / "catalog.json")
        if catalog.get("layout_version") != LAYOUT_VERSION:
            raise MentiError(
                f"unsupported layout_version {catalog.get('layout_version')!r} "
                f"in {root / 'catalog.json'} (expected {LAYOUT_VERSION})"
            )
        self.demo = bool(catalog.get("demo"))
        try:
            self.atlases = {
                a["key"]: Atlas(
                    a["key"], a.get("name") or a["key"], a["kind"],
                    a.get("template"), a["space"], a.get("citation"),
                )
                for a in catalog["atlases"]
            }
            self.regions: list[dict[str, Any]] = list(catalog["regions"])
        except KeyError as exc:
            raise MentiError(f"catalog.json lacks field {exc}") from None
        for atlas in self.atlases.values():
            if atlas.kind not in ("surface", "volume"):
                raise MentiError(f"atlas {atlas.key}: unknown kind {atlas.kind!r}")
            if atlas.kind == "surface" and not atlas.template:
                raise MentiError(f"surface atlas {atlas.key} has no template")

    def table(self, atlas: str) -> dict[int, dict[str, Any]]:
        """Label table by index. Duplicate indices are a data error."""
        rows = _read_json(self.root / "labels" / atlas / "table.json")
        out: dict[int, dict[str, Any]] = {}
        for row in rows:
            idx = int(row["index"])
            if idx in out:
                raise MentiError(f"atlas {atlas}: duplicate label index {idx} in table.json")
            if row.get("hemisphere") not in ("L", "R", None):
                raise MentiError(f"atlas {atlas}: bad hemisphere in table row {idx}")
            out[idx] = row
        return out

    def coords(self, template: str, hemi: str, surface: str = "midthickness") -> np.ndarray:
        path = self.root / "surfaces" / template / f"{hemi}.{surface}.coords.bin"
        if not path.is_file():
            raise MentiError(f"missing file: {path}")
        raw = np.fromfile(path, dtype="<f4")
        if raw.size % 3 or raw.size == 0:
            raise MentiError(f"{path}: size is not a multiple of 3 float32 values")
        return raw.reshape(-1, 3).astype(np.float64)

    def labels(self, atlas: str, template: str, hemi: str) -> np.ndarray:
        path = self.root / "labels" / atlas / template / f"{hemi}.labels.bin"
        if not path.is_file():
            raise MentiError(f"missing file: {path}")
        return np.fromfile(path, dtype="<i4")

    def volume_path(self, atlas: str, space: str) -> Path:
        return self.root / "volumes" / atlas / f"{space}.nii.gz"
