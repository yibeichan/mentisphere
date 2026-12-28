# SPDX-License-Identifier: Apache-2.0
import json
import re
from dataclasses import replace

import nibabel as nib
import numpy as np
import pytest
from fslr_fixtures import (
    FACES, MEDIAL, N, SPEC, STRUCTURES, UNIT, color, dlabel_bytes, group, hcp_parts,
    hcp_table, make_files, make_sources, surface_arrays,
)

from mentisphere_pipeline.cli import main
from mentisphere_pipeline.fslr import REAL_SPEC, FslrError, _full_name, build_fslr
from mentisphere_pipeline.sources import SourceError

CREATED = "2026-01-01T00:00:00Z"


def build(tmp_path, out="out", **kw):
    sources_dir = tmp_path / "src"
    files = make_files(sources_dir, **kw)
    outdir = tmp_path / out
    return outdir, build_fslr(outdir, sources_dir, make_sources(files), created=CREATED, spec=SPEC)


def build_with_files(tmp_path, **kw):
    return build(tmp_path, **kw)[1]


def read_labels(out, atlas, hemi):
    return np.fromfile(out / "labels" / atlas / "fsLR-32k" / f"{hemi}.labels.bin", "<i4")


@pytest.fixture
def built(tmp_path):
    return build(tmp_path)


def test_real_spec_numbers():
    assert (REAL_SPEC.n_vertices, REAL_SPEC.n_triangles) == (32492, 64980)
    assert {a.key: a.per_hemi for a in REAL_SPEC.atlases} == {
        "hcpmmp1": 180, "schaefer100-7": 50, "schaefer100-17": 50, "schaefer400-7": 200,
        "schaefer400-17": 200}


def test_fixture_dlabel_is_one_nibabel_load_refuses(tmp_path):
    path = tmp_path / "x.dlabel.nii"
    path.write_bytes(dlabel_bytes(hcp_table(), hcp_parts()))
    with pytest.raises(Exception, match="zooms"):
        nib.load(path)


def test_layout_manifest_and_catalog(built):
    out, catalog = built
    manifest = json.loads((out / "build-manifest.json").read_text())
    assert manifest["demo"] is False and manifest["complete"] is True and manifest["created"] == CREATED
    assert set(manifest["sources"]) == {"surf-src", "hcp-src", "sch-src"}
    assert len(manifest["sources"]["surf-src"]["files"]) == 6
    assert set(manifest["tools"]) == {"mentisphere-pipeline", "numpy", "nibabel"}
    for hemi in "LR":
        for surface in ("midthickness", "inflated", "veryinflated"):
            base = out / "surfaces" / "fsLR-32k" / f"{hemi}.{surface}"
            assert (out / "surfaces" / "fsLR-32k" / f"{hemi}.{surface}.glb").is_file()
            assert len(np.fromfile(f"{base}.coords.bin", "<f4")) == N * 3
    cat = json.loads((out / "catalog.json").read_text())
    assert cat["demo"] is False and cat["layout_version"] == 0
    assert [a["key"] for a in cat["atlases"]] == ["hcp", "sch"]
    hcp, sch = cat["atlases"]
    assert hcp["space"] == "MNI152NLin6Asym" and hcp["template"] == "fsLR-32k" and hcp["kind"] == "surface"
    assert hcp["license"] == "Test terms" and hcp["citation"] == "Author (hcp-src) Title (doi:10.1000/test)"
    assert hcp["name"] == "Source hcp-src" and sch["name"] == "Source sch-src, 4 parcels"
    assert len(cat["regions"]) == 6 + 4
    for region in cat["regions"]:
        assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9][A-Za-z0-9._-]*", region["id"])
        assert region["space"] == "MNI152NLin6Asym" and region["n_voxels"] is None


def test_labels_are_placed_by_the_files_vertex_indices(built):
    out, _ = built
    for hemi, base in (("L", 3), ("R", 0)):
        labels = read_labels(out, "hcp", hemi)
        assert labels.shape == (N,)
        want = np.array([0 if MEDIAL[v] else base + 1 + group(v, 3) for v in range(N)])
        assert np.array_equal(labels, want)
    for hemi, base in (("L", 0), ("R", 2)):
        want = np.array([0 if MEDIAL[v] else base + 1 + group(v, 2) for v in range(N)])
        assert np.array_equal(read_labels(out, "sch", hemi), want)


def test_tables_keep_file_indices_names_and_colors(built):
    out, _ = built
    rows = json.loads((out / "labels" / "hcp" / "table.json").read_text())
    assert [(r["index"], r["label"], r["hemisphere"]) for r in rows] == [
        (4, "L_A1", "L"), (5, "L_A2", "L"), (6, "L_A3", "L"),
        (1, "R_A1", "R"), (2, "R_A2", "R"), (3, "R_A3", "R")]
    first = rows[0]
    assert first["id"] == "hcp:L_A1" and first["name"] == "A1 (L)"
    assert first["color"] == "#" + "".join(f"{round(c * 255):02x}" for c in color(3)[:3])
    sch = json.loads((out / "labels" / "sch" / "table.json").read_text())
    assert [(r["index"], r["label"], r["name"]) for r in sch[:2]] == [
        (1, "LH_Vis_1", "Vis 1 (L)"), (2, "LH_Vis_2", "Vis 2 (L)")]
    assert [r["hemisphere"] for r in sch] == ["L", "L", "R", "R"]


def test_catalog_centroids_and_counts_follow_the_arrays(built):
    out, catalog = built
    mid = {h: np.fromfile(out / "surfaces" / "fsLR-32k" / f"{h}.midthickness.coords.bin", "<f4").reshape(-1, 3)
           for h in "LR"}
    for region in catalog["regions"]:
        sel = read_labels(out, region["atlas"], region["hemisphere"]) == region["index"]
        assert region["n_vertices"] == int(sel.sum()) > 0
        assert region["centroid"] == [round(float(x), 4) for x in mid[region["hemisphere"]][sel].astype(np.float64).mean(axis=0)]
    left = [r for r in catalog["regions"] if r["hemisphere"] == "L"]
    assert all(r["centroid"][0] < 0 for r in left)


def test_output_is_deterministic(tmp_path):
    files = make_files(tmp_path / "src")
    for name in ("a", "b"):
        build_fslr(tmp_path / name, tmp_path / "src", make_sources(files), created=CREATED, spec=SPEC)
    a, b = tmp_path / "a", tmp_path / "b"
    names = sorted(p.relative_to(a).as_posix() for p in a.rglob("*") if p.is_file())
    assert len(names) == 20
    assert names == sorted(p.relative_to(b).as_posix() for p in b.rglob("*") if p.is_file())
    for name in names:
        assert (a / name).read_bytes() == (b / name).read_bytes(), name


def test_surface_glb_matches_coords(built):
    out, _ = built
    data = (out / "surfaces" / "fsLR-32k" / "L.inflated.glb").read_bytes()
    coords = np.fromfile(out / "surfaces" / "fsLR-32k" / "L.inflated.coords.bin", "<f4").reshape(-1, 3)
    assert coords.tobytes() in data
    assert np.ascontiguousarray(FACES, "<u4").tobytes() in data
    assert b"build-fslr" in data
    assert np.allclose(coords, surface_arrays("L", "inflated")[0])
    assert UNIT.shape[0] == N


# ------------------------------------------------------------------ output folder

def test_refuses_a_non_empty_outdir_and_changes_nothing(tmp_path):
    files = make_files(tmp_path / "src")
    out = tmp_path / "out"
    out.mkdir()
    (out / "keep.txt").write_text("mine")
    with pytest.raises(FslrError, match="not empty"):
        build_fslr(out, tmp_path / "src", make_sources(files), created=CREATED, spec=SPEC)
    assert sorted(p.name for p in out.iterdir()) == ["keep.txt"]
    (out / "keep.txt").unlink()
    build_fslr(out, tmp_path / "src", make_sources(files), created=CREATED, spec=SPEC)  # empty is fine
    with pytest.raises(FslrError, match="not empty"):
        build_fslr(out, tmp_path / "src", make_sources(files), created=CREATED, spec=SPEC)


def test_provisional_manifest_first_and_complete_last(tmp_path, monkeypatch):
    import mentisphere_pipeline.fslr as module
    files = make_files(tmp_path / "src")
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(module, "write_glb", boom)
    out = tmp_path / "out"
    with pytest.raises(OSError):
        build_fslr(out, tmp_path / "src", make_sources(files), created=CREATED, spec=SPEC)
    manifest = json.loads((out / "build-manifest.json").read_text())
    assert manifest["complete"] is False and manifest["demo"] is False
    assert not (out / "catalog.json").exists()


def test_failed_checks_write_nothing(tmp_path):
    files = make_files(tmp_path / "src")
    bad = replace(SPEC, n_triangles=SPEC.n_triangles + 1)
    with pytest.raises(FslrError):
        build_fslr(tmp_path / "out", tmp_path / "src", make_sources(files), spec=bad)
    assert not (tmp_path / "out").exists()


# ------------------------------------------------------------------ gate and checksums

def test_license_gate_runs_for_every_source(tmp_path):
    files = make_files(tmp_path / "src")
    for key in ("surf-src", "hcp-src", "sch-src"):
        sources = make_sources(files, **{key: {"license.local_use": False}})
        with pytest.raises(SourceError, match=f"source {key} cannot be built: local use"):
            build_fslr(tmp_path / f"o-{key}", tmp_path / "src", sources, spec=SPEC)


def test_missing_checksum_names_the_file(tmp_path):
    files = make_files(tmp_path / "src")
    sources = make_sources(files)
    sources[0].acquisition.files[1].sha256 = None
    with pytest.raises(SourceError, match=re.escape(sources[0].acquisition.files[1].filename)):
        build_fslr(tmp_path / "out", tmp_path / "src", sources, spec=SPEC)


def test_manifest_must_list_the_files_and_sources(tmp_path):
    files = make_files(tmp_path / "src")
    with pytest.raises(SourceError, match="no source 'hcp-src'"):
        build_fslr(tmp_path / "o", tmp_path / "src", [s for s in make_sources(files) if s.key != "hcp-src"], spec=SPEC)
    sources = make_sources(files)
    del sources[0].acquisition.files[0]
    with pytest.raises(SourceError, match="does not list"):
        build_fslr(tmp_path / "o", tmp_path / "src", sources, spec=SPEC)
    with pytest.raises(SourceError, match="not in space"):
        build_fslr(tmp_path / "o", tmp_path / "src", make_sources(files, **{"hcp-src": {"space": "fsaverage"}}), spec=SPEC)


def test_missing_file_names_path_and_instructions_url(tmp_path):
    files = make_files(tmp_path / "src")
    (tmp_path / "src" / "hcp-src" / "hcp.dlabel.nii").unlink()
    with pytest.raises(FslrError, match=r"hcp\.dlabel\.nii.*https://example\.org/how"):
        build_fslr(tmp_path / "out", tmp_path / "src", make_sources(files), spec=SPEC)


def test_altered_file_is_refused_before_parsing(tmp_path):
    files = make_files(tmp_path / "src")
    sources = make_sources(files)
    path = tmp_path / "src" / "surf-src" / SPEC.surface_filename("L", "inflated")
    path.write_bytes(b"not a gifti file at all")
    with pytest.raises(FslrError, match="sha256 is .*altered"):
        build_fslr(tmp_path / "out", tmp_path / "src", sources, spec=SPEC)
    assert not (tmp_path / "out").exists()


def test_symlinked_source_file_refused(tmp_path):
    files = make_files(tmp_path / "src")
    path = tmp_path / "src" / "hcp-src" / "hcp.dlabel.nii"
    other = tmp_path / "other.nii"
    other.write_bytes(path.read_bytes())
    path.unlink()
    path.symlink_to(other)
    with pytest.raises(FslrError, match="not a regular file"):
        build_fslr(tmp_path / "out", tmp_path / "src", make_sources(files), spec=SPEC)


# ------------------------------------------------------------------ surface checks

def swapped(hemi_to_change, surface_to_change, **change):
    def mutate(hemi, surface, coords, tris, structure, geometric):
        if (hemi, surface) == (hemi_to_change, surface_to_change):
            coords = change.get("coords", lambda c: c)(coords)
            tris = change.get("tris", lambda t: t)(tris)
            structure = change.get("structure", structure)
            geometric = change.get("geometric", geometric)
        return coords, tris, structure, geometric
    return mutate


def nonfinite(c):
    c = c.copy()
    c[3, 1] = np.nan
    return c


def other_triangle(t):
    t = t.copy()
    t[0] = t[0][::-1]
    return t


def out_of_range(t):
    t = t.copy()
    t[0, 0] = N
    return t


@pytest.mark.parametrize(
    "mutate,message",
    [
        (swapped("L", "midthickness", structure="CortexRight"), "AnatomicalStructurePrimary"),
        (swapped("R", "inflated", structure="CortexLeft"), "AnatomicalStructurePrimary"),
        (swapped("L", "inflated", geometric="Anatomical"), "GeometricType"),
        (swapped("R", "veryinflated", geometric="Inflated"), "GeometricType"),
        (swapped("L", "midthickness", coords=lambda c: c + [60.0, 0, 0]), "wrong side"),
        (swapped("R", "inflated", coords=lambda c: c - [80.0, 0, 0]), "wrong side"),
        (swapped("L", "veryinflated", coords=nonfinite), "non-finite"),
        (swapped("R", "inflated", tris=other_triangle), "different triangles"),
        (swapped("L", "midthickness", tris=out_of_range), "outside"),
        (swapped("L", "midthickness", coords=lambda c: c[:-1], tris=lambda t: t[t.max(axis=1) < N - 1][:0]), "vertices"),
    ],
)
def test_surface_checks(tmp_path, mutate, message):
    with pytest.raises(FslrError, match=message):
        build_with_files(tmp_path, surf_mutate=mutate)
    assert not (tmp_path / "out").exists()


def test_triangle_count_checked(tmp_path):
    files = make_files(tmp_path / "src")
    with pytest.raises(FslrError, match="triangles, expected"):
        build_fslr(tmp_path / "out", tmp_path / "src", make_sources(files),
                   spec=replace(SPEC, n_triangles=SPEC.n_triangles - 1))


def test_vertex_count_checked(tmp_path):
    files = make_files(tmp_path / "src")
    with pytest.raises(FslrError, match="vertices, expected"):
        build_fslr(tmp_path / "out", tmp_path / "src", make_sources(files),
                   spec=replace(SPEC, n_vertices=SPEC.n_vertices + 1))


# ------------------------------------------------------------------ atlas checks

def fail_with(tmp_path, message, **kw):
    with pytest.raises(FslrError, match=message):
        build_with_files(tmp_path, **kw)
    assert not (tmp_path / "out").exists()


def test_left_labels_on_the_right_hemisphere_refused(tmp_path):
    # the right structure carries the L_ parcels and the left one the R_ parcels
    parts = hcp_parts()
    swapped_parts = [(parts[1][0], parts[1][1], parts[0][2]), (parts[0][0], parts[0][1], parts[1][2])]
    fail_with(tmp_path, "other hemisphere", hcp=dlabel_bytes(hcp_table(), swapped_parts))


def test_one_label_in_the_wrong_hemisphere_refused(tmp_path):
    (rs, rv, rx), (ls, lv, lx) = hcp_parts()
    rx = rx.copy()
    rx[0] = 5  # an L_ label index among the right-hemisphere vertices
    fail_with(tmp_path, r"holds label 5 \(L_A2\)", hcp=dlabel_bytes(hcp_table(), [(rs, rv, rx), (ls, lv, lx)]))


def test_left_first_and_right_first_numbering_both_work(tmp_path):
    left_first = dlabel_bytes(hcp_table(), hcp_parts(right_first=False))
    out, _ = build(tmp_path, hcp=left_first)
    want = np.array([0 if MEDIAL[v] else 4 + group(v, 3) for v in range(N)])
    assert np.array_equal(read_labels(out, "hcp", "L"), want)


def test_labels_follow_vertex_indices_not_file_position(tmp_path):
    # the same labels listed in the opposite vertex order give the same label arrays
    ref, _ = build(tmp_path, out="ref")
    reversed_parts = [(s, v[::-1], x[::-1]) for s, v, x in hcp_parts()]
    two, _ = build(tmp_path, out="two", hcp=dlabel_bytes(hcp_table(), reversed_parts))
    for hemi in "LR":
        assert np.array_equal(read_labels(ref, "hcp", hemi), read_labels(two, "hcp", hemi))


def test_unknown_label_refused(tmp_path):
    (rs, rv, rx), (ls, lv, lx) = hcp_parts()
    rx = rx.copy()
    rx[1] = 99
    fail_with(tmp_path, "uses label 99", hcp=dlabel_bytes(hcp_table(), [(rs, rv, rx), (ls, lv, lx)]))


def test_negative_label_index_refused(tmp_path):
    table = hcp_table()
    table[-1] = table.pop(1)
    (rs, rv, rx), (ls, lv, lx) = hcp_parts()
    fail_with(tmp_path, "label index -1 is not a positive",
              hcp=dlabel_bytes(table, [(rs, rv, np.where(rx == 1, -1, rx)), (ls, lv, lx)]))


def test_empty_parcel_refused(tmp_path):
    (rs, rv, rx), (ls, lv, lx) = hcp_parts()
    fail_with(tmp_path, "has no vertex", hcp=dlabel_bytes(hcp_table(), [(rs, rv, np.where(rx == 3, 1, rx)), (ls, lv, lx)]))


def test_parcel_count_per_hemisphere_checked(tmp_path):
    files = make_files(tmp_path / "src")
    spec = replace(SPEC, atlases=(replace(SPEC.atlases[0], per_hemi=4), SPEC.atlases[1]))
    with pytest.raises(FslrError, match="3 L parcels in the label table, expected 4"):
        build_fslr(tmp_path / "out", tmp_path / "src", make_sources(files), spec=spec)


def test_table_with_an_extra_parcel_refused(tmp_path):
    table = hcp_table()
    table[7] = ("L_A4_ROI", color(7))
    fail_with(tmp_path, "4 L parcels", hcp=dlabel_bytes(table, hcp_parts()))


def test_duplicate_label_refused(tmp_path):
    table = hcp_table()
    table[5] = ("L_A1_ROI", color(5))
    fail_with(tmp_path, "duplicate label", hcp=dlabel_bytes(table, hcp_parts()))


@pytest.mark.parametrize("name", ["A1_ROI", "L_A1", "X_A1_ROI", "L__ROI", "L_A 1_ROI", "L_A:1_ROI"])
def test_bad_label_names_refused(tmp_path, name):
    table = hcp_table()
    table[4] = (name, color(4))
    fail_with(tmp_path, "label|region id", hcp=dlabel_bytes(table, hcp_parts()))


def test_non_integer_values_refused(tmp_path):
    (rs, rv, rx), (ls, lv, lx) = hcp_parts()
    rx = rx.astype(float)
    rx[0] += 0.5
    fail_with(tmp_path, "not integers", hcp=dlabel_bytes(hcp_table(), [(rs, rv, rx), (ls, lv, lx)]))


def test_repeated_vertex_index_refused(tmp_path):
    (rs, rv, rx), (ls, lv, lx) = hcp_parts()
    rv = rv.copy()
    rv[1] = rv[0]
    fail_with(tmp_path, "repeated or out of range", hcp=dlabel_bytes(hcp_table(), [(rs, rv, rx), (ls, lv, lx)]))


def test_wrong_surface_vertex_count_in_cifti_refused(tmp_path):
    fail_with(tmp_path, "surface vertices, expected", hcp=dlabel_bytes(hcp_table(), hcp_parts(), nvertex=N + 5))


def test_only_the_two_cortices_allowed(tmp_path):
    one = hcp_parts()[:1]
    fail_with(tmp_path, "exactly the left and right cortex", hcp=dlabel_bytes(hcp_table(), one))
    volume = nib.cifti2.BrainModelAxis.from_mask(np.ones((2, 2, 2), bool), "CIFTI_STRUCTURE_THALAMUS_LEFT", np.eye(4))
    both = nib.cifti2.BrainModelAxis.from_surface(hcp_parts()[0][1], N, STRUCTURES["R"]) + volume
    raw = bytearray(nib.Cifti2Image(np.ones((1, len(both)), np.float32),
                                    (nib.cifti2.LabelAxis(["m"], [hcp_table()]), both)).to_bytes())
    raw[104:168] = bytes(64)
    fail_with(tmp_path, "exactly the left and right cortex", hcp=bytes(raw))


def test_schaefer_like_zero_medial_wall_is_unlabeled(built):
    out, _ = built
    labels = read_labels(out, "sch", "L")
    assert (labels[MEDIAL] == 0).all() and (labels[~MEDIAL] > 0).all()


def test_cifti_without_zero_pixdim_also_reads(tmp_path):
    build(tmp_path, hcp=dlabel_bytes(hcp_table(), hcp_parts(), zero_pixdim=False))


def test_truncated_data_refused(tmp_path):
    raw = dlabel_bytes(hcp_table(), hcp_parts())
    fail_with(tmp_path, "data section", hcp=raw[:-8])


# ------------------------------------------------------------------ command line

def test_cli_build_fslr_missing_file_names_url(tmp_path, capsys):
    from pathlib import Path
    manifest = Path(__file__).parents[1] / "sources.yaml"
    code = main(["build-fslr", str(tmp_path / "out"), "--sources-dir", str(tmp_path / "none"),
                 "--manifest", str(manifest)])
    assert code == 1
    err = capsys.readouterr().err
    assert "missing source file" in err and "S1200." in err and "balsa.wustl.edu/reference/show/pkXDZ" in err
    assert not (tmp_path / "out").exists()


def test_cli_build_fslr_gate_message(tmp_path, capsys):
    from pathlib import Path
    text = (Path(__file__).parents[1] / "sources.yaml").read_text()
    manifest = tmp_path / "sources.yaml"
    manifest.write_text(text.replace("local_use: true", "local_use: null", 1))
    assert main(["build-fslr", str(tmp_path / "out"), "--sources-dir", str(tmp_path),
                 "--manifest", str(manifest)]) == 1
    assert "local use" in capsys.readouterr().err


GLOSSARY = (b"Label Name,Network Name,Full Component Name\r\nNONE,None,None\r\n"
            b"7Networks_LH_Vis,visual,visual\n7Networks_RH_Vis,peripheral  visual ,striate cortex \n")


def build_with_glossary(tmp_path, raw):
    """The Schaefer-like atlas with a glossary file next to it in the same source."""
    sources_dir = tmp_path / "src"
    files = make_files(sources_dir)
    files[("sch-src", "words.csv")] = raw
    (sources_dir / "sch-src" / "words.csv").write_bytes(raw)
    hcp, sch = SPEC.atlases
    spec = replace(SPEC, atlases=(hcp, replace(sch, glossary="words.csv")))
    return build_fslr(tmp_path / "out", sources_dir, make_sources(files), created=CREATED, spec=spec)


def test_glossary_gives_full_words_and_leaves_ids_and_labels(tmp_path):
    catalog = build_with_glossary(tmp_path, GLOSSARY)
    want = [("sch:LH_Vis_1", "LH_Vis_1", "visual 1 (L)"), ("sch:LH_Vis_2", "LH_Vis_2", "visual 2 (L)"),
            ("sch:RH_Vis_1", "RH_Vis_1", "peripheral visual, striate cortex 1 (R)"),
            ("sch:RH_Vis_2", "RH_Vis_2", "peripheral visual, striate cortex 2 (R)")]
    assert [(r["id"], r["label"], r["name"]) for r in catalog["regions"] if r["atlas"] == "sch"] == want
    table = json.loads((tmp_path / "out" / "labels" / "sch" / "table.json").read_text())
    assert [(r["id"], r["label"], r["name"]) for r in table] == want
    assert next(r for r in catalog["regions"] if r["id"] == "hcp:L_A1")["name"] == "A1 (L)"


@pytest.mark.parametrize("raw, message", [
    (GLOSSARY.replace(b"7Networks_RH_Vis", b"7Networks_RH_Other"), "no entry for label '7Networks_RH_Vis_1'"),
    (GLOSSARY + b"7Networks_LH_Vis,visual,other\n", "repeated label '7Networks_LH_Vis'"),
    (GLOSSARY + b"7Networks_LH_X,visual\n", "row 5"),
    (GLOSSARY + b"7Networks_LH_X,visual, \n", "row 5"),
    (GLOSSARY.replace(b"Network Name", b"Net"), "unexpected header"),
    (b"", "unexpected header"),
    (GLOSSARY + b"\xff", "not a readable CSV"),
])
def test_unusable_glossary_refused(tmp_path, raw, message):
    with pytest.raises(FslrError, match=re.escape(message)):
        build_with_glossary(tmp_path, raw)
    assert not (tmp_path / "out").exists()


def test_label_without_a_number_takes_the_words_alone():
    assert _full_name("17Networks_LH_X_S2", {"17Networks_LH_X_S2": "somatomotor B, S2"}, "f") == "somatomotor B, S2"


def test_schaefer_atlases_use_the_glossary_of_their_network_count():
    for a in REAL_SPEC.atlases:
        want = f"Yeo2011_{a.key.split('-')[1]}networks_N1000.split_components.glossary.csv" if "-" in a.key else ""
        assert a.glossary == want
