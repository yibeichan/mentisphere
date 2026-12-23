# SPDX-License-Identifier: Apache-2.0
"""Check a subcortical volume atlas and write its volume, label table and meshes.

Reads the Melbourne Subcortex Atlas (Tian 2020) files: a NIfTI label volume, a text file
whose line n names label n, and a text file whose line n is the center of label n. Every
check runs before anything is written. No file confirms which name belongs to which label:
the name order rests on the pinned checksum of the name file.
"""

from __future__ import annotations

import gzip
from dataclasses import dataclass
from pathlib import Path

import nibabel as nib
import numpy as np

from .buildio import REGION_ID, FslrError, write_glb, write_json
from .mesh import enclosed_volume, is_closed, label_mesh

HEMIS = ("L", "R")
SUFFIXES = {"L": "-lh", "R": "-rh"}
_AFFINE_TOLERANCE = 1e-6
# one color per structure, in the order the structures first appear; chosen to be far apart
PALETTE = (
    "#ff00ff", "#00ff00", "#008796", "#ffc3c3", "#e11e00", "#784bff", "#a5a500", "#00d2ff", "#c378b4",
    "#ffd200", "#ff873c", "#87f0b4", "#2d96ff", "#d20096", "#009600", "#ff96ff", "#a56900", "#00c396",
    "#b4a596", "#b400e1", "#a5a5ff", "#ff4b87", "#00c300", "#b469ff", "#a5d200", "#966978", "#7878c3",
)


@dataclass(frozen=True)
class VolumeDef:
    key: str  # atlas key in the data folder
    source: str  # source key in the manifest
    volume: str
    names: str
    centers: str  # x y z per label, the mean voxel index rounded to a voxel, in mm
    shape: tuple[int, int, int]
    affine: tuple[tuple[float, float, float, float], ...]
    n_labels: int  # both hemispheres together, half each

    @property
    def filenames(self) -> tuple[str, str, str]:
        return (self.volume, self.names, self.centers)


@dataclass
class ParsedVolume:
    data: np.ndarray  # int16 label volume
    affine: np.ndarray
    codes: tuple[int, int]  # sform and qform codes of the source
    rows: list[dict]  # table rows, L then R, by index
    centroids: dict[int, list[float]]
    counts: dict[int, int]
    meshes: dict[int, tuple[np.ndarray, np.ndarray]]


def _lines(raw: bytes, where: str) -> list[str]:
    try:
        return raw.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        raise FslrError(f"{where}: not valid UTF-8") from None


def _names(raw: bytes, atlas: VolumeDef) -> list[tuple[str, str]]:
    """(label, hemisphere) for label 1, 2, ... n_labels."""
    where = atlas.names
    lines = _lines(raw, where)
    if len(lines) != atlas.n_labels:
        raise FslrError(f"{where}: {len(lines)} label names, expected {atlas.n_labels}")
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for number, label in enumerate(lines, start=1):
        sides = [h for h in HEMIS if label.endswith(SUFFIXES[h]) and len(label) > len(SUFFIXES[h])]
        if not REGION_ID.fullmatch(f"{atlas.key}:{label}"):
            raise FslrError(f"{where}: line {number}: {label!r} is not valid in a link")
        if len(sides) != 1:
            raise FslrError(f"{where}: line {number}: {label!r} does not end in -lh or -rh")
        if label in seen:
            raise FslrError(f"{where}: duplicate label name {label!r}")
        seen.add(label)
        out.append((label, sides[0]))
    half = atlas.n_labels // 2
    for hemi in HEMIS:
        count = sum(1 for _, h in out if h == hemi)
        if count != half:
            raise FslrError(f"{where}: {count} {hemi} labels, expected {half}")
    # the upstream order lists the structures of one side and then, in the same order, the other
    for number, ((first, _), (second, _)) in enumerate(zip(out[:half], out[half:], strict=True), start=1):
        if first.rsplit("-", 1)[0] != second.rsplit("-", 1)[0]:
            raise FslrError(f"{where}: lines {number} and {number + half} name different structures, "
                            f"{first!r} and {second!r}")
    return out


def _centers(raw: bytes, atlas: VolumeDef) -> np.ndarray:
    where = atlas.centers
    lines = _lines(raw, where)
    try:
        out = np.array([[float(x) for x in line.split()] for line in lines], dtype=np.float64)
    except ValueError:
        raise FslrError(f"{where}: expected three numbers per line") from None
    if out.shape != (atlas.n_labels, 3) or not np.isfinite(out).all():
        raise FslrError(f"{where}: expected {atlas.n_labels} lines of three finite numbers")
    return out


def _volume(raw: bytes, atlas: VolumeDef) -> tuple[np.ndarray, np.ndarray, tuple[int, int]]:
    where = atlas.volume
    try:
        img = nib.Nifti1Image.from_bytes(raw)
        if img.shape != atlas.shape:  # from the header, before any data is read
            raise FslrError(f"{where}: grid is {img.shape}, expected {atlas.shape}")
        data = np.asanyarray(img.dataobj)
    except FslrError:
        raise
    except Exception as exc:  # nibabel raises several types on a malformed file
        raise FslrError(f"{where}: not a readable NIfTI-1 file: {type(exc).__name__}: {exc}") from exc
    affine = np.array(atlas.affine, dtype=np.float64)
    qform, qcode = img.header.get_qform(coded=True)
    for found in [img.affine] + ([qform] if qcode else []):
        if not np.allclose(found, affine, rtol=0, atol=_AFFINE_TOLERANCE):
            raise FslrError(f"{where}: affine is {np.asarray(found).tolist()}, expected {affine.tolist()}")
    if data.dtype.kind not in "fiu" or not np.isfinite(data).all() or not np.array_equal(data, np.round(data)):
        raise FslrError(f"{where}: label values are not integers")
    if data.min() < 0 or data.max() > atlas.n_labels:
        raise FslrError(f"{where}: unknown label values outside 0..{atlas.n_labels} "
                        f"(found {data.min():g} to {data.max():g})")
    codes = (int(img.header["sform_code"]), int(qcode))
    return data.astype("<i2"), affine, codes


def colors(labels: list[str]) -> list[str]:
    """One color per label; the left and right label of a structure share it."""
    stems = [label.rsplit("-", 1)[0] for label in labels]
    palette = dict(zip(dict.fromkeys(stems), PALETTE, strict=False))
    return [palette[stem] for stem in stems]


def parse_volume_atlas(volume: bytes, names: bytes, centers: bytes, atlas: VolumeDef) -> ParsedVolume:
    """Check the three files against each other and mesh every label."""
    labels = _names(names, atlas)
    listed = _centers(centers, atlas)
    data, affine, codes = _volume(volume, atlas)
    inverse = np.linalg.inv(affine)
    rows, centroids, counts, meshes = [], {}, {}, {}
    for index, ((label, hemi), color) in enumerate(zip(labels, colors([n for n, _ in labels])), start=1):
        mask = data == index
        voxels = np.argwhere(mask)
        if not len(voxels):
            raise FslrError(f"{atlas.volume}: label {index} ({label}) has no voxel")
        world = voxels @ affine[:3, :3].T + affine[:3, 3]
        outward = -world[:, 0] if hemi == "L" else world[:, 0]  # positive on the named side
        if outward.min() < -_AFFINE_TOLERANCE or outward.mean() <= 0:
            raise FslrError(f"{atlas.volume}: label {index} is named {label!r} but has voxels with x from "
                            f"{world[:, 0].min():g} to {world[:, 0].max():g} mm, which does not match that side")
        center_voxel = inverse[:3, :3] @ listed[index - 1] + inverse[:3, 3]
        if np.abs(voxels.mean(axis=0) - center_voxel).max() > 0.5 + _AFFINE_TOLERANCE:
            found = ", ".join(f"{x:.1f}" for x in world.mean(axis=0))
            raise FslrError(f"{atlas.centers}: line {index} ({label}) is not the center of label {index}, "
                            f"which is at {found} mm; the volume and the center file number the labels "
                            "differently or differ in orientation")
        vertices, triangles = label_mesh(mask, affine)
        if not is_closed(triangles) or not enclosed_volume(vertices.astype(np.float64), triangles) > 0:
            raise FslrError(f"label {label}: the mesh is not closed with outward faces")
        rows.append({"index": index, "label": label, "id": f"{atlas.key}:{label}",
                     "name": f"{label[:-len(SUFFIXES[hemi])]} ({hemi})", "hemisphere": hemi, "color": color})
        centroids[index] = [round(float(x), 4) for x in world.mean(axis=0)]
        counts[index] = len(voxels)
        meshes[index] = (vertices, triangles)
    rows.sort(key=lambda r: (HEMIS.index(r["hemisphere"]), r["index"]))
    return ParsedVolume(data, affine, codes, rows, centroids, counts, meshes)


def write_volume_atlas(outdir: Path, atlas: VolumeDef, parsed: ParsedVolume, space: str,
                       generator: str) -> list[dict]:
    """Write the volume, table and meshes; returns the catalog region entries."""
    img = nib.Nifti1Image(parsed.data, parsed.affine)
    img.header.set_xyzt_units("mm")
    img.set_sform(parsed.affine, code=parsed.codes[0])
    img.set_qform(parsed.affine, code=parsed.codes[1])
    path = outdir / "volumes" / atlas.key / f"{space}.nii.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(img.to_bytes(), compresslevel=9, mtime=0))
    write_json(outdir / "labels" / atlas.key / "table.json", parsed.rows)
    regions = []
    for row in parsed.rows:
        vertices, triangles = parsed.meshes[row["index"]]
        write_glb(outdir / "subcortex" / atlas.key / f"{row['label']}.glb", vertices, triangles, generator)
        regions.append({**{k: row[k] for k in ("id", "label", "index", "name", "hemisphere")},
                        "atlas": atlas.key, "space": space, "centroid": parsed.centroids[row["index"]],
                        "n_vertices": None, "n_voxels": parsed.counts[row["index"]]})
    return regions
