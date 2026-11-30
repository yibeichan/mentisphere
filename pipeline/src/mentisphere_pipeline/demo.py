# SPDX-License-Identifier: Apache-2.0
"""Synthetic demo dataset: toy surfaces, a toy parcellation and toy subcortical blobs.

Everything here is generated from formulas. No real atlas, surface or anatomical
name is used. The output follows the data folder layout described in docs/DATA.md.
"""

from __future__ import annotations

import gzip
import json
import os
import struct
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

import nibabel as nib
import numpy as np

LAYOUT_VERSION = 0
TEMPLATE = "demo-surf"
SPACE = "demo"
SURFACE_ATLAS = "demo"
VOLUME_ATLAS = "demo-sub"
HEMIS = ("L", "R")
CREATED_ENV = "MENTI_DEMO_CREATED"
LICENSE = "Apache-2.0"
CITATION = None

# Ellipsoid shape per surface: (center |x|, radii x/y/z) in mm of the demo space.
SURFACES = {
    "midthickness": (30.0, (22.0, 40.0, 30.0)),
    "inflated": (36.0, (28.0, 46.0, 36.0)),
}
ICOSPHERE_LEVEL = 3
POLE_CAP = 0.9  # |y| above this on the unit sphere is left unlabeled (label 0)

VOLUME_SHAPE = (25, 25, 25)
VOLUME_VOXEL_MM = 2.0
# (label, hemisphere, center mm, radii mm)
BLOBS = [
    ("blob_1", "L", (-12.0, 0.0, -4.0), (7.0, 6.0, 5.0)),
    ("blob_2", "R", (12.0, 0.0, -4.0), (7.0, 6.0, 5.0)),
    ("blob_3", None, (0.0, -10.0, 6.0), (4.0, 4.0, 4.0)),
]
PALETTE = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#46f0f0", "#f032e6", "#bcf60c"]


def icosphere(level: int) -> tuple[np.ndarray, np.ndarray]:
    """Unit icosphere by repeated midpoint subdivision; returns (vertices, faces)."""
    t = (1.0 + 5.0**0.5) / 2.0
    verts = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
             (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4),
             (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8),
             (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    v = [np.array(p, dtype=np.float64) / np.linalg.norm(p) for p in verts]
    f = [tuple(x) for x in faces]
    for _ in range(level):
        cache: dict[tuple[int, int], int] = {}

        def mid(a: int, b: int) -> int:
            key = (a, b) if a < b else (b, a)
            if key not in cache:
                m = v[a] + v[b]
                v.append(m / np.linalg.norm(m))
                cache[key] = len(v) - 1
            return cache[key]

        nf = []
        for a, b, c in f:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        f = nf
    return np.array(v, dtype=np.float64), np.array(f, dtype=np.uint32)


def write_glb(path: Path, positions: np.ndarray, indices: np.ndarray) -> None:
    """Write one triangle mesh as binary glTF 2.0 (positions and uint32 indices)."""
    pos = np.ascontiguousarray(positions, dtype="<f4")
    idx = np.ascontiguousarray(indices, dtype="<u4").reshape(-1)
    pos_bytes, idx_bytes = pos.tobytes(), idx.tobytes()
    gltf = {
        "asset": {"version": "2.0", "generator": "mentisphere-pipeline build-demo"},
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


def _write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def surface_coords(hemi: str, surface: str, unit: np.ndarray) -> np.ndarray:
    cx, radii = SURFACES[surface]
    sign = -1.0 if hemi == "L" else 1.0
    return unit * np.array(radii) + np.array([sign * cx, 0.0, 0.0])


def octant_labels(hemi: str, unit: np.ndarray) -> np.ndarray:
    """Octant index 1..8 by the signs of the unit-sphere coordinates; poles are 0."""
    octant = (unit[:, 0] > 0).astype(int) * 4 + (unit[:, 1] > 0).astype(int) * 2 + (unit[:, 2] > 0)
    labels = octant + 1 + (0 if hemi == "L" else 8)
    labels = labels.astype("<i4")
    labels[np.abs(unit[:, 1]) > POLE_CAP] = 0
    return labels


def surface_atlas_table() -> list[dict]:
    rows = []
    for h, hemi in enumerate(HEMIS):
        for k in range(8):
            n = k + 1
            rows.append({
                "index": h * 8 + n,
                "label": f"{hemi}_{n}",
                "id": f"{SURFACE_ATLAS}:{hemi}_{n}",
                "name": f"Demo parcel {n} ({hemi})",
                "hemisphere": hemi,
                "color": PALETTE[k],
            })
    return rows


def volume_affine() -> np.ndarray:
    aff = np.diag([VOLUME_VOXEL_MM] * 3 + [1.0])
    aff[:3, 3] = -VOLUME_VOXEL_MM * (np.array(VOLUME_SHAPE) - 1) / 2.0
    return aff


def blob_volume() -> np.ndarray:
    aff = volume_affine()
    ijk = np.stack(np.meshgrid(*[np.arange(s) for s in VOLUME_SHAPE], indexing="ij"), axis=-1)
    xyz = ijk @ aff[:3, :3].T + aff[:3, 3]
    vol = np.zeros(VOLUME_SHAPE, dtype="<i2")
    for i, (_, _, c, r) in enumerate(BLOBS, start=1):
        inside = (((xyz - np.array(c)) / np.array(r)) ** 2).sum(axis=-1) <= 1.0
        vol[inside & (vol == 0)] = i
    return vol


def volume_atlas_table() -> list[dict]:
    return [{
        "index": i,
        "label": label,
        "id": f"{VOLUME_ATLAS}:{label}",
        "name": f"Demo blob {i}",
        "hemisphere": hemi,
        "color": PALETTE[i - 1],
    } for i, (label, hemi, _, _) in enumerate(BLOBS, start=1)]


def voxel_surface_mesh(mask: np.ndarray, affine: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Closed mesh of the exposed faces of a voxel set, in the space of `affine`.

    Marching cubes needs a case table; the voxel boundary is an equivalent closed
    surface for a demo blob and has no extra dependency.
    """
    padded = np.pad(mask, 1)
    corner: dict[tuple[int, int, int], int] = {}
    verts: list[tuple[int, int, int]] = []
    tris: list[tuple[int, int, int]] = []

    def vid(p: tuple[int, int, int]) -> int:
        if p not in corner:
            corner[p] = len(verts)
            verts.append(p)
        return corner[p]

    # axis, direction, the four corners of the face (counter-clockwise seen from outside)
    for axis in range(3):
        u, w = [a for a in range(3) if a != axis]
        for direction in (-1, 1):
            shifted = np.roll(padded, -direction, axis=axis)
            exposed = padded & ~shifted
            for cell in zip(*np.nonzero(exposed)):
                base = [c - 1 for c in cell]  # voxel index in unpadded coordinates
                plane = base[axis] + (1 if direction == 1 else 0)
                quad = []
                for du, dw in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = [0, 0, 0]
                    p[axis], p[u], p[w] = plane, base[u] + du, base[w] + dw
                    quad.append(vid((p[0], p[1], p[2])))
                # (u, w, axis) is right-handed for even axis permutations
                if (direction == 1) != ((axis + 1) % 3 == u):
                    quad = quad[::-1]
                tris += [(quad[0], quad[1], quad[2]), (quad[0], quad[2], quad[3])]
    corners = np.array(verts, dtype=np.float64) - 0.5  # voxel centers are integers
    xyz = corners @ affine[:3, :3].T + affine[:3, 3]
    return xyz, np.array(tris, dtype=np.uint32)


def _tool_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:  # pragma: no cover
        return "unknown"


def resolve_created(created: str | None) -> str:
    """Pinned timestamp (argument or environment): ISO 8601 with a timezone, written in UTC."""
    if created is None:
        created = os.environ.get(CREATED_ENV)
        source = f"${CREATED_ENV}"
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


def expected_files() -> list[str]:
    """Every file (relative, POSIX) that build_demo writes."""
    files = ["build-manifest.json", "catalog.json", f"labels/{SURFACE_ATLAS}/table.json",
             f"labels/{VOLUME_ATLAS}/table.json", f"volumes/{VOLUME_ATLAS}/{SPACE}.nii.gz"]
    for hemi in HEMIS:
        files.append(f"labels/{SURFACE_ATLAS}/{TEMPLATE}/{hemi}.labels.bin")
        for surface in SURFACES:
            files += [f"surfaces/{TEMPLATE}/{hemi}.{surface}.glb",
                      f"surfaces/{TEMPLATE}/{hemi}.{surface}.coords.bin"]
    files += [f"subcortex/{VOLUME_ATLAS}/{label}.glb" for label, *_ in BLOBS]
    return files


def expected_paths() -> set[str]:
    """Every file and folder (relative, POSIX) that build_demo writes."""
    files = expected_files()
    paths = set(files)
    for f in files:
        parent = Path(f).parent
        while str(parent) != ".":
            paths.add(parent.as_posix())
            parent = parent.parent
    return paths


def _foreign_entries(outdir: Path) -> list[str]:
    """Entries under outdir outside the build-demo path set; symlinks count as foreign."""
    known = expected_paths()
    files = set(expected_files())
    found: list[str] = []
    stack = [outdir]
    while stack:
        for entry in sorted(os.scandir(stack.pop()), key=lambda e: e.name):
            rel = Path(entry.path).relative_to(outdir).as_posix()
            if entry.is_symlink() or rel not in known:
                found.append(rel)
            elif rel in files:
                if not entry.is_file(follow_symlinks=False):
                    found.append(rel)
            elif entry.is_dir(follow_symlinks=False):
                stack.append(Path(entry.path))
            else:
                found.append(rel)
    return sorted(found)


def check_outdir(outdir: Path) -> None:
    """Refuse a non-empty folder unless it is an earlier demo build (never deletes anything)."""
    if not os.path.lexists(outdir):
        return
    if outdir.is_symlink() and not outdir.exists():
        raise ValueError(f"{outdir} is a symbolic link to a missing path")
    if not outdir.is_dir():
        raise ValueError(f"{outdir} exists and is not a folder")
    if not any(outdir.iterdir()):
        return
    try:
        manifest = json.loads((outdir / "build-manifest.json").read_text(encoding="utf-8"))
        is_demo = isinstance(manifest, dict) and manifest.get("demo") is True
    except (OSError, ValueError):
        is_demo = False
    if not is_demo:
        raise ValueError(
            f"{outdir} is not empty and is not a demo build (no build-manifest.json with "
            '"demo": true); build-demo would overwrite catalog.json and build-manifest.json. '
            "Choose an empty or new folder.")
    foreign = _foreign_entries(outdir)
    if foreign:
        shown = ", ".join(foreign[:5]) + (", ..." if len(foreign) > 5 else "")
        raise ValueError(
            f"{outdir} is a demo build folder but holds entries build-demo did not write "
            f"({len(foreign)}): {shown}. Rebuilding would leave the folder out of step with its "
            "catalog; choose an empty or new folder.")


def _manifest(created_value: str, complete: bool) -> dict:
    return {
        "layout_version": LAYOUT_VERSION,
        "demo": True,
        "complete": complete,
        "created": created_value,
        "sources": {"demo-synthetic": {"version": "0", "sha256": None}},
        "tools": {"mentisphere-pipeline": _tool_version("mentisphere-pipeline"),
                  "numpy": _tool_version("numpy"), "nibabel": _tool_version("nibabel")},
    }


def build_demo(outdir: Path, created: str | None = None) -> dict:
    """Write the demo dataset under `outdir` and return the catalog."""
    outdir = Path(outdir)
    created_value = resolve_created(created)
    check_outdir(outdir)
    _write_json(outdir / "build-manifest.json", _manifest(created_value, complete=False))
    unit, faces = icosphere(ICOSPHERE_LEVEL)
    regions: list[dict] = []

    # Surfaces
    mid_coords: dict[str, np.ndarray] = {}
    for hemi in HEMIS:
        for surface in SURFACES:
            coords = surface_coords(hemi, surface, unit)
            base = outdir / "surfaces" / TEMPLATE
            write_glb(base / f"{hemi}.{surface}.glb", coords, faces)
            (base / f"{hemi}.{surface}.coords.bin").write_bytes(
                np.ascontiguousarray(coords, dtype="<f4").tobytes())
            if surface == "midthickness":
                mid_coords[hemi] = coords.astype("<f4").astype(np.float64)

    # Surface atlas
    table = surface_atlas_table()
    _write_json(outdir / "labels" / SURFACE_ATLAS / "table.json", table)
    for hemi in HEMIS:
        labels = octant_labels(hemi, unit)
        path = outdir / "labels" / SURFACE_ATLAS / TEMPLATE / f"{hemi}.labels.bin"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(labels.tobytes())
        for row in table:
            if row["hemisphere"] != hemi:
                continue
            sel = labels == row["index"]
            regions.append({
                "id": row["id"], "atlas": SURFACE_ATLAS, "label": row["label"],
                "index": row["index"], "name": row["name"], "hemisphere": hemi,
                "space": SPACE,
                "centroid": [round(float(x), 4) for x in mid_coords[hemi][sel].mean(axis=0)],
                "n_vertices": int(sel.sum()), "n_voxels": None,
            })

    # Volume atlas
    vol = blob_volume()
    aff = volume_affine()
    img = nib.Nifti1Image(vol, aff)
    img.header["descrip"] = b"synthetic demo labels"
    img.header.set_xyzt_units("mm")
    img.set_sform(aff, code=2)
    img.set_qform(aff, code=2)
    vpath = outdir / "volumes" / VOLUME_ATLAS / f"{SPACE}.nii.gz"
    vpath.parent.mkdir(parents=True, exist_ok=True)
    vpath.write_bytes(gzip.compress(img.to_bytes(), compresslevel=9, mtime=0))
    vtable = volume_atlas_table()
    _write_json(outdir / "labels" / VOLUME_ATLAS / "table.json", vtable)
    for row in vtable:
        mask = vol == row["index"]
        voxels = np.argwhere(mask)
        centroid = voxels.mean(axis=0) @ aff[:3, :3].T + aff[:3, 3]
        xyz, tris = voxel_surface_mesh(mask, aff)
        write_glb(outdir / "subcortex" / VOLUME_ATLAS / f"{row['label']}.glb", xyz, tris)
        regions.append({
            "id": row["id"], "atlas": VOLUME_ATLAS, "label": row["label"],
            "index": row["index"], "name": row["name"], "hemisphere": row["hemisphere"],
            "space": SPACE, "centroid": [round(float(x), 4) for x in centroid],
            "n_vertices": None, "n_voxels": int(mask.sum()),
        })

    catalog = {
        "layout_version": LAYOUT_VERSION,
        "demo": True,
        "atlases": [
            {"key": SURFACE_ATLAS, "name": "Demo parcellation (synthetic)", "kind": "surface",
             "template": TEMPLATE, "space": SPACE, "citation": CITATION, "license": LICENSE},
            {"key": VOLUME_ATLAS, "name": "Demo subcortical blobs (synthetic)", "kind": "volume",
             "template": None, "space": SPACE, "citation": CITATION, "license": LICENSE},
        ],
        "regions": regions,
    }
    _write_json(outdir / "catalog.json", catalog)
    _write_json(outdir / "build-manifest.json", _manifest(created_value, complete=True))
    return catalog
