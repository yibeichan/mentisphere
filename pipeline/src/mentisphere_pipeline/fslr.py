# SPDX-License-Identifier: Apache-2.0
"""Build the fsLR 32k surfaces, cortical atlases and subcortical atlas from the source files.

Reads the HCP S1200 group-average surfaces (GIFTI), the HCP-MMP 1.0 and Schaefer 2018
parcellations (CIFTI dlabel) and the Tian S4 subcortical atlas (NIfTI, see volume.py) from a
sources folder, checks them, and writes a data folder in the layout of docs/DATA.md. Every
file is hashed and parsed from the same bytes.
"""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

import nibabel as nib
import numpy as np
from nibabel.cifti2 import cifti2_axes
from nibabel.cifti2.parse_cifti2 import Cifti2Parser

from .buildio import REGION_ID, FslrError, resolve_created, tool_version, write_glb, write_json
from .sources import AcquiredFile, ManualAcquisition, Source, SourceError, assert_buildable, source_files
from .volume import VolumeDef, parse_volume_atlas, write_volume_atlas

LAYOUT_VERSION = 0
TEMPLATE = "fsLR-32k"
# The HCP pipelines register the group average to the FSL MNI152 template (MNI152NLin6Asym),
# so a point in that space is looked up on the midthickness surface without a transform.
CATALOG_SPACE = "MNI152NLin6Asym"
HEMIS = ("L", "R")
STRUCTURES = {"L": "CIFTI_STRUCTURE_CORTEX_LEFT", "R": "CIFTI_STRUCTURE_CORTEX_RIGHT"}
GIFTI_STRUCTURES = {"L": "CortexLeft", "R": "CortexRight"}
# surface key -> (file name part, GIFTI GeometricType)
SURFACES = {
    "midthickness": ("midthickness", "Anatomical"),
    "inflated": ("inflated", "Inflated"),
    "veryinflated": ("very_inflated", "VeryInflated"),
}
_ATLAS_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_I32 = np.iinfo(np.int32)


@dataclass(frozen=True)
class AtlasDef:
    key: str  # atlas key in the data folder
    source: str  # source key in the manifest
    filename: str
    per_hemi: int  # parcels per hemisphere
    detail: str = ""  # appended to the source name
    prefix: str = ""  # removed from every file label before the hemisphere prefix
    suffix: str = ""  # removed from the end of every file label
    hemi_prefix: tuple[str, str] = ("L_", "R_")
    glossary: str = ""  # file of the same source that expands the label abbreviations

    @property
    def filenames(self) -> tuple[str, ...]:
        return (self.filename, self.glossary) if self.glossary else (self.filename,)


@dataclass(frozen=True)
class FslrSpec:
    n_vertices: int
    n_triangles: int
    surface_source: str
    atlases: tuple[AtlasDef, ...]
    volumes: tuple[VolumeDef, ...] = ()

    def surface_filename(self, hemi: str, surface: str) -> str:
        return f"S1200.{hemi}.{SURFACES[surface][0]}_MSMAll.32k_fs_LR.surf.gii"


def _schaefer(parcels: int, networks: int) -> AtlasDef:
    return AtlasDef(
        key=f"schaefer{parcels}-{networks}", source="schaefer2018",
        filename=f"Schaefer2018_{parcels}Parcels_{networks}Networks_order.dlabel.nii",
        per_hemi=parcels // 2, detail=f", {parcels} parcels, {networks} networks",
        prefix=f"{networks}Networks_", hemi_prefix=("LH_", "RH_"),
        glossary=f"Yeo2011_{networks}networks_N1000.split_components.glossary.csv")


REAL_SPEC = FslrSpec(
    n_vertices=32492, n_triangles=64980, surface_source="fslr-hcp-s1200",
    atlases=(
        AtlasDef("hcpmmp1", "hcpmmp1",
                 "Q1-Q6_RelatedValidation210.CorticalAreas_dil_Final_Final_Areas_Group_Colors"
                 ".32k_fs_LR.dlabel.nii", per_hemi=180, suffix="_ROI"),
        _schaefer(100, 7), _schaefer(100, 17), _schaefer(400, 7), _schaefer(400, 17)),
    volumes=(
        VolumeDef("tians4", "tians4", "Tian_Subcortex_S4_3T.nii", "Tian_Subcortex_S4_3T_label.txt",
                  "Tian_Subcortex_S4_3T_COG.txt", shape=(91, 109, 91),
                  affine=((-2.0, 0.0, 0.0, 90.0), (0.0, 2.0, 0.0, -126.0), (0.0, 0.0, 2.0, -72.0),
                          (0.0, 0.0, 0.0, 1.0)),
                  n_labels=54),),
)


@dataclass
class Surface:
    coords: np.ndarray  # float32 (n, 3)
    triangles: np.ndarray  # int32 (m, 3)


@dataclass
class ParsedAtlas:
    labels: dict[str, np.ndarray]  # hemisphere -> int32 per vertex
    rows: list[dict]  # table rows, L then R, by index


# ---------------------------------------------------------------- source files

def _location(source: Source, item: AcquiredFile) -> str:
    acq = source.acquisition
    if isinstance(acq, ManualAcquisition):
        return f"download it as described at {acq.instructions_url}"
    return f"run menti-pipeline fetch-sources --sources-dir <dir> {source.key}"


def read_source_files(sources: dict[str, Source], sources_dir: Path) -> dict[tuple[str, str], bytes]:
    """Bytes of every file of the given sources, each checked against its manifest sha256."""
    out: dict[tuple[str, str], bytes] = {}
    for source in sources.values():
        for item in source_files(source):
            path = Path(sources_dir) / source.key / item.filename
            if not os.path.lexists(path):
                raise FslrError(f"missing source file {path}: {_location(source, item)}")
            if path.is_symlink() or not path.is_file():
                raise FslrError(f"{path} is not a regular file")
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != item.sha256:
                raise FslrError(f"{path}: sha256 is {digest}, the manifest has {item.sha256}; "
                                "the file is altered or another version")
            out[(source.key, item.filename)] = raw
    return out


# ---------------------------------------------------------------- surfaces

def parse_surface(raw: bytes, hemi: str, surface: str, spec: FslrSpec, where: str) -> Surface:
    try:
        img = nib.GiftiImage.from_bytes(raw)
    except Exception as exc:  # nibabel raises several types on malformed XML
        raise FslrError(f"{where}: not a readable GIFTI file: {exc}") from exc
    points = [d for d in img.darrays if d.intent == nib.nifti1.intent_codes["NIFTI_INTENT_POINTSET"]]
    tris = [d for d in img.darrays if d.intent == nib.nifti1.intent_codes["NIFTI_INTENT_TRIANGLE"]]
    if len(img.darrays) != 2 or len(points) != 1 or len(tris) != 1:
        raise FslrError(f"{where}: expected one coordinate array and one triangle array")
    point, tri = points[0], tris[0]
    meta = dict(point.meta)
    if meta.get("AnatomicalStructurePrimary") != GIFTI_STRUCTURES[hemi]:
        raise FslrError(f"{where}: AnatomicalStructurePrimary is "
                        f"{meta.get('AnatomicalStructurePrimary')!r}, expected {GIFTI_STRUCTURES[hemi]!r} "
                        f"for the {hemi} hemisphere")
    expected_type = SURFACES[surface][1]
    if meta.get("GeometricType") != expected_type:
        raise FslrError(f"{where}: GeometricType is {meta.get('GeometricType')!r}, expected "
                        f"{expected_type!r} for {surface}")
    xform = None if point.coordsys is None else point.coordsys.xform
    if xform is not None and not np.array_equal(np.asarray(xform), np.eye(4)):
        raise FslrError(f"{where}: the coordinate array has a non-identity transform")
    coords = np.asarray(point.data)
    triangles = np.asarray(tri.data)
    if coords.dtype != np.float32 or coords.ndim != 2 or coords.shape[1] != 3:
        raise FslrError(f"{where}: coordinates must be float32 n x 3, found {coords.dtype} {coords.shape}")
    if coords.shape[0] != spec.n_vertices:
        raise FslrError(f"{where}: {coords.shape[0]} vertices, expected {spec.n_vertices}")
    if triangles.dtype.kind not in "iu" or triangles.ndim != 2 or triangles.shape[1] != 3:
        raise FslrError(f"{where}: triangles must be integer m x 3, found {triangles.dtype} {triangles.shape}")
    if triangles.shape[0] != spec.n_triangles:
        raise FslrError(f"{where}: {triangles.shape[0]} triangles, expected {spec.n_triangles}")
    if triangles.min() < 0 or triangles.max() >= spec.n_vertices:
        raise FslrError(f"{where}: triangle indices outside 0..{spec.n_vertices - 1}")
    if not np.isfinite(coords).all():
        raise FslrError(f"{where}: non-finite coordinates")
    mean_x = float(coords[:, 0].mean())
    if (mean_x >= 0) if hemi == "L" else (mean_x <= 0):
        raise FslrError(f"{where}: mean x is {mean_x:.1f} mm, on the wrong side for the {hemi} "
                        "hemisphere; the files may be swapped")
    return Surface(coords, triangles.astype(np.int32))


# ---------------------------------------------------------------- CIFTI labels

def read_dlabel(raw: bytes, where: str):
    """Parse a dlabel file by hand: the HCP files have a zero pixdim, which nibabel.load refuses.

    Returns (label axis, brain model axis, data vector of the single map).
    """
    if len(raw) < 552:
        raise FslrError(f"{where}: too short for a NIfTI-2 file")
    try:
        header = nib.Nifti2Header.from_fileobj(io.BytesIO(raw[:540]), check=False)
    except Exception as exc:
        raise FslrError(f"{where}: unreadable NIfTI-2 header: {exc}") from exc
    if header["sizeof_hdr"] != 540 or not bytes(header["magic"]).startswith(b"n+2"):
        raise FslrError(f"{where}: not a NIfTI-2 file")
    endian = "<" if header.endianness == "<" else ">"
    esize, ecode = struct.unpack(endian + "ii", raw[544:552])
    if ecode != 32 or esize < 16 or 544 + esize > len(raw):
        raise FslrError(f"{where}: no CIFTI extension (code {ecode})")
    try:
        parser = Cifti2Parser()
        parser.parse(raw[552:544 + esize].rstrip(b"\0"))
        cifti = parser.header
        ax_labels, ax_models = cifti.get_axis(0), cifti.get_axis(1)
    except Exception as exc:
        raise FslrError(f"{where}: unreadable CIFTI header: {exc}") from exc
    if not isinstance(ax_labels, cifti2_axes.LabelAxis) or not isinstance(
            ax_models, cifti2_axes.BrainModelAxis) or len(ax_labels) != 1:
        raise FslrError(f"{where}: expected one label map over brain models")
    n = len(ax_models)
    dim = [int(x) for x in header["dim"]]
    if dim[0] != 6 or any(d != 1 for d in dim[1:6]) or dim[6] != n:
        raise FslrError(f"{where}: data shape {dim[1:dim[0] + 1]} does not match {n} grayordinates")
    slope, inter = float(header["scl_slope"]), float(header["scl_inter"])
    if slope not in (0.0, 1.0) and not np.isnan(slope) or inter not in (0.0,) and not np.isnan(inter):
        raise FslrError(f"{where}: scaled data (slope {slope}, intercept {inter}) is not supported")
    dtype = header.get_data_dtype()
    offset = int(header["vox_offset"])
    if dtype.kind not in "fiu" or offset < 544 + esize or offset + n * dtype.itemsize > len(raw):
        raise FslrError(f"{where}: data section is missing or has dtype {dtype}")
    data = np.frombuffer(raw, dtype=dtype, count=n, offset=offset)
    return ax_labels, ax_models, data


def _hex(rgba: tuple) -> str:
    return "#" + "".join(f"{round(float(c) * 255):02x}" for c in rgba[:3])  # nibabel keeps 0..1


def parse_glossary(raw: bytes, where: str) -> dict[str, str]:
    """Full words for each label without its parcel number, from the authors' glossary table.

    The words are "network, component"; a network that is not split has the same text in both
    columns and is named once. Repeated spaces in the file are dropped.
    """
    try:
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise FslrError(f"{where}: not a readable CSV file: {exc}") from exc
    if not rows or [c.strip().lower() for c in rows[0]] != ["label name", "network name", "full component name"]:
        raise FslrError(f"{where}: unexpected header {rows[0] if rows else None}")
    out: dict[str, str] = {}
    for number, row in enumerate(rows[1:], start=2):
        cells = [" ".join(c.split()) for c in row]
        if len(cells) != 3 or not all(cells):
            raise FslrError(f"{where}: row {number} does not have three filled columns")
        label, network, component = cells
        if label in out:
            raise FslrError(f"{where}: repeated label {label!r}")
        out[label] = network if component == network else f"{network}, {component}"
    return out


def _full_name(file_label: str, words: dict[str, str], where: str) -> str:
    """`7Networks_LH_Cont_PFCl_1` -> `control, lateral prefrontal cortex 1`."""
    stem, number = re.fullmatch(r"(.*?)(?:_([0-9]+))?", file_label, re.DOTALL).groups()
    if stem not in words:
        raise FslrError(f"{where}: the glossary has no entry for label {file_label!r}")
    return words[stem] + (f" {number}" if number else "")


def parse_atlas(raw: bytes, atlas: AtlasDef, spec: FslrSpec, glossary: bytes | None = None) -> ParsedAtlas:
    where = atlas.filename
    if not _ATLAS_KEY.fullmatch(atlas.key):
        raise FslrError(f"atlas key {atlas.key!r} is not valid in a link")
    ax_labels, ax_models, data = read_dlabel(raw, where)
    words = None if glossary is None else parse_glossary(glossary, atlas.glossary)

    # label table
    rows: dict[int, dict] = {}
    ids: set[str] = set()
    for key, (name, rgba) in ax_labels.label[0].items():
        if key == 0:
            continue
        if not 0 < key <= _I32.max:
            raise FslrError(f"{where}: label index {key} is not a positive 32-bit integer")
        label = str(name)
        if not label.startswith(atlas.prefix) or not label.endswith(atlas.suffix):
            raise FslrError(f"{where}: label {label!r} does not start with {atlas.prefix!r} and "
                            f"end with {atlas.suffix!r}")
        label = label[len(atlas.prefix):len(label) - len(atlas.suffix)]
        sides = [h for h, p in zip(HEMIS, atlas.hemi_prefix) if label.startswith(p)]
        if len(sides) != 1 or len(label) == len(atlas.hemi_prefix[HEMIS.index(sides[0])]):
            raise FslrError(f"{where}: label {label!r} has no hemisphere prefix "
                            f"{atlas.hemi_prefix} or nothing after it")
        hemi = sides[0]
        region_id = f"{atlas.key}:{label}"
        if not REGION_ID.fullmatch(region_id):
            raise FslrError(f"{where}: region id {region_id!r} is not valid in a link")
        if region_id in ids:
            raise FslrError(f"{where}: duplicate label {label!r}")
        ids.add(region_id)
        body = label[len(atlas.hemi_prefix[HEMIS.index(hemi)]):]
        text = body.replace("_", " ") if words is None else _full_name(str(name), words, where)
        rows[key] = {"index": int(key), "label": label, "id": region_id,
                     "name": f"{text} ({hemi})", "hemisphere": hemi,
                     "color": _hex(rgba)}
    for hemi in HEMIS:
        count = sum(1 for r in rows.values() if r["hemisphere"] == hemi)
        if count != atlas.per_hemi:
            raise FslrError(f"{where}: {count} {hemi} parcels in the label table, expected {atlas.per_hemi}")

    # placement on the surface
    names = np.asarray(ax_models.name)
    if not ax_models.surface_mask.all() or set(names) != set(STRUCTURES.values()):
        raise FslrError(f"{where}: the brain models must be exactly the left and right cortex surfaces")
    if not np.array_equal(data, np.round(data)) or not np.isfinite(data).all():
        raise FslrError(f"{where}: label values are not integers")
    if len(data) and (data.min() < _I32.min or data.max() > _I32.max):
        raise FslrError(f"{where}: label values outside the 32-bit range")
    values = data.astype(np.int64)
    labels: dict[str, np.ndarray] = {}
    for hemi in HEMIS:
        structure = STRUCTURES[hemi]
        if ax_models.nvertices.get(structure) != spec.n_vertices:
            raise FslrError(f"{where}: {structure} has {ax_models.nvertices.get(structure)} surface "
                            f"vertices, expected {spec.n_vertices}")
        sel = np.flatnonzero(names == structure)
        vertex = np.asarray(ax_models.vertex)[sel]
        if vertex.min() < 0 or vertex.max() >= spec.n_vertices or np.unique(vertex).size != vertex.size:
            raise FslrError(f"{where}: {structure} vertex indices are repeated or out of range")
        full = np.zeros(spec.n_vertices, dtype="<i4")
        full[vertex] = values[sel]
        labels[hemi] = full
        used = set(np.unique(values[sel]).tolist()) - {0}
        unknown = used - set(rows)
        if unknown:
            raise FslrError(f"{where}: {structure} uses label {min(unknown)}, which is not in the table")
        wrong = sorted(i for i in used if rows[i]["hemisphere"] != hemi)
        if wrong:
            raise FslrError(f"{where}: {structure} holds label {wrong[0]} ({rows[wrong[0]]['label']}), "
                            f"which belongs to the other hemisphere")
        empty = sorted(i for i, r in rows.items() if r["hemisphere"] == hemi and i not in used)
        if empty:
            raise FslrError(f"{where}: parcel {rows[empty[0]]['label']} has no vertex in the {hemi} "
                            f"hemisphere ({len(empty)} empty)")
    ordered = sorted(rows.values(), key=lambda r: (HEMIS.index(r["hemisphere"]), r["index"]))
    return ParsedAtlas(labels, ordered)


# ---------------------------------------------------------------- build

def _check_outdir(outdir: Path) -> None:
    if not os.path.lexists(outdir):
        return
    if outdir.is_symlink() or not outdir.is_dir():
        raise FslrError(f"{outdir} exists and is not a folder")
    if any(outdir.iterdir()):
        raise FslrError(f"{outdir} is not empty; choose a new folder (nothing is deleted)")


def _citation(source: Source) -> str:
    c = source.citation
    return f"{c.text} (doi:{c.doi})" if c.doi else c.text


def _manifest(created: str, complete: bool, sources: dict[str, Source]) -> dict:
    return {
        "layout_version": LAYOUT_VERSION, "demo": False, "complete": complete, "created": created,
        "sources": {k: {"version": s.version, "files": {f.filename: f.sha256 for f in source_files(s)}}
                    for k, s in sorted(sources.items())},
        "tools": {"mentisphere-pipeline": tool_version("mentisphere-pipeline"),
                  "numpy": tool_version("numpy"), "nibabel": tool_version("nibabel")},
    }


def build_fslr(outdir: Path, sources_dir: Path, manifest: list[Source], created: str | None = None,
               spec: FslrSpec = REAL_SPEC) -> dict:
    """Check the source files, then write the fsLR dataset under `outdir`; returns the catalog."""
    outdir = Path(outdir)
    created_value = resolve_created(created, env_name=None)
    by_key = {s.key: s for s in manifest}
    needed: dict[str, Source] = {}
    volume_sources = {v.source for v in spec.volumes}
    for key in [spec.surface_source, *dict.fromkeys(a.source for a in [*spec.atlases, *spec.volumes])]:
        if key not in by_key:
            raise SourceError(f"the manifest has no source {key!r}")
        source = by_key[key]
        try:
            assert_buildable(source)
        except SourceError as exc:
            raise SourceError(f"source {key} cannot be built: {exc}") from exc
        space = CATALOG_SPACE if key in volume_sources else TEMPLATE
        if source.space is None or source.space.value != space:
            raise SourceError(f"source {key} is not in space {space}")
        needed[key] = source
    wanted = [(spec.surface_source, spec.surface_filename(h, s)) for h in HEMIS for s in SURFACES]
    wanted += [(a.source, filename) for a in spec.atlases for filename in a.filenames]
    wanted += [(v.source, filename) for v in spec.volumes for filename in v.filenames]
    for key, filename in wanted:
        if filename not in {f.filename for f in source_files(needed[key])}:
            raise SourceError(f"the manifest does not list {filename} for source {key}")
    raw = read_source_files(needed, sources_dir)

    surfaces: dict[tuple[str, str], Surface] = {}
    for h in HEMIS:
        for s in SURFACES:
            name = spec.surface_filename(h, s)
            surfaces[(h, s)] = parse_surface(raw[(spec.surface_source, name)], h, s, spec, name)
        base = surfaces[(h, "midthickness")].triangles
        for s in SURFACES:
            if not np.array_equal(surfaces[(h, s)].triangles, base):
                raise FslrError(f"the {s} and midthickness {h} surfaces have different triangles")
    atlases = {a.key: parse_atlas(raw[(a.source, a.filename)], a, spec,
                                  raw[(a.source, a.glossary)] if a.glossary else None)
               for a in spec.atlases}
    volumes = {v.key: parse_volume_atlas(*(raw[(v.source, name)] for name in v.filenames), v)
               for v in spec.volumes}
    keys = [a.key for a in [*spec.atlases, *spec.volumes]]
    if len(set(keys)) != len(keys):
        raise FslrError("duplicate atlas key")
    _check_outdir(outdir)

    write_json(outdir / "build-manifest.json", _manifest(created_value, False, needed))
    base = outdir / "surfaces" / TEMPLATE
    for (h, s), surf in surfaces.items():
        write_glb(base / f"{h}.{s}.glb", surf.coords, surf.triangles, "mentisphere-pipeline build-fslr")
        (base / f"{h}.{s}.coords.bin").write_bytes(np.ascontiguousarray(surf.coords, dtype="<f4").tobytes())
    mid = {h: surfaces[(h, "midthickness")].coords.astype(np.float64) for h in HEMIS}
    catalog_atlases, regions = [], []
    for a in spec.atlases:
        parsed, source = atlases[a.key], needed[a.source]
        write_json(outdir / "labels" / a.key / "table.json", parsed.rows)
        for h in HEMIS:
            path = outdir / "labels" / a.key / TEMPLATE / f"{h}.labels.bin"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(parsed.labels[h].tobytes())
        for row in parsed.rows:
            h = row["hemisphere"]
            sel = parsed.labels[h] == row["index"]
            regions.append({**{k: row[k] for k in ("id", "label", "index", "name", "hemisphere")},
                            "atlas": a.key, "space": CATALOG_SPACE,
                            "centroid": [round(float(x), 4) for x in mid[h][sel].mean(axis=0)],
                            "n_vertices": int(sel.sum()), "n_voxels": None})
        catalog_atlases.append({"key": a.key, "name": source.name + a.detail, "kind": "surface",
                                "template": TEMPLATE, "space": CATALOG_SPACE,
                                "citation": _citation(source), "license": source.license.name})
    for v in spec.volumes:
        source = needed[v.source]
        regions += write_volume_atlas(outdir, v, volumes[v.key], CATALOG_SPACE, "mentisphere-pipeline build-fslr")
        catalog_atlases.append({"key": v.key, "name": source.name, "kind": "volume", "template": None,
                                "space": CATALOG_SPACE, "citation": _citation(source),
                                "license": source.license.name})
    write_json(outdir / "catalog.json", {"layout_version": LAYOUT_VERSION, "demo": False,
                                         "atlases": catalog_atlases, "regions": regions})
    write_json(outdir / "build-manifest.json", _manifest(created_value, True, needed))
    return {"atlases": catalog_atlases, "regions": regions}
