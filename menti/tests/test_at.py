# SPDX-License-Identifier: Apache-2.0
import json

import pytest

from menti.cli import main, parse_xyz
from menti.data import Data, MentiError, resolve_data_dir
from menti.lookup import lookup

from conftest import write_json


def at(demo, xyz, space="demo", **kw):
    doc = lookup(Data(demo), xyz, space, **kw)
    return doc, {r["atlas"]: r for r in doc["results"]}


def test_hemisphere_left_and_right(demo):
    _, r = at(demo, (-2, 0.2, 0))
    assert r["demo"]["status"] == "label" and r["demo"]["label"]["id"] == "demo:L_1"
    assert r["demo"]["hemisphere"] == "L"
    _, r = at(demo, (2, 0.2, 0))
    assert r["demo"]["label"]["id"] == "demo:R_1" and r["demo"]["hemisphere"] == "R"
    _, r = at(demo, (2, 10, 0))
    assert r["demo"]["label"]["id"] == "demo:R_2"


def test_near_midline_is_ambiguous_with_both_hemispheres(demo):
    _, r = at(demo, (0.3, 0, 0))
    res = r["demo"]
    assert res["status"] == "ambiguous" and res["label"] is None
    assert {c["hemisphere"]: c["label"]["id"] for c in res["candidates"]} == {
        "L": "demo:L_1", "R": "demo:R_1"}
    _, r = at(demo, (0.3, 0, 0), midline_margin=0.0)
    assert r["demo"]["status"] == "label"  # margin is an option: 0 disables the distance rule


def test_wrong_side_of_midplane_is_ambiguous(demo):
    # R vertex at x=-1 (y=30) is nearest, but the point is left of the midplane.
    _, r = at(demo, (-1.0, 30, 0))
    assert r["demo"]["status"] == "ambiguous"
    assert "side of the midplane" in r["demo"]["reason"]


def test_unlabeled_vertex_reports_nearest_label_and_distance(demo):
    _, r = at(demo, (-5, 0, 0))  # vertex label 0
    res = r["demo"]
    assert res["status"] == "nearest" and res["label"] is None
    assert res["nearest"]["id"] == "demo:L_1" and res["distance_mm"] == pytest.approx(3.0)
    assert res["in_range"] is True and res["reason"] == "nearest vertex is unlabeled"


def test_beyond_max_distance_is_nearest_not_label(demo):
    doc, r = at(demo, (-12, 0, 0))  # nearest vertex 7 mm away
    assert r["demo"]["status"] == "nearest" and r["demo"]["in_range"] is False
    assert r["demo"]["nearest"] is None and r["demo"]["distance_mm"] is None  # capped at max distance
    assert "beyond 5 mm" in r["demo"]["reason"]
    assert r["demo-sub"]["status"] == "outside_volume"
    assert doc["no_label_in_range"] is True


def test_volume_known_affine(demo):
    # voxel (1,2,3) is world (2-10, 6+20, 12+5) = (-8, 26, 17); voxel (3,1,0) is (-4, 23, 5)
    _, r = at(demo, (-8, 26, 17))
    assert r["demo-sub"]["label"]["id"] == "demo-sub:V_7"
    _, r = at(demo, (-7.2, 26.4, 16.1))  # rounds to the same voxel
    assert r["demo-sub"]["label"]["id"] == "demo-sub:V_7"
    _, r = at(demo, (-4, 23, 5))
    assert r["demo-sub"]["label"]["id"] == "demo-sub:V_2"
    # swapped axes and identity-affine readings must not hit labeled voxels
    _, r = at(demo, (1, 2, 3))
    assert r["demo-sub"]["status"] != "label"
    _, r = at(demo, (-6.9, 26, 17))  # voxel i=1.55 rounds to 2: background, nearest labeled reported
    assert r["demo-sub"]["status"] == "nearest" and r["demo-sub"]["nearest"]["id"] == "demo-sub:V_7"


def test_volume_outside(demo):
    doc, r = at(demo, (100, 0, 0))
    assert r["demo-sub"]["status"] == "outside_volume" and r["demo-sub"]["in_range"] is False
    _, r = at(demo, (-11.1, 20, 5))  # i = -0.55 rounds to -1: outside
    assert r["demo-sub"]["status"] == "outside_volume"


def test_wrong_space_atlas_is_skipped(demo):
    for bad in ("other", "Demo", "DEMO", " demo", "demo "):  # exact match only, no normalizing
        with pytest.raises(MentiError, match="no atlas is in space .*available: demo"):
            at(demo, (-2, 0.2, 0), space=bad)
    cat = json.loads((demo / "catalog.json").read_text())
    cat["atlases"][1]["space"] = "other"
    write_json(demo / "catalog.json", cat)
    _, r = at(demo, (-2, 0.2, 0))
    assert r["demo"]["status"] == "label" and r["demo-sub"]["status"] == "skipped"
    assert r["demo-sub"]["space"] == "other" and r["demo"]["queried_space"] == "demo"


def test_hemisphere_mismatch_in_table_is_a_data_error(demo):
    table = json.loads((demo / "labels/demo/table.json").read_text())
    table[0]["hemisphere"] = "R"
    write_json(demo / "labels/demo/table.json", table)
    _, r = at(demo, (-2, 0.2, 0))
    assert r["demo"]["status"] == "error" and "sits in the L label file" in r["demo"]["reason"]
    assert r["demo-sub"]["status"] == "outside_volume"  # other atlases still answer


def test_label_index_missing_from_table_is_a_data_error(demo):
    table = json.loads((demo / "labels/demo/table.json").read_text())
    write_json(demo / "labels/demo/table.json", table[1:])
    _, r = at(demo, (-2, 0.2, 0))
    assert r["demo"]["status"] == "error" and "not in table.json" in r["demo"]["reason"]


def test_cli_json_schema(demo, capsys):
    assert main(["--data", str(demo), "at", "-2,0.2,0", "--space", "demo"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert set(doc) == {"query", "results", "warnings", "errors", "no_label_in_range"}
    assert set(doc["query"]) == {"xyz", "space", "max_distance_mm", "midline_margin_mm"}
    keys = {"atlas", "name", "kind", "space", "queried_space", "status", "in_range", "hemisphere",
            "label", "nearest", "distance_mm", "nearest_vertex_mm", "candidates", "reason", "transform"}
    assert all(set(r) == keys for r in doc["results"])
    assert set(doc["results"][0]["label"] if doc["results"][0]["label"] else {}) <= {
        "id", "label", "index", "name", "hemisphere"}
    assert doc["warnings"] == [] and doc["errors"] == [] and doc["no_label_in_range"] is False


def test_cli_exit_codes(demo, capsys):
    base = ["--data", str(demo), "at"]
    assert main(base + ["100,100,100", "--space", "demo"]) == 3          # out of brain
    assert main(base + ["-5,0,0", "--space", "demo", "--atlas", "demo"]) == 1  # unlabeled only
    capsys.readouterr()
    assert main(base + ["-2,0,0", "--space", "other"]) == 2              # space matches no atlas
    assert "available: demo" in capsys.readouterr().err
    assert main(base + ["1,2", "--space", "demo"]) == 2                  # bad coordinate
    assert json.loads(capsys.readouterr().out)["error"]


def test_cli_text_output(demo, capsys):
    assert main(["at", "-2,0.2,0", "--space", "demo", "--data", str(demo), "--text"]) == 0
    out = capsys.readouterr().out
    assert "demo [surface, space demo]: label demo:L_1" in out
    assert main(["at", "100,0,0", "--space", "demo", "--data", str(demo), "--text"]) == 3
    assert "no label in range" in capsys.readouterr().out


def test_parse_xyz():
    assert parse_xyz(" -1,2.5,3e1") == (-1.0, 2.5, 30.0)
    for bad in ("1,2", "a,b,c", "1,2,3,4", "nan,1,2", "inf,0,0"):
        with pytest.raises(MentiError):
            parse_xyz(bad)


def test_missing_data_dir(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("MENTI_DATA", raising=False)
    assert main(["resolve", "x"]) == 2
    assert "MENTI_DATA" in capsys.readouterr().err
    with pytest.raises(MentiError, match="does not exist"):
        resolve_data_dir(str(tmp_path / "nope"))
    monkeypatch.setenv("MENTI_DATA", str(tmp_path / "nope"))
    assert main(["resolve", "x"]) == 2
    (tmp_path / "empty").mkdir()
    assert main(["--data", str(tmp_path / "empty"), "resolve", "x"]) == 2


def test_data_env_default_and_flag_override(demo, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("MENTI_DATA", str(demo))
    assert main(["resolve", "L_1"]) == 0
    monkeypatch.setenv("MENTI_DATA", str(tmp_path / "nope"))
    assert main(["resolve", "L_1", "--data", str(demo)]) == 0


def test_default_max_distance_is_5_mm(demo):
    doc, r = at(demo, (-2, 0, 4))  # labeled vertex 4 mm away: in range by default, out of range at 3 mm
    assert doc["query"]["max_distance_mm"] == 5.0
    assert r["demo"]["status"] == "label" and r["demo"]["label"]["id"] == "demo:L_1"
    assert r["demo"]["distance_mm"] == pytest.approx(4.0)
    _, r3 = at(demo, (-2, 0, 4), max_distance=3.0)
    assert r3["demo"]["status"] == "nearest" and r3["demo"]["in_range"] is False


def test_labeled_vertex_beyond_max_distance_is_not_a_label(demo):
    _, r = at(demo, (-10, 10, 0))  # nearest vertex (-2,10,0) has label 2, 8 mm away
    res = r["demo"]
    assert res["status"] == "nearest" and res["label"] is None and res["in_range"] is False
    assert res["nearest"] is None and res["nearest_vertex_mm"] == pytest.approx(8.0)
    _, r = at(demo, (-10, 10, 0), max_distance=9.0)
    assert r["demo"]["status"] == "label" and r["demo"]["label"]["id"] == "demo:L_2"
