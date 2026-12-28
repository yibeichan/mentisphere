# SPDX-License-Identifier: Apache-2.0
"""build-fslr with a volume atlas, on a small synthetic label volume."""

import gzip
import json
from dataclasses import replace

import nibabel as nib
import numpy as np
import pytest
from fslr_fixtures import SPEC, make_files, make_sources

from mentisphere_pipeline.fslr import REAL_SPEC, FslrError, build_fslr
from mentisphere_pipeline.sources import SourceError
from mentisphere_pipeline.volume import VolumeDef, colors

CREATED = "2026-01-01T00:00:00Z"
SHAPE = (9, 8, 7)
AFFINE = ((-2.0, 0.0, 0.0, 8.0), (0.0, 2.0, 0.0, -8.0), (0.0, 0.0, 2.0, -6.0), (0.0, 0.0, 0.0, 1.0))
NAMES = ["A-m1-rh", "B-rh", "A-m1-lh", "B-lh"]
# voxel index boxes of labels 1..4; with this affine x = 8 - 2i, so i < 4 is the right side
BOXES = [((1, 3), (1, 4), (1, 4)), ((2, 4), (5, 7), (2, 3)), ((6, 8), (1, 4), (1, 4)), ((4, 6), (5, 7), (4, 6))]
VOLUME = VolumeDef("sub", "sub-src", "sub.nii", "names.txt", "centers.txt", shape=SHAPE, affine=AFFINE,
                   n_labels=4)
WITH_VOLUME = replace(SPEC, volumes=(VOLUME,))


def label_volume():
    data = np.zeros(SHAPE, np.float32)
    for index, box in enumerate(BOXES, start=1):
        data[tuple(slice(*b) for b in box)] = index
    return data


def nifti(data, affine=AFFINE, qform=None, codes=(2, 1)):
    img = nib.Nifti1Image(data, np.array(affine))
    img.set_sform(np.array(affine), code=codes[0])
    img.set_qform(np.array(affine if qform is None else qform), code=codes[1])
    return img.to_bytes()


def centers(data, n=4):
    """Mean voxel index of each label, rounded to a voxel, in mm."""
    out = []
    for index in range(1, n + 1):
        voxel = np.round(np.argwhere(data == index).mean(axis=0))
        out.append(" ".join(f"{x:g}" for x in np.array(AFFINE)[:3, :3] @ voxel + np.array(AFFINE)[:3, 3]))
    return ("\n".join(out) + "\n").encode()


def files_for(tmp_path, data=None, names=None, volume=None, center=None):
    files = make_files(tmp_path / "src")
    extra = {
        "sub.nii": volume or nifti(label_volume() if data is None else data),
        "names.txt": "\n".join(NAMES if names is None else names).encode(),  # no final newline
        "centers.txt": center or centers(label_volume()),
    }
    (tmp_path / "src" / "sub-src").mkdir(parents=True, exist_ok=True)
    for name, raw in extra.items():
        (tmp_path / "src" / "sub-src" / name).write_bytes(raw)
        files[("sub-src", name)] = raw
    return files


def sources_for(files, **overrides):
    overrides.setdefault("sub-src", {"space": "MNI152NLin6Asym"})
    return make_sources(files, **overrides)


def build(tmp_path, out="out", **kw):
    files = files_for(tmp_path, **kw)
    catalog = build_fslr(tmp_path / out, tmp_path / "src", sources_for(files), created=CREATED,
                         spec=WITH_VOLUME)
    return tmp_path / out, catalog


def refused(tmp_path, message, **kw):
    with pytest.raises(FslrError, match=message):
        build(tmp_path, **kw)
    assert not (tmp_path / "out").exists()


def test_real_spec_has_the_tian_atlas():
    (tian,) = REAL_SPEC.volumes
    assert (tian.key, tian.n_labels, tian.shape) == ("tians4", 54, (91, 109, 91))
    assert [row[:3] for row in tian.affine[:3]] == [(-2, 0, 0), (0, 2, 0), (0, 0, 2)]
    assert [row[3] for row in tian.affine[:3]] == [90, -126, -72]


def test_volume_table_meshes_and_catalog(tmp_path):
    out, catalog = build(tmp_path)
    packed = (out / "volumes/sub/MNI152NLin6Asym.nii.gz").read_bytes()
    assert packed[4:8] == bytes(4)  # no time stamp in the gzip header
    img = nib.Nifti1Image.from_bytes(gzip.decompress(packed))
    data = np.asanyarray(img.dataobj)
    assert data.dtype == np.int16 and np.array_equal(data, label_volume())
    assert np.array_equal(img.affine, AFFINE)
    assert (int(img.header["sform_code"]), int(img.header["qform_code"])) == (2, 1)
    assert img.header.get_xyzt_units()[0] == "mm"
    rows = json.loads((out / "labels/sub/table.json").read_text())
    assert [(r["index"], r["id"], r["name"], r["hemisphere"]) for r in rows] == [
        (3, "sub:A-m1-lh", "A-m1 (L)", "L"), (4, "sub:B-lh", "B (L)", "L"),
        (1, "sub:A-m1-rh", "A-m1 (R)", "R"), (2, "sub:B-rh", "B (R)", "R")]
    colour = {r["label"]: r["color"] for r in rows}
    assert colour["A-m1-lh"] == colour["A-m1-rh"] != colour["B-lh"] == colour["B-rh"]
    assert sorted(p.name for p in (out / "subcortex/sub").iterdir()) == sorted(f"{n}.glb" for n in NAMES)
    assert [a["key"] for a in catalog["atlases"]] == ["hcp", "sch", "sub"]
    atlas = catalog["atlases"][-1]
    assert (atlas["kind"], atlas["template"], atlas["space"]) == ("volume", None, "MNI152NLin6Asym")
    assert atlas["license"] == "Test terms" and atlas["citation"] == "Author (sub-src) Title (doi:10.1000/test)"
    regions = [r for r in catalog["regions"] if r["atlas"] == "sub"]
    assert [r["label"] for r in regions] == [r["label"] for r in rows]
    for region in regions:
        voxels = np.argwhere(data == region["index"])
        assert region["n_voxels"] == len(voxels) and region["n_vertices"] is None
        world = voxels @ np.array(AFFINE)[:3, :3].T + np.array(AFFINE)[:3, 3]
        assert region["centroid"] == [round(float(x), 4) for x in world.mean(axis=0)]
        glb = (out / "subcortex/sub" / f"{region['label']}.glb").read_bytes()
        length = int.from_bytes(glb[12:16], "little")
        accessor = json.loads(glb[20:20 + length])["accessors"][1]
        low, high = np.array(accessor["min"]), np.array(accessor["max"])
        assert (low < world.mean(axis=0)).all() and (world.mean(axis=0) < high).all()
        assert (np.abs(low - world.min(axis=0)) <= 2).all() and (np.abs(high - world.max(axis=0)) <= 2).all()
    manifest = json.loads((out / "build-manifest.json").read_text())
    assert set(manifest["sources"]["sub-src"]["files"]) == {"sub.nii", "names.txt", "centers.txt"}


def test_surface_files_do_not_depend_on_the_volume_atlas(tmp_path):
    with_volume, _ = build(tmp_path)
    files = make_files(tmp_path / "src")
    build_fslr(tmp_path / "plain", tmp_path / "src", make_sources(files), created=CREATED, spec=SPEC)
    plain = tmp_path / "plain"
    for path in plain.rglob("*"):
        if path.is_file() and path.name not in ("catalog.json", "build-manifest.json"):
            assert path.read_bytes() == (with_volume / path.relative_to(plain)).read_bytes(), path


def test_output_is_deterministic(tmp_path):
    a, _ = build(tmp_path, "a")
    b, _ = build(tmp_path, "b")
    names = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
    assert len(names) == 26
    for name in names:
        assert (a / name).read_bytes() == (b / name).read_bytes(), name


def test_wrong_checksum_refused(tmp_path):
    files = files_for(tmp_path)
    (tmp_path / "src/sub-src/names.txt").write_bytes("\n".join(NAMES[::-1]).encode())
    with pytest.raises(FslrError, match="sha256"):
        build_fslr(tmp_path / "out", tmp_path / "src", sources_for(files), spec=WITH_VOLUME)
    assert not (tmp_path / "out").exists()


def test_source_in_another_space_refused(tmp_path):
    files = files_for(tmp_path)
    with pytest.raises(SourceError, match="not in space MNI152NLin6Asym"):
        build_fslr(tmp_path / "out", tmp_path / "src",
                   sources_for(files, **{"sub-src": {"space": "MNI152NLin2009cAsym"}}), spec=WITH_VOLUME)
    assert not (tmp_path / "out").exists()


def test_not_a_nifti_refused(tmp_path):
    refused(tmp_path, "not a readable NIfTI", volume=b"nothing")


def test_wrong_grid_refused(tmp_path):
    refused(tmp_path, "grid is", data=label_volume()[:-1])


def test_wrong_affine_refused(tmp_path):
    flipped = np.array(AFFINE)
    flipped[0] = [2, 0, 0, -8]
    refused(tmp_path, "affine is", volume=nifti(label_volume(), affine=flipped))


def test_qform_that_disagrees_with_sform_refused(tmp_path):
    shifted = np.array(AFFINE)
    shifted[1, 3] += 2
    refused(tmp_path, "affine is", volume=nifti(label_volume(), qform=shifted))


@pytest.mark.parametrize("value,message", [
    (1.5, "not integers"), (np.nan, "not integers"), (5, "unknown label"), (-1, "unknown label")])
def test_bad_label_value_refused(tmp_path, value, message):
    data = label_volume()
    data[0, 0, 0] = value
    refused(tmp_path, message, data=data)


def test_label_without_voxels_refused(tmp_path):
    data = label_volume()
    data[data == 2] = 0
    refused(tmp_path, r"label 2 \(B-rh\) has no voxel", data=data)


@pytest.mark.parametrize("names,message", [
    (NAMES[:-1], "3 label names, expected 4"),
    (NAMES + ["C-lh"], "5 label names"),
    ([*NAMES[:3], "A-m1-lh"], "duplicate label name"),
    ([*NAMES[:3], "B-left"], "does not end in -lh or -rh"),
    ([*NAMES[:3], "-lh"], "not valid in a link|does not end"),
    ([*NAMES[:3], "B x-lh"], "not valid in a link"),
    ([*NAMES[:3], "B-lh "], "not valid in a link"),
    ([*NAMES[:3], "C-rh"], "1 L labels, expected 2"),
])
def test_bad_label_names_refused(tmp_path, names, message):
    refused(tmp_path, message, names=names)


def test_names_with_the_sides_swapped_refused(tmp_path):
    swapped = [n[:-3] + ("-lh" if n.endswith("-rh") else "-rh") for n in NAMES]
    refused(tmp_path, "does not match that side", names=swapped)


def test_one_voxel_on_the_other_side_refused(tmp_path):
    data = label_volume()
    data[6, 6, 6] = 2  # x = -4 in a label named -rh
    refused(tmp_path, "does not match that side", data=data)


def test_voxels_on_the_midline_are_allowed(tmp_path):
    data = label_volume()
    data[4, 5:7, 2] = 2  # x = 0, part of a -rh label
    build(tmp_path, data=data, center=centers(data))


def test_center_lines_in_another_order_than_the_volume_refused(tmp_path):
    lines = centers(label_volume()).decode().split("\n")
    refused(tmp_path, "is not the center of label 1",
            center="\n".join(lines[i] for i in (1, 0, 2, 3)).encode())


def test_names_reordered_on_one_side_only_refused(tmp_path):
    refused(tmp_path, "lines 1 and 3 name different structures", names=["B-rh", "A-m1-rh", "A-m1-lh", "B-lh"])


def test_center_one_voxel_off_refused(tmp_path):
    lines = centers(label_volume()).decode().split("\n")
    x, y, z = (float(v) for v in lines[0].split())
    lines[0] = f"{x:g} {y + 2:g} {z:g}"  # the next voxel along y
    refused(tmp_path, "is not the center of label 1", center="\n".join(lines).encode())


def test_label_wholly_on_the_midline_refused(tmp_path):
    data = label_volume()
    data[data == 2] = 0
    data[4, 5:7, 2] = 2  # every voxel at x = 0
    refused(tmp_path, "does not match that side", data=data, center=centers(data))


def test_affine_a_thousandth_of_a_millimeter_off_refused(tmp_path):
    moved = np.array(AFFINE)
    moved[2, 3] += 0.001
    refused(tmp_path, "affine is", volume=nifti(label_volume(), affine=moved))


def test_grid_is_checked_before_the_data_is_read(tmp_path):
    cut_short = nifti(label_volume()[:-1])[:400]  # a full header and almost no data
    refused(tmp_path, "grid is", volume=cut_short)


def test_truncated_data_is_refused_with_the_reason(tmp_path):
    refused(tmp_path, r"not a readable NIfTI-1 file: \w+", volume=nifti(label_volume())[:400])


@pytest.mark.parametrize("center,message", [
    (b"0 0 0\n" * 3, "three finite numbers"), (b"a b c\n" * 4, "three numbers"),
    (b"0 0\n" * 4, "three finite numbers"), (b"nan 0 0\n" * 4, "three finite numbers")])
def test_bad_center_file_refused(tmp_path, center, message):
    refused(tmp_path, message, center=center)


def test_colors_are_distinct_per_structure():
    names = [f"S{i}-{side}" for side in ("rh", "lh") for i in range(27)]
    out = colors(names)
    assert out[:27] == out[27:] and len(set(out)) == 27
    assert all(len(c) == 7 and int(c[1:], 16) >= 0 for c in out)
