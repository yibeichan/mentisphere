# SPDX-License-Identifier: Apache-2.0
"""Small synthetic stand-ins for the HCP surfaces and the dlabel files, built in code."""

import hashlib
from datetime import date
from pathlib import Path

import nibabel as nib
import numpy as np

from mentisphere_pipeline.demo import icosphere
from mentisphere_pipeline.fslr import AtlasDef, FslrSpec, SURFACES
from mentisphere_pipeline.sources import Source

UNIT, FACES = icosphere(1)  # 42 vertices, 80 triangles
N = len(UNIT)
SPEC = FslrSpec(
    n_vertices=N, n_triangles=len(FACES), surface_source="surf-src",
    atlases=(
        AtlasDef("hcp", "hcp-src", "hcp.dlabel.nii", per_hemi=3, suffix="_ROI"),
        AtlasDef("sch", "sch-src", "sch.dlabel.nii", per_hemi=2, detail=", 4 parcels",
                 prefix="7Networks_", hemi_prefix=("LH_", "RH_")),
    ),
)
# vertex order of the CIFTI brain models: not sorted, so the file's own order matters
ORDER = np.random.default_rng(0).permutation(N)
MEDIAL = np.arange(N) % 7 == 0  # vertices the HCP-like file leaves out and the Schaefer-like one sets to 0
HEMI_SHIFT = {"L": -30.0, "R": 30.0}
RADIUS = {"midthickness": 20.0, "inflated": 25.0, "veryinflated": 30.0}
GEOMETRIC = {"midthickness": "Anatomical", "inflated": "Inflated", "veryinflated": "VeryInflated"}
STRUCT = {"L": "CortexLeft", "R": "CortexRight"}


def surface_arrays(hemi, surface):
    coords = (UNIT * RADIUS[surface] + [HEMI_SHIFT[hemi], 0.0, 0.0]).astype(np.float32)
    return coords, FACES.astype(np.int32)


def gifti_bytes(coords, tris, structure, geometric):
    meta = nib.gifti.GiftiMetaData({"AnatomicalStructurePrimary": structure, "GeometricType": geometric})
    point = nib.gifti.GiftiDataArray(coords, intent="NIFTI_INTENT_POINTSET", datatype="NIFTI_TYPE_FLOAT32",
                                     meta=meta, coordsys=nib.gifti.GiftiCoordSystem(3, 3, np.eye(4)))
    tri = nib.gifti.GiftiDataArray(tris, intent="NIFTI_INTENT_TRIANGLE", datatype="NIFTI_TYPE_INT32")
    return nib.GiftiImage(darrays=[point, tri]).to_bytes()


def group(index, per_hemi):
    """The synthetic parcel (0-based) of vertex `index`."""
    return int(index) % per_hemi


def dlabel_bytes(table, parts, zero_pixdim=True, nvertex=N, data_dtype=np.float32):
    """A dlabel file. `parts` is a list of (structure, vertex indices, label values) in file order."""
    axes = [nib.cifti2.BrainModelAxis.from_surface(np.asarray(v), nvertex, structure)
            for structure, v, _ in parts]
    brain = axes[0]
    for ax in axes[1:]:
        brain = brain + ax
    values = np.concatenate([np.asarray(x) for _, _, x in parts]).astype(data_dtype)[None, :]
    labels = nib.cifti2.LabelAxis(["map"], [table])
    raw = bytearray(nib.Cifti2Image(values, (labels, brain)).to_bytes())
    if zero_pixdim:
        raw[104:168] = bytes(64)  # pixdim of the NIfTI-2 header, as in the HCP files
    return bytes(raw)


def color(i):
    return ((i * 37 % 256) / 255, (i * 91 % 256) / 255, (i * 13 % 256) / 255, 1.0)


def hcp_parts(right_first=True, swap=False):
    """HCP-like: medial wall absent; R labels 1..3, L labels 4..6 (R numbered first)."""
    base = {"L": 3, "R": 0}
    out = {}
    for hemi in "LR":
        verts = ORDER[~MEDIAL[ORDER]]
        out[hemi] = (STRUCTURES[hemi], verts, np.array([base[hemi] + 1 + group(v, 3) for v in verts]))
    order = ["R", "L"] if right_first else ["L", "R"]
    return [out[h] for h in order]


def hcp_table(per=3):
    t = {0: ("???", (1.0, 1.0, 1.0, 0.0))}
    for i in range(per):
        t[1 + i] = (f"R_A{i + 1}_ROI", color(i))
        t[1 + per + i] = (f"L_A{i + 1}_ROI", color(per + i))
    return t


def sch_parts():
    """Schaefer-like: every vertex present, 0 on the medial wall; L labels 1..2, R labels 3..4."""
    base = {"L": 0, "R": 2}
    parts = []
    for hemi in "LR":
        verts = ORDER
        vals = np.array([0 if MEDIAL[v] else base[hemi] + 1 + group(v, 2) for v in verts])
        parts.append((STRUCTURES[hemi], verts, vals))
    return parts


def sch_table():
    t = {0: ("???", (1.0, 1.0, 1.0, 0.0))}
    for i in range(2):
        t[1 + i] = (f"7Networks_LH_Vis_{i + 1}", color(10 + i))
        t[3 + i] = (f"7Networks_RH_Vis_{i + 1}", color(12 + i))
    return t


STRUCTURES = {"L": "CIFTI_STRUCTURE_CORTEX_LEFT", "R": "CIFTI_STRUCTURE_CORTEX_RIGHT"}


def make_files(sources_dir: Path, surf_mutate=None, hcp=None, sch=None):
    """Write the synthetic source files; returns {(source key, filename): bytes}."""
    files = {}
    for hemi in "LR":
        for surf in SURFACES:
            coords, tris = surface_arrays(hemi, surf)
            structure, geometric = STRUCT[hemi], GEOMETRIC[surf]
            if surf_mutate:
                coords, tris, structure, geometric = surf_mutate(hemi, surf, coords, tris, structure, geometric)
            files[("surf-src", SPEC.surface_filename(hemi, surf))] = gifti_bytes(coords, tris, structure, geometric)
    files[("hcp-src", "hcp.dlabel.nii")] = hcp or dlabel_bytes(hcp_table(), hcp_parts())
    files[("sch-src", "sch.dlabel.nii")] = sch or dlabel_bytes(sch_table(), sch_parts())
    for (key, name), raw in files.items():
        path = sources_dir / key / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    return files


def make_sources(files, **overrides):
    """Manifest entries for the synthetic files (checksums from the bytes in `files`)."""
    by_key: dict[str, list] = {}
    for (key, name), raw in files.items():
        by_key.setdefault(key, []).append({"filename": name, "sha256": hashlib.sha256(raw).hexdigest()})
    out = []
    for key, items in by_key.items():
        data = {
            "key": key, "kind": "atlas", "name": f"Source {key}", "version": "v1", "space": "fsLR-32k",
            "license": {"name": "Test terms", "url": "https://example.org/l", "local_use": True,
                        "copy_between_own_machines": True, "redistribute": True,
                        "attribution": "Credit", "audited": date(2026, 11, 16)},
            "citation": {"text": f"Author ({key}) Title", "doi": "10.1000/test"},
            "acquisition": {"mode": "manual", "instructions_url": "https://example.org/how", "files": items},
        }
        for path, value in overrides.get(key, {}).items():
            node = data
            *head, last = path.split(".")
            for part in head:
                node = node[part]
            node[last] = value
        out.append(Source.model_validate(data))
    return out
