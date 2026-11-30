# SPDX-License-Identifier: Apache-2.0
import filecmp
import gzip
import json
import struct
from pathlib import Path

import nibabel as nib
import numpy as np
import pytest

from mentisphere_pipeline.cli import main

CREATED = "2026-01-01T00:00:00Z"


@pytest.fixture(scope="module")
def demo(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("demo")
    assert main(["build-demo", str(out), "--created", CREATED]) == 0
    return out


def read_glb(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    magic, version, length = struct.unpack("<III", data[:12])
    assert magic == 0x46546C67 and version == 2 and length == len(data)
    jlen, jtype = struct.unpack("<II", data[12:20])
    assert jtype == 0x4E4F534A
    gltf = json.loads(data[20:20 + jlen])
    blen, btype = struct.unpack("<II", data[20 + jlen:28 + jlen])
    assert btype == 0x004E4942
    return gltf, data[28 + jlen:28 + jlen + blen]


def glb_arrays(path: Path):
    gltf, binary = read_glb(path)
    acc_i, acc_p = gltf["accessors"]
    bv = gltf["bufferViews"]
    idx = np.frombuffer(binary, "<u4", acc_i["count"], bv[0]["byteOffset"])
    pos = np.frombuffer(binary, "<f4", acc_p["count"] * 3, bv[1]["byteOffset"]).reshape(-1, 3)
    return gltf, pos, idx.reshape(-1, 3)


def coords(demo, hemi, surface):
    raw = np.fromfile(demo / "surfaces" / "demo-surf" / f"{hemi}.{surface}.coords.bin", "<f4")
    assert raw.size % 3 == 0
    return raw.reshape(-1, 3)


def test_layout_files_and_lengths(demo):
    for name in ("build-manifest.json", "catalog.json"):
        assert (demo / name).is_file()
    for hemi in "LR":
        for surface in ("midthickness", "inflated"):
            c = coords(demo, hemi, surface)
            gltf, pos, idx = glb_arrays(demo / "surfaces" / "demo-surf" / f"{hemi}.{surface}.glb")
            assert len(c) == len(pos) > 100
            assert np.array_equal(c, pos)
            assert idx.max() == len(pos) - 1
        lab = np.fromfile(demo / "labels" / "demo" / "demo-surf" / f"{hemi}.labels.bin", "<i4")
        assert len(lab) == len(c)
        assert (lab == 0).any() and (lab != 0).any()
    assert (demo / "labels" / "demo" / "table.json").is_file()
    assert (demo / "labels" / "demo-sub" / "table.json").is_file()
    img = nib.load(demo / "volumes" / "demo-sub" / "demo.nii.gz")
    assert np.issubdtype(img.get_data_dtype(), np.integer)
    for row in json.loads((demo / "labels" / "demo-sub" / "table.json").read_text()):
        assert (demo / "subcortex" / "demo-sub" / f"{row['label']}.glb").is_file()


def test_manifest(demo):
    m = json.loads((demo / "build-manifest.json").read_text())
    assert m["layout_version"] == 0 and m["demo"] is True and m["created"] == CREATED
    c = json.loads((demo / "catalog.json").read_text())
    assert c["layout_version"] == 0 and c["demo"] is True


def test_table_catalog_consistency(demo):
    cat = json.loads((demo / "catalog.json").read_text())
    regions = {r["id"]: r for r in cat["regions"]}
    assert len(regions) == len(cat["regions"])
    stab = json.loads((demo / "labels" / "demo" / "table.json").read_text())
    vtab = json.loads((demo / "labels" / "demo-sub" / "table.json").read_text())
    for atlas, tab in (("demo", stab), ("demo-sub", vtab)):
        assert len({r["index"] for r in tab}) == len(tab)
        for r in tab:
            assert r["id"] == f"{atlas}:{r['label']}"
            assert r["index"] != 0
            assert r["name"].startswith("Demo ")
            assert r["hemisphere"] in ("L", "R", None)
            assert len(r["color"]) == 7 and r["color"][0] == "#"
            reg = regions[r["id"]]
            assert reg["index"] == r["index"] and reg["atlas"] == atlas
            assert reg["hemisphere"] == r["hemisphere"] and reg["space"] == "demo"
    assert len(regions) == len(stab) + len(vtab)
    # surface labels
    sidx = {r["index"]: r for r in stab}
    total = 0
    for hemi in "LR":
        lab = np.fromfile(demo / "labels" / "demo" / "demo-surf" / f"{hemi}.labels.bin", "<i4")
        used = set(np.unique(lab)) - {0}
        assert used and used <= set(sidx)
        assert all(sidx[i]["hemisphere"] == hemi for i in used)
        mid = coords(demo, hemi, "midthickness").astype(np.float64)
        for i in used:
            reg = regions[sidx[i]["id"]]
            assert reg["n_vertices"] == int((lab == i).sum())
            assert reg["n_voxels"] is None
            assert np.allclose(reg["centroid"], mid[lab == i].mean(axis=0), atol=1e-3)
            total += 1
    assert total == len(stab)
    # volume labels
    img = nib.load(demo / "volumes" / "demo-sub" / "demo.nii.gz")
    vol = np.asarray(img.dataobj)
    vidx = {r["index"]: r for r in vtab}
    assert set(np.unique(vol)) - {0} == set(vidx)
    for i, row in vidx.items():
        reg = regions[row["id"]]
        assert reg["n_voxels"] == int((vol == i).sum()) and reg["n_vertices"] is None
        ijk = np.argwhere(vol == i).mean(axis=0)
        assert np.allclose(reg["centroid"], nib.affines.apply_affine(img.affine, ijk), atol=1e-3)


def test_hemisphere_sign(demo):
    for surface in ("midthickness", "inflated"):
        assert (coords(demo, "L", surface)[:, 0] < 0).all()
        assert (coords(demo, "R", surface)[:, 0] > 0).all()
    img = nib.load(demo / "volumes" / "demo-sub" / "demo.nii.gz")
    vtab = json.loads((demo / "labels" / "demo-sub" / "table.json").read_text())
    vol = np.asarray(img.dataobj)
    for row in vtab:
        x = nib.affines.apply_affine(img.affine, np.argwhere(vol == row["index"]))[:, 0]
        if row["hemisphere"] == "L":
            assert (x < 0).all()
        elif row["hemisphere"] == "R":
            assert (x > 0).all()


def test_subcortex_meshes_are_closed_and_outward(demo):
    for blob in ("blob_1", "blob_2", "blob_3"):
        _, pos, tris = glb_arrays(demo / "subcortex" / "demo-sub" / f"{blob}.glb")
        edges = {}
        for t in tris:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                e = (int(t[a]), int(t[b]))
                edges[e] = edges.get(e, 0) + 1
        assert all(v == 1 for v in edges.values())
        assert all((b, a) in edges for a, b in edges)  # closed, consistently oriented
        p = pos.astype(np.float64)
        signed = np.einsum("ij,ij->i", p[tris[:, 0]], np.cross(p[tris[:, 1]], p[tris[:, 2]])).sum() / 6
        assert signed > 0  # outward normals


def test_glb_json_chunk(demo):
    gltf, pos, idx = glb_arrays(demo / "surfaces" / "demo-surf" / "L.inflated.glb")
    assert gltf["asset"]["version"] == "2.0"
    assert gltf["accessors"][1]["count"] == len(pos)
    assert np.allclose(gltf["accessors"][1]["min"], pos.min(axis=0))
    assert np.allclose(gltf["accessors"][1]["max"], pos.max(axis=0))
    assert gltf["buffers"][0]["byteLength"] == idx.size * 4 + pos.size * 4


def test_deterministic(demo, tmp_path):
    assert main(["build-demo", str(tmp_path), "--created", CREATED]) == 0
    mine = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*") if p.is_file())
    ref = sorted(p.relative_to(demo) for p in demo.rglob("*") if p.is_file())
    assert mine == ref and len(mine) == 18
    for rel in mine:
        assert (tmp_path / rel).read_bytes() == (demo / rel).read_bytes(), rel


def test_created_from_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("MENTI_DEMO_CREATED", "2030-02-03T04:05:06Z")
    assert main(["build-demo", str(tmp_path)]) == 0
    assert json.loads((tmp_path / "build-manifest.json").read_text())["created"] == "2030-02-03T04:05:06Z"


def test_nifti_gzip_has_no_timestamp(demo):
    raw = (demo / "volumes" / "demo-sub" / "demo.nii.gz").read_bytes()
    assert raw[:2] == b"\x1f\x8b" and raw[4:8] == b"\0\0\0\0"
    assert len(gzip.decompress(raw)) > 348


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_refuses_foreign_nonempty_folder(tmp_path, capsys):
    (tmp_path / "catalog.json").write_text('{"mine": true}')
    (tmp_path / "build-manifest.json").write_text('{"demo": false}')
    (tmp_path / "notes.txt").write_text("keep")
    before = snapshot(tmp_path)
    assert main(["build-demo", str(tmp_path), "--created", CREATED]) == 1
    assert "not a demo build" in capsys.readouterr().err
    assert snapshot(tmp_path) == before


def test_refuses_nonempty_folder_without_manifest(tmp_path):
    (tmp_path / "notes.txt").write_text("keep")
    before = snapshot(tmp_path)
    assert main(["build-demo", str(tmp_path)]) == 1
    assert snapshot(tmp_path) == before


def test_refuses_file_as_outdir(tmp_path):
    target = tmp_path / "f"
    target.write_text("x")
    assert main(["build-demo", str(target)]) == 1
    assert target.read_text() == "x"


def test_rebuild_into_existing_demo_folder(demo, tmp_path):
    assert main(["build-demo", str(tmp_path), "--created", CREATED]) == 0
    assert main(["build-demo", str(tmp_path), "--created", CREATED]) == 0
    assert snapshot(tmp_path) == snapshot(demo)


def test_new_and_empty_outdir_allowed(tmp_path):
    assert main(["build-demo", str(tmp_path / "a" / "b"), "--created", CREATED]) == 0
    (tmp_path / "empty").mkdir()
    assert main(["build-demo", str(tmp_path / "empty"), "--created", CREATED]) == 0


@pytest.mark.parametrize("bad", ["yesterday", "2026-13-01T00:00:00Z", ""])
def test_invalid_created_rejected(tmp_path, bad, capsys):
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", bad]) == 1
    assert "--created" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize("bad", ["", "not-a-date"])
def test_invalid_env_created_rejected(tmp_path, monkeypatch, bad, capsys):
    monkeypatch.setenv("MENTI_DEMO_CREATED", bad)
    out = tmp_path / "o"
    assert main(["build-demo", str(out)]) == 1
    assert "MENTI_DEMO_CREATED" in capsys.readouterr().err
    assert not out.exists()


def test_created_default_is_valid_iso(tmp_path, monkeypatch):
    from datetime import datetime
    monkeypatch.delenv("MENTI_DEMO_CREATED", raising=False)
    assert main(["build-demo", str(tmp_path)]) == 0
    datetime.fromisoformat(json.loads((tmp_path / "build-manifest.json").read_text())["created"])


def test_nifti_qform_matches_sform(demo):
    img = nib.load(demo / "volumes" / "demo-sub" / "demo.nii.gz")
    q, qcode = img.get_qform(coded=True)
    s, scode = img.get_sform(coded=True)
    assert qcode == 2 and scode == 2
    assert np.allclose(q, s, atol=1e-5)


def test_expected_paths_match_a_build(demo):
    from mentisphere_pipeline.demo import expected_paths
    actual = {p.relative_to(demo).as_posix() for p in demo.rglob("*")}
    assert actual == expected_paths()


def test_manifest_complete_flag(demo):
    assert json.loads((demo / "build-manifest.json").read_text())["complete"] is True


def test_extra_file_refused_and_untouched(demo, tmp_path, capsys):
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", CREATED]) == 0
    (out / "subcortex" / "demo-sub" / "blob_9.glb").write_bytes(b"x")
    (out / "surfaces" / "demo-surf" / "L.pial.glb").write_bytes(b"y")
    before = snapshot(out)
    assert main(["build-demo", str(out), "--created", CREATED]) == 1
    err = capsys.readouterr().err
    assert "blob_9.glb" in err and "L.pial.glb" in err
    assert snapshot(out) == before


def test_extra_directory_refused_and_untouched(tmp_path, capsys):
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", CREATED]) == 0
    (out / "labels" / "other-atlas").mkdir()
    assert main(["build-demo", str(out), "--created", CREATED]) == 1
    assert "labels/other-atlas" in capsys.readouterr().err
    assert (out / "labels" / "other-atlas").is_dir()


def test_error_lists_at_most_five_paths(tmp_path, capsys):
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", CREATED]) == 0
    for i in range(8):
        (out / f"extra{i}.txt").write_text("x")
    assert main(["build-demo", str(out), "--created", CREATED]) == 1
    err = capsys.readouterr().err
    assert err.count("extra") == 5 and "(8)" in err


def test_symlink_inside_is_foreign(tmp_path):
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", CREATED]) == 0
    target = tmp_path / "elsewhere"
    target.write_text("keep")
    (out / "labels" / "link").symlink_to(target)
    assert main(["build-demo", str(out), "--created", CREATED]) == 1
    assert target.read_text() == "keep"
    # a known path replaced by a symlink is foreign too
    (out / "labels" / "link").unlink()
    (out / "catalog.json").unlink()
    (out / "catalog.json").symlink_to(target)
    assert main(["build-demo", str(out), "--created", CREATED]) == 1


def test_interrupted_build_is_rebuildable(demo, tmp_path):
    out = tmp_path / "o"
    (out / "surfaces" / "demo-surf").mkdir(parents=True)
    (out / "surfaces" / "demo-surf" / "L.midthickness.glb").write_bytes(b"partial")
    (out / "build-manifest.json").write_text(json.dumps({"demo": True, "complete": False}))
    assert main(["build-demo", str(out), "--created", CREATED]) == 0
    assert snapshot(out) == snapshot(demo)


def test_provisional_manifest_written_first(tmp_path, monkeypatch):
    import mentisphere_pipeline.demo as d
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(d, "write_glb", boom)
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", CREATED]) == 1
    manifest = json.loads((out / "build-manifest.json").read_text())
    assert manifest["demo"] is True and manifest["complete"] is False
    assert not (out / "catalog.json").exists()
    monkeypatch.undo()
    assert main(["build-demo", str(out), "--created", CREATED]) == 0
    assert json.loads((out / "build-manifest.json").read_text())["complete"] is True


@pytest.mark.parametrize("bad", ["2026-01-01", "2026-01-01T00:00:00", "2026-01-01 12:30"])
def test_naive_created_rejected(tmp_path, bad, capsys):
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", bad]) == 1
    assert "timezone" in capsys.readouterr().err
    assert not out.exists()


def test_naive_env_created_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("MENTI_DEMO_CREATED", "2026-01-01T00:00:00")
    assert main(["build-demo", str(tmp_path / "o")]) == 1


@pytest.mark.parametrize("given,expected", [
    ("2026-01-01T05:30:00+05:30", "2026-01-01T00:00:00Z"),
    ("2026-01-01T00:00:00.123456Z", "2026-01-01T00:00:00Z"),
    ("2025-12-31T19:00:00-05:00", "2026-01-01T00:00:00Z"),
    ("2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00Z"),
])
def test_created_normalized_to_utc(tmp_path, given, expected):
    assert main(["build-demo", str(tmp_path / "o"), "--created", given]) == 0
    assert json.loads((tmp_path / "o" / "build-manifest.json").read_text())["created"] == expected


def test_dangling_symlink_outdir(tmp_path, capsys):
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "missing")
    assert main(["build-demo", str(link), "--created", CREATED]) == 1
    assert "symbolic link to a missing path" in capsys.readouterr().err
    assert not (tmp_path / "missing").exists()


def test_expected_file_that_is_a_directory_refused(tmp_path, capsys):
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", CREATED]) == 0
    (out / "catalog.json").unlink()
    (out / "catalog.json").mkdir()
    before = snapshot(out)
    assert main(["build-demo", str(out), "--created", CREATED]) == 1
    err = capsys.readouterr().err
    assert "catalog.json" in err and "did not write" in err
    assert snapshot(out) == before
    assert (out / "catalog.json").is_dir() and not any((out / "catalog.json").iterdir())


def test_expected_directory_that_is_a_file_refused(tmp_path, capsys):
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", CREATED]) == 0
    import shutil
    shutil.rmtree(out / "surfaces")
    (out / "surfaces").write_bytes(b"not a folder")
    before = snapshot(out)
    assert main(["build-demo", str(out), "--created", CREATED]) == 1
    err = capsys.readouterr().err
    assert "surfaces" in err and "did not write" in err
    assert snapshot(out) == before
    assert (out / "surfaces").read_bytes() == b"not a folder"


@pytest.mark.parametrize("bad", ["0001-01-01T00:00:00+05:00", "9999-12-31T23:59:59-05:00"])
def test_out_of_range_created_exits_cleanly(tmp_path, bad, capsys):
    out = tmp_path / "o"
    assert main(["build-demo", str(out), "--created", bad]) == 1
    assert "date range" in capsys.readouterr().err
    assert not out.exists()


def test_demo_atlas_license_is_spdx_id(demo):
    cat = json.loads((demo / "catalog.json").read_text())
    assert [a["license"] for a in cat["atlases"]] == ["Apache-2.0", "Apache-2.0"]
