# SPDX-License-Identifier: Apache-2.0
"""Coordinate lookups: the label under a point in every atlas.

Surface atlases: nearest vertex of the template's midthickness surface,
searched in each hemisphere's own file. Volume atlases: voxel under the point
through the NIfTI affine. An atlas whose space differs from the queried space
is skipped, never looked up (no transforms yet).

Hemisphere rule for surfaces (point near the midline):
  1. Find the nearest vertex in the L file and in the R file.
  2. The nearer hemisphere wins, unless the two distances differ by less than
     `midline_margin` mm, or the point lies on the other side of the midplane
     from the winner (midplane = midpoint of the two hemispheres' median x).
     In both cases the status is "ambiguous" and both hemispheres are listed;
     no single label is reported.
  3. A label whose table row names the other hemisphere is a data error.

Distance rule: a nearest vertex farther than `max_distance` mm is out of range.
When the nearest vertex is unlabeled (0) or out of range, the result is status
"nearest": the closest labeled vertex within `max_distance` and its distance, not a
label, with a reason. A broken atlas is reported per atlas with status "error".
"""
from __future__ import annotations

import gzip
import itertools
import math
from typing import Any

import nibabel as nib
import numpy as np

from .data import HEMIS, Atlas, Data, MentiError, debug_enabled

DEFAULT_MAX_DISTANCE = 3.0
DEFAULT_MIDLINE_MARGIN = 1.0


def _region(atlas: Atlas, row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"], "label": row["label"], "index": int(row["index"]),
        "name": row["name"], "hemisphere": row.get("hemisphere"),
    }


def _row(atlas: Atlas, table: dict[int, dict[str, Any]], index: int) -> dict[str, Any]:
    try:
        return table[index]
    except KeyError:
        raise MentiError(
            f"atlas {atlas.key}: label index {index} is not in table.json"
        ) from None


def _result(atlas: Atlas, queried_space: str | None, **kw: Any) -> dict[str, Any]:
    base = {
        "atlas": atlas.key, "name": atlas.name, "kind": atlas.kind,
        "space": atlas.space, "queried_space": queried_space,
        "status": None, "in_range": None, "hemisphere": None,
        "label": None, "nearest": None, "distance_mm": None,
        "nearest_vertex_mm": None, "candidates": [], "reason": None,
        "transform": None,
    }
    base.update(kw)
    return base


def _surface_hemi(data: Data, atlas: Atlas, table: dict[int, dict[str, Any]], hemi: str,
                  xyz: np.ndarray, coords: np.ndarray, max_distance: float) -> dict[str, Any]:
    labels = data.labels(atlas.key, atlas.template, hemi)
    if labels.shape[0] != coords.shape[0]:
        raise MentiError(
            f"atlas {atlas.key} {hemi}: {labels.shape[0]} labels but "
            f"{coords.shape[0]} vertices in template {atlas.template}"
        )
    dist = np.linalg.norm(coords - xyz, axis=1)
    v = int(np.argmin(dist))
    out: dict[str, Any] = {"hemisphere": hemi, "vertex": v, "reason": None, "nearest_vertex_mm": float(dist[v]),
                           "in_range": bool(dist[v] <= max_distance)}
    idx = int(labels[v])

    def checked(index: int) -> dict[str, Any]:
        row = _row(atlas, table, index)
        if row.get("hemisphere") not in (hemi, None):
            raise MentiError(
                f"atlas {atlas.key}: label {row['id']} is {row['hemisphere']} "
                f"but sits in the {hemi} label file"
            )
        return _region(atlas, row)

    if idx != 0 and out["in_range"]:
        out.update(status="label", label=checked(idx), nearest=None, distance_mm=float(dist[v]))
        return out
    out.update(status="nearest", label=None, nearest=None, distance_mm=None)
    labeled = np.flatnonzero((labels != 0) & (dist <= max_distance))
    if labeled.size:
        u = int(labeled[np.argmin(dist[labeled])])
        out.update(nearest=checked(int(labels[u])), distance_mm=float(dist[u]))
    if not out["in_range"]:
        out["reason"] = (f"nearest vertex is {dist[v]:.2f} mm away, beyond {max_distance:g} mm")
    elif idx == 0:
        out["reason"] = "nearest vertex is unlabeled" + (
            "" if labeled.size else f"; no labeled vertex within {max_distance:g} mm")
    return out


def _surface(data: Data, atlas: Atlas, space: str, xyz: np.ndarray, max_distance: float,
             margin: float) -> dict[str, Any]:
    table = data.table(atlas.key)
    coords = {h: data.coords(atlas.template, h) for h in HEMIS}
    per = {h: _surface_hemi(data, atlas, table, h, xyz, coords[h], max_distance) for h in HEMIS}
    dl, dr = per["L"]["nearest_vertex_mm"], per["R"]["nearest_vertex_mm"]
    win = "L" if dl < dr else "R"  # an exact tie is caught below, whatever the margin
    midplane = (float(np.median(coords["L"][:, 0])) + float(np.median(coords["R"][:, 0]))) / 2
    if np.median(coords["L"][:, 0]) >= np.median(coords["R"][:, 0]):
        raise MentiError(
            f"template {atlas.template}: L surface is not left of R surface along x; "
            "cannot place the midline"
        )
    side = "L" if xyz[0] < midplane else "R"
    base = {"hemisphere": win}
    reason = None
    if dl == dr or abs(dl - dr) < margin:
        reason = (f"near the midline: nearest vertices are {dl:.2f} mm (L) and "
                  f"{dr:.2f} mm (R) away, closer than the {margin:g} mm margin")
    elif side != win:
        reason = (f"point is on the {side} side of the midplane (x={midplane:.2f}) but the "
                  f"nearest vertex is in the {win} hemisphere")
    if reason:
        return _result(atlas, space, status="ambiguous", in_range=any(p["in_range"] for p in per.values()),
                       nearest_vertex_mm=min(dl, dr), reason=reason,
                       candidates=[_public(per[h]) for h in HEMIS])
    p = per[win]
    return _result(atlas, space, status=p["status"], in_range=p["in_range"], hemisphere=win,
                   label=p["label"], nearest=p["nearest"], distance_mm=p["distance_mm"],
                   nearest_vertex_mm=p["nearest_vertex_mm"],
                   reason=p.get("reason"))


def _public(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p[k] for k in ("hemisphere", "status", "label", "nearest", "distance_mm",
                              "nearest_vertex_mm", "in_range", "reason")}


BOUNDARY_EPS = 1e-6  # in voxel units: a point this close to a voxel edge is on the edge


def _axis_candidates(f: float) -> list[int]:
    """Voxel indices for a fractional index f; two when f lies on a voxel boundary."""
    lo = int(np.floor(f))
    frac = f - lo
    if abs(frac - 0.5) <= BOUNDARY_EPS:
        return [lo, lo + 1]
    return [int(np.floor(f + 0.5))]


def _nifti_from_bytes(raw: bytes) -> Any:
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    try:
        return nib.Nifti1Image.from_bytes(raw)
    except Exception:
        return nib.Nifti2Image.from_bytes(raw)


def _volume(data: Data, atlas: Atlas, space: str, xyz: np.ndarray, max_distance: float
            ) -> dict[str, Any]:
    path = data.volume_path(atlas.key, atlas.space)
    raw = data.volume_bytes(atlas.key, atlas.space)  # MentiError for missing, linked or special files
    table = data.table(atlas.key)
    try:
        img = _nifti_from_bytes(raw)
        arr = np.asanyarray(img.dataobj)
    except Exception as exc:  # unreadable or corrupt file: a data error
        raise MentiError(f"{path}: cannot read volume ({type(exc).__name__}: {exc})") from None
    if arr.ndim != 3:
        raise MentiError(f"{path}: expected a 3D volume, got {arr.ndim}D")
    if not np.issubdtype(arr.dtype, np.integer):
        raise MentiError(f"{path}: label volume must have an integer dtype, got {arr.dtype}")
    affine = img.affine
    ijk_f = (np.linalg.inv(affine) @ np.append(xyz, 1.0))[:3]
    shape = np.array(arr.shape)
    cands = [np.array(c) for c in itertools.product(*(_axis_candidates(f) for f in ijk_f))]
    inside = [c for c in cands if np.all(c >= 0) and np.all(c < shape)]
    if not inside:
        return _result(atlas, space, status="outside_volume", in_range=False,
                       reason="point is outside the volume grid")
    values = {int(arr[tuple(c)]) for c in inside} | ({0} if len(inside) < len(cands) else set())
    if len(values) > 1:
        entries = []
        for c in cands:
            if any(np.array_equal(c, i) for i in inside):
                v = int(arr[tuple(c)])
                entries.append({"voxel": [int(t) for t in c],
                                "label": _region(atlas, _row(atlas, table, v)) if v else None})
            else:
                entries.append({"voxel": [int(t) for t in c], "label": None, "outside_volume": True})
        return _result(atlas, space, status="ambiguous", in_range=True, candidates=entries,
                       reason="point lies on a voxel boundary and the neighboring voxels differ")
    ijk = inside[0]
    centre = (affine @ np.append(ijk, 1.0))[:3]
    d = float(np.linalg.norm(centre - xyz))
    value = int(arr[tuple(ijk)])
    if value != 0:
        return _result(atlas, space, status="label", in_range=True, distance_mm=d,
                       label=_region(atlas, _row(atlas, table, value)))
    # Background voxel: nearest labeled voxel within max_distance, searched in a box.
    zooms = np.sqrt((affine[:3, :3] ** 2).sum(axis=0))
    r = np.ceil(max_distance / zooms).astype(int) + 1
    lo, hi = np.maximum(ijk - r, 0), np.minimum(ijk + r + 1, shape)
    box = arr[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]
    hits = np.argwhere(box != 0) + lo
    best = None
    if hits.size:
        world = hits @ affine[:3, :3].T + affine[:3, 3]
        dist = np.linalg.norm(world - xyz, axis=1)
        k = int(np.argmin(dist))
        if dist[k] <= max_distance:
            best = (float(dist[k]), int(arr[tuple(hits[k])]))
    if best is None:
        return _result(atlas, space, status="nearest", in_range=False, distance_mm=None,
                       reason=f"unlabeled voxel; no labeled voxel within {max_distance:g} mm")
    return _result(atlas, space, status="nearest", in_range=True, distance_mm=best[0],
                   nearest=_region(atlas, _row(atlas, table, best[1])),
                   reason="unlabeled voxel; nearest labeled voxel reported")


def lookup(data: Data, xyz: tuple[float, float, float], space: str,
           max_distance: float = DEFAULT_MAX_DISTANCE,
           midline_margin: float = DEFAULT_MIDLINE_MARGIN,
           atlas: str | None = None) -> dict[str, Any]:
    if atlas is not None and atlas not in data.atlases:
        raise MentiError(f"unknown atlas {atlas!r}; available: {', '.join(sorted(data.atlases))}")
    for name, val in (("max_distance", max_distance), ("midline_margin", midline_margin)):
        if not math.isfinite(val) or val < 0:
            raise MentiError(f"{name} must be a finite number >= 0, got {val!r}")
    selected = [data.atlases[k] for k in sorted(data.atlases) if atlas is None or k == atlas]
    if selected and all(a.space != space for a in selected):
        raise MentiError(
            f"no atlas is in space {space!r} (spaces are matched exactly); available: "
            f"{', '.join(sorted({a.space for a in selected}))}")
    p = np.asarray(xyz, dtype=float)
    results = []
    for a in selected:
        if a.space != space:
            results.append(_result(a, None, status="skipped", reason=(
                f"atlas is in space {a.space!r}, query is in {space!r}; no transform applied")))
            continue
        try:
            if a.kind == "surface":
                results.append(_surface(data, a, space, p, max_distance, midline_margin))
            else:
                results.append(_volume(data, a, space, p, max_distance))
        except Exception as exc:  # one broken atlas must not hide the others
            if not isinstance(exc, MentiError) and debug_enabled():
                raise
            msg = str(exc) if isinstance(exc, MentiError) else f"{type(exc).__name__}: {exc}"
            results.append(_result(a, space, status="error", reason=msg))
    queried = [r for r in results if r["status"] not in ("skipped", "error")]
    return {
        "query": {"xyz": [float(v) for v in xyz], "space": space,
                  "max_distance_mm": max_distance, "midline_margin_mm": midline_margin},
        "results": results,
        "warnings": [],
        "errors": [r["atlas"] for r in results if r["status"] == "error"],
        "no_label_in_range": bool(queried) and not any(r["in_range"] for r in queried),
    }
