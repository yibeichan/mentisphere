# SPDX-License-Identifier: Apache-2.0
"""Synthetic data folder following the shared layout (version 0), built in tmp_path."""
from __future__ import annotations

import json
from pathlib import Path

import nibabel as nib
import numpy as np
import pytest

# Vertices per hemisphere: (x, y, z, label index)
L_VERTS = [(-2, 0, 0, 1), (-2, 10, 0, 2), (-5, 0, 0, 0), (-20, 0, 0, 2)]
R_VERTS = [(2, 0, 0, 3), (2, 10, 0, 4), (5, 0, 0, 0), (-1, 30, 0, 4)]

SURF_TABLE = [
    {"index": 1, "label": "L_1", "id": "demo:L_1", "name": "Demo parcel 1", "hemisphere": "L", "color": "#112233"},
    {"index": 2, "label": "L_2", "id": "demo:L_2", "name": "Demo parcel 2", "hemisphere": "L", "color": "#112234"},
    {"index": 3, "label": "R_1", "id": "demo:R_1", "name": "Demo parcel 3", "hemisphere": "R", "color": "#112235"},
    {"index": 4, "label": "R_2", "id": "demo:R_2", "name": "Demo parcel 4", "hemisphere": "R", "color": "#112236"},
]
VOL_TABLE = [
    {"index": 2, "label": "V_2", "id": "demo-sub:V_2", "name": "Demo block 2", "hemisphere": None, "color": "#223344"},
    {"index": 7, "label": "V_7", "id": "demo-sub:V_7", "name": "Demo block 7", "hemisphere": None, "color": "#223345"},
]
VOL_AFFINE = np.array([[2.0, 0, 0, -10.0], [0, 3.0, 0, 20.0], [0, 0, 4.0, 5.0], [0, 0, 0, 1.0]])


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))


def build_demo(root: Path) -> Path:
    for hemi, verts in (("L", L_VERTS), ("R", R_VERTS)):
        arr = np.array(verts, dtype=float)
        d = root / "surfaces" / "demo-surf"
        d.mkdir(parents=True, exist_ok=True)
        arr[:, :3].astype("<f4").tofile(d / f"{hemi}.midthickness.coords.bin")
        ld = root / "labels" / "demo" / "demo-surf"
        ld.mkdir(parents=True, exist_ok=True)
        arr[:, 3].astype("<i4").tofile(ld / f"{hemi}.labels.bin")
    write_json(root / "labels" / "demo" / "table.json", SURF_TABLE)
    write_json(root / "labels" / "demo-sub" / "table.json", VOL_TABLE)
    vol = np.zeros((4, 5, 6), dtype=np.int16)
    vol[1, 2, 3] = 7
    vol[3, 1, 0] = 2
    vd = root / "volumes" / "demo-sub"
    vd.mkdir(parents=True)
    nib.save(nib.Nifti1Image(vol, VOL_AFFINE), vd / "demo.nii.gz")
    regions = []
    for atlas, table, space in (("demo", SURF_TABLE, "demo"), ("demo-sub", VOL_TABLE, "demo")):
        for row in table:
            regions.append({"id": row["id"], "atlas": atlas, "label": row["label"],
                            "index": row["index"], "name": row["name"],
                            "hemisphere": row["hemisphere"], "space": space,
                            "centroid": [0, 0, 0], "n_vertices": None, "n_voxels": None})
    write_json(root / "catalog.json", {
        "layout_version": 0, "demo": True, "complete": True,
        "atlases": [
            {"key": "demo", "name": "Demo surface atlas", "kind": "surface", "template": "demo-surf",
             "space": "demo", "citation": None, "license": None},
            {"key": "demo-sub", "name": "Demo volume atlas", "kind": "volume", "template": None,
             "space": "demo", "citation": None, "license": None},
        ],
        "regions": regions,
    })
    write_json(root / "build-manifest.json", {"layout_version": 0, "demo": True, "complete": True,
                                              "created": "2026-01-01T00:00:00Z", "sources": {}, "tools": {}})
    return root


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    return build_demo(tmp_path / "data")


def add_regions(root: Path, extra: list[dict]) -> None:
    cat = json.loads((root / "catalog.json").read_text())
    cat["regions"] += extra
    write_json(root / "catalog.json", cat)


def region(atlas: str, label: str, name: str, hemisphere=None, space="demo") -> dict:
    return {"id": f"{atlas}:{label}", "atlas": atlas, "label": label, "index": 99, "name": name,
            "hemisphere": hemisphere, "space": space, "centroid": [0, 0, 0],
            "n_vertices": None, "n_voxels": None}
