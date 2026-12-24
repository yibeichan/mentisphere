# SPDX-License-Identifier: Apache-2.0
"""Writers and helpers shared by the dataset builders (demo and fsLR)."""

from __future__ import annotations

import json
import os
import re
import struct
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

import numpy as np

CREATED_ENV = "MENTI_DEMO_CREATED"
# a region id that the app accepts in a link
REGION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9][A-Za-z0-9._-]*")


class FslrError(ValueError):
    """A source file is missing, altered or does not have the expected content."""


def write_glb(path: Path, positions: np.ndarray, indices: np.ndarray,
              generator: str = "mentisphere-pipeline build-demo") -> None:
    """Write one triangle mesh as binary glTF 2.0 (positions and uint32 indices)."""
    pos = np.ascontiguousarray(positions, dtype="<f4")
    idx = np.ascontiguousarray(indices, dtype="<u4").reshape(-1)
    pos_bytes, idx_bytes = pos.tobytes(), idx.tobytes()
    gltf = {
        "asset": {"version": "2.0", "generator": generator},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 1}, "indices": 0, "mode": 4}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5125, "count": int(idx.size), "type": "SCALAR"},
            {"bufferView": 1, "componentType": 5126, "count": int(pos.shape[0]), "type": "VEC3",
             "min": [float(x) for x in pos.min(axis=0)], "max": [float(x) for x in pos.max(axis=0)]},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(idx_bytes), "target": 34963},
            {"buffer": 0, "byteOffset": len(idx_bytes), "byteLength": len(pos_bytes), "target": 34962},
        ],
        "buffers": [{"byteLength": len(idx_bytes) + len(pos_bytes)}],
    }
    js = json.dumps(gltf, sort_keys=True, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    binary = idx_bytes + pos_bytes
    binary += b"\0" * (-len(binary) % 4)
    total = 12 + 8 + len(js) + 8 + len(binary)
    blob = (struct.pack("<III", 0x46546C67, 2, total)
            + struct.pack("<II", len(js), 0x4E4F534A) + js
            + struct.pack("<II", len(binary), 0x004E4942) + binary)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)


def write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def tool_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:  # pragma: no cover
        return "unknown"


def resolve_created(created: str | None, env_name: str | None = CREATED_ENV) -> str:
    """Pinned timestamp (argument or environment): ISO 8601 with a timezone, written in UTC."""
    if created is None and env_name is not None:
        created = os.environ.get(env_name)
        source = f"${env_name}"
    else:
        source = "--created"
    if created is None:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        parsed = datetime.fromisoformat(created)
    except ValueError:
        raise ValueError(f"{source} is not an ISO 8601 timestamp: {created!r}") from None
    if parsed.tzinfo is None:
        raise ValueError(f"{source} needs a timezone, for example 2026-01-01T00:00:00Z: {created!r}")
    try:
        return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError):
        raise ValueError(f"{source} is outside the supported date range: {created!r}") from None
