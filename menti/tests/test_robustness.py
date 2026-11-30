# SPDX-License-Identifier: Apache-2.0
"""Malformed data, boundary points, argument validation, error contract."""
import json

import nibabel as nib
import numpy as np
import pytest

from conftest import VOL_AFFINE, write_json
from menti import cli
from menti.cli import main
from menti.data import Data, MentiError
from menti.lookup import lookup


def set_volume(demo, cells):
    vol = np.zeros((4, 5, 6), dtype=np.int16)
    for ijk, v in cells.items():
        vol[ijk] = v
    nib.save(nib.Nifti1Image(vol, VOL_AFFINE), demo / "volumes/demo-sub/demo.nii.gz")


def vol_result(demo, xyz, **kw):
    doc = lookup(Data(demo), xyz, "demo", atlas="demo-sub", **kw)
    return doc["results"][0]


# -- data validation ---------------------------------------------------------

@pytest.mark.parametrize("name,content", [
    ("catalog.json", []),
    ("catalog.json", {"layout_version": 0, "atlases": [], "regions": [{"id": "a:b", "atlas": "a", "label": "b"}]}),
    ("catalog.json", {"layout_version": 0, "atlases": [{"key": "x"}], "regions": []}),
    ("build-manifest.json", []),
])
def test_malformed_catalog_is_exit_2(demo, capsys, name, content):
    write_json(demo / name, content)
    assert main(["--data", str(demo), "resolve", "x"]) == 2
    msg = json.loads(capsys.readouterr().out)["error"]
    assert msg and not msg.startswith("unexpected")  # a validation message, not a caught crash


def test_table_row_without_index_is_a_per_atlas_error(demo, capsys):
    write_json(demo / "labels/demo/table.json", [{"label": "L_1", "id": "demo:L_1", "name": "n"}])
    assert main(["--data", str(demo), "at", "-2,0.2,0", "--space", "demo"]) == 2
    doc = json.loads(capsys.readouterr().out)
    res = {r["atlas"]: r for r in doc["results"]}
    assert res["demo"]["status"] == "error" and "index" in res["demo"]["reason"]
    assert doc["errors"] == ["demo"]


def test_corrupt_volume_does_not_hide_other_atlases(demo, capsys):
    (demo / "volumes/demo-sub/demo.nii.gz").write_bytes(b"not a nifti")
    assert main(["--data", str(demo), "at", "-2,0.2,0", "--space", "demo"]) == 2
    doc = json.loads(capsys.readouterr().out)
    res = {r["atlas"]: r for r in doc["results"]}
    assert res["demo-sub"]["status"] == "error" and res["demo-sub"]["reason"]
    assert res["demo"]["status"] == "label" and res["demo"]["label"]["id"] == "demo:L_1"


def test_unexpected_exception_is_exit_2_not_1(demo, monkeypatch, capsys):
    def boom(args):
        raise RuntimeError("surprise")
    monkeypatch.setattr(cli, "run", boom)
    assert main(["--data", str(demo), "resolve", "x"]) == 2
    out = capsys.readouterr()
    assert "surprise" in json.loads(out.out)["error"] and "surprise" in out.err


# -- build manifest ----------------------------------------------------------

def test_incomplete_build_refused(demo, capsys):
    m = json.loads((demo / "build-manifest.json").read_text())
    m["complete"] = False
    write_json(demo / "build-manifest.json", m)
    assert main(["--data", str(demo), "resolve", "L_1"]) == 2
    assert "unfinished build" in capsys.readouterr().err


def test_manifest_missing_or_without_complete_field(demo, capsys):
    m = json.loads((demo / "build-manifest.json").read_text())
    del m["complete"]
    write_json(demo / "build-manifest.json", m)
    assert main(["--data", str(demo), "resolve", "L_1"]) == 2
    err = capsys.readouterr().err
    assert "boolean 'complete'" in err and "unexpected" not in err
    (demo / "build-manifest.json").unlink()
    assert main(["--data", str(demo), "resolve", "L_1"]) == 2
    assert "build-manifest.json" in capsys.readouterr().err


# -- volume voxel boundaries -------------------------------------------------
# Grid x = -10 + 2*i, so x = -7 is the edge between i=1 and i=2; y = 20 + 3*j,
# z = 5 + 4*k. Voxel (i,2,3) has center y=26, z=17.

def test_boundary_point_with_different_labels_is_ambiguous(demo):
    set_volume(demo, {(1, 2, 3): 7, (2, 2, 3): 2})
    for x in (-7.0, -7.0000001):
        res = vol_result(demo, (x, 26, 17))
        assert res["status"] == "ambiguous" and res["label"] is None
        assert {c["label"]["id"] for c in res["candidates"]} == {"demo-sub:V_7", "demo-sub:V_2"}
    assert vol_result(demo, (-7.01, 26, 17))["label"]["id"] == "demo-sub:V_7"
    assert vol_result(demo, (-6.99, 26, 17))["label"]["id"] == "demo-sub:V_2"
    assert vol_result(demo, (-7.5, 26, 17))["label"]["id"] == "demo-sub:V_7"


def test_boundary_point_with_same_label_returns_it(demo):
    set_volume(demo, {(1, 2, 3): 7, (2, 2, 3): 7})
    res = vol_result(demo, (-7.0, 26, 17))
    assert res["status"] == "label" and res["label"]["id"] == "demo-sub:V_7"


def test_boundary_between_label_and_background_is_ambiguous(demo):
    set_volume(demo, {(1, 2, 3): 7})
    res = vol_result(demo, (-7.0, 26, 17))
    assert res["status"] == "ambiguous"
    assert sorted(c["label"] is None for c in res["candidates"]) == [False, True]


def test_boundary_on_two_axes_collects_all_four(demo):
    set_volume(demo, {(1, 2, 3): 7, (2, 3, 3): 2})
    res = vol_result(demo, (-7.0, 27.5, 17))  # y edge between j=2 and j=3
    assert res["status"] == "ambiguous" and len(res["candidates"]) == 4


def test_boundary_at_grid_edge(demo):
    set_volume(demo, {(0, 2, 3): 7})
    res = vol_result(demo, (-11.0, 26, 17))  # i = -0.5: voxel -1 is outside, voxel 0 is labeled
    assert res["status"] == "ambiguous"
    assert any(c.get("outside_volume") for c in res["candidates"])
    assert vol_result(demo, (-11.2, 26, 17))["status"] == "outside_volume"


# -- surface fallback cap and reasons ---------------------------------------

def test_unlabeled_vertex_reason_and_cap(demo):
    doc = lookup(Data(demo), (-5, 0, 0), "demo", atlas="demo", max_distance=2.0)
    r = doc["results"][0]
    assert r["status"] == "nearest" and r["nearest"] is None and r["distance_mm"] is None
    assert "unlabeled" in r["reason"] and "no labeled vertex within 2 mm" in r["reason"]


# -- arguments ----------------------------------------------------------------

@pytest.mark.parametrize("opt", ["--max-distance", "--midline-margin"])
@pytest.mark.parametrize("val", ["nan", "inf", "-1", "abc"])
def test_bad_numeric_options_exit_2(demo, capsys, opt, val):
    with pytest.raises(SystemExit) as e:
        main(["--data", str(demo), "at", "-2,0,0", "--space", "demo", opt, val])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "must be a finite number" in err or "not a number" in err


def test_lookup_rejects_bad_numbers_directly(demo):
    for kw in ({"max_distance": float("nan")}, {"midline_margin": -1.0}, {"max_distance": float("inf")}):
        with pytest.raises(MentiError):
            lookup(Data(demo), (0, 0, 0), "demo", **kw)


def test_exact_tie_is_ambiguous_even_with_zero_margin(demo):
    # (0,10,0) is 2 mm from L vertex (-2,10,0) and from R vertex (2,10,0)
    doc = lookup(Data(demo), (0, 10, 0), "demo", atlas="demo", midline_margin=0.0)
    assert doc["results"][0]["status"] == "ambiguous"


# -- text mode ----------------------------------------------------------------

def test_text_resolve_prints_warnings_to_stderr(demo, tmp_path, capsys):
    p = tmp_path / "a.yaml"
    p.write_text('aliases:\n  - term: ghost\n    ids: ["demo:L_99"]\n    citation: "c"\n')
    assert main(["--data", str(demo), "resolve", "ghost", "--aliases", str(p), "--text"]) == 1
    out = capsys.readouterr()
    assert "warning:" in out.err and "demo:L_99" in out.err and "warning" not in out.out
