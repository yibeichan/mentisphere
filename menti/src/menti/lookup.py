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
"nearest": the closest labeled vertex and its distance, not a label.
"""
from __future__ import annotations

from typing import Any

import nibabel as nib
import numpy as np

from .data import HEMIS, Atlas, Data, MentiError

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
    out: dict[str, Any] = {"hemisphere": hemi, "vertex": v, "nearest_vertex_mm": float(dist[v]),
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
    labeled = np.flatnonzero(labels != 0)
    if labeled.size:
        u = int(labeled[np.argmin(dist[labeled])])
        out.update(status="nearest", label=None, nearest=checked(int(labels[u])),
                   distance_mm=float(dist[u]))
    else:
        out.update(status="nearest", label=None, nearest=None, distance_mm=None)
    return out


def _surface(data: Data, atlas: Atlas, space: str, xyz: np.ndarray, max_distance: float,
             margin: float) -> dict[str, Any]:
    table = data.table(atlas.key)
    coords = {h: data.coords(atlas.template, h) for h in HEMIS}
    per = {h: _surface_hemi(data, atlas, table, h, xyz, coords[h], max_distance) for h in HEMIS}
    dl, dr = per["L"]["nearest_vertex_mm"], per["R"]["nearest_vertex_mm"]
    win = "L" if dl < dr else "R"
    midplane = (float(np.median(coords["L"][:, 0])) + float(np.median(coords["R"][:, 0]))) / 2
    if np.median(coords["L"][:, 0]) >= np.median(coords["R"][:, 0]):
        raise MentiError(
            f"template {atlas.template}: L surface is not left of R surface along x; "
            "cannot place the midline"
        )
    side = "L" if xyz[0] < midplane else "R"
    base = {"hemisphere": win}
    reason = None
    if abs(dl - dr) < margin:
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
                   reason=None if p["in_range"] else
                   f"nearest vertex is {p['nearest_vertex_mm']:.2f} mm away, beyond {max_distance:g} mm")


def _public(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p[k] for k in ("hemisphere", "status", "label", "nearest", "distance_mm",
                              "nearest_vertex_mm", "in_range")}


def _volume(data: Data, atlas: Atlas, space: str, xyz: np.ndarray, max_distance: float
            ) -> dict[str, Any]:
    path = data.volume_path(atlas.key, atlas.space)
    if not path.is_file():
        raise MentiError(f"missing file: {path}")
    table = data.table(atlas.key)
    img = nib.load(path)
    arr = np.asanyarray(img.dataobj)
    if arr.ndim != 3:
        raise MentiError(f"{path}: expected a 3D volume, got {arr.ndim}D")
    if not np.issubdtype(arr.dtype, np.integer):
        raise MentiError(f"{path}: label volume must have an integer dtype, got {arr.dtype}")
    affine = img.affine
    ijk_f = np.linalg.inv(affine) @ np.append(xyz, 1.0)
    ijk = np.rint(ijk_f[:3]).astype(int)
    shape = np.array(arr.shape)
    if np.any(ijk < 0) or np.any(ijk >= shape):
        return _result(atlas, space, status="outside", in_range=False,
                       reason="point is outside the volume")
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
    p = np.asarray(xyz, dtype=float)
    results = []
    for key in sorted(data.atlases):
        if atlas is not None and key != atlas:
            continue
        a = data.atlases[key]
        if a.space != space:
            results.append(_result(a, None, status="skipped", reason=(
                f"atlas is in space {a.space!r}, query is in {space!r}; no transform applied")))
        elif a.kind == "surface":
            results.append(_surface(data, a, space, p, max_distance, midline_margin))
        else:
            results.append(_volume(data, a, space, p, max_distance))
    queried = [r for r in results if r["status"] != "skipped"]
    return {
        "query": {"xyz": [float(v) for v in xyz], "space": space,
                  "max_distance_mm": max_distance, "midline_margin_mm": midline_margin},
        "results": results,
        "warnings": [],
        "out_of_brain": bool(queried) and not any(r["in_range"] for r in queried),
    }
