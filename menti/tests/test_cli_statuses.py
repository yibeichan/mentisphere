# SPDX-License-Identifier: Apache-2.0
"""Every status `menti at` can return, through main(), in JSON and --text mode."""
import json

import pytest

from conftest import write_json
from menti.cli import main
from test_robustness import set_volume


def _boundary_volume(demo):
    set_volume(demo, {(1, 2, 3): 7, (2, 2, 3): 2})


def _edge_volume(demo):
    set_volume(demo, {(0, 2, 3): 7})


def _corrupt_volume(demo):
    (demo / "volumes/demo-sub/demo.nii.gz").write_bytes(b"not a nifti")


def _volume_in_other_space(demo):
    cat = json.loads((demo / "catalog.json").read_text())
    cat["atlases"][1]["space"] = "other"
    write_json(demo / "catalog.json", cat)


def _none(demo):
    pass


# id, setup, argv after "at", atlas that shows the status, expected status, exit code
CASES = [
    ("label-surface", _none, ["-2,0.2,0", "--atlas", "demo"], "demo", "label", 0),
    ("label-volume", _none, ["-8,26,17", "--atlas", "demo-sub"], "demo-sub", "label", 0),
    ("nearest-surface", _none, ["-5,0,0", "--atlas", "demo"], "demo", "nearest", 1),
    ("nearest-surface-no-label", _none, ["-10,0,0", "--atlas", "demo"], "demo", "nearest", 3),
    ("nearest-volume", _none, ["-6.9,26,17", "--atlas", "demo-sub"], "demo-sub", "nearest", 1),
    ("ambiguous-surface", _none, ["0.3,0,0", "--atlas", "demo"], "demo", "ambiguous", 0),
    ("ambiguous-volume", _boundary_volume, ["-7,26,17", "--atlas", "demo-sub"], "demo-sub", "ambiguous", 0),
    ("ambiguous-volume-grid-edge", _edge_volume, ["-11,26,17", "--atlas", "demo-sub"], "demo-sub", "ambiguous", 0),
    ("outside_volume", _none, ["100,0,0", "--atlas", "demo-sub"], "demo-sub", "outside_volume", 3),
    ("skipped", _volume_in_other_space, ["-2,0.2,0"], "demo-sub", "skipped", 0),
    ("error", _corrupt_volume, ["-2,0.2,0"], "demo-sub", "error", 2),
    ("no_label_in_range", _none, ["100,100,100"], "demo", "nearest", 3),
]


@pytest.mark.parametrize("text", [False, True], ids=["json", "text"])
@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_status_through_cli(demo, capsys, case, text):
    _, setup, argv, atlas, status, code = case
    setup(demo)
    cmd = ["--data", str(demo), "at", *argv, "--space", "demo"] + (["--text"] if text else [])
    assert main(cmd) == code
    out = capsys.readouterr()
    assert "unexpected" not in out.out and "unexpected" not in out.err
    assert "Traceback" not in out.err
    if text:
        assert f"{atlas} [" in out.out and f": {status}" in out.out
    else:
        doc = json.loads(out.out)
        assert {r["atlas"]: r["status"] for r in doc["results"]}[atlas] == status
        assert doc["no_label_in_range"] is (case[0] == "no_label_in_range" or code == 3)


def test_every_status_is_covered():
    assert {c[4] for c in CASES} | {"no_label_in_range"} >= {
        "label", "nearest", "ambiguous", "outside_volume", "skipped", "error", "no_label_in_range"}


def test_text_mode_lists_volume_candidates(demo, capsys):
    _boundary_volume(demo)
    main(["--data", str(demo), "at", "-7,26,17", "--space", "demo", "--atlas", "demo-sub", "--text"])
    out = capsys.readouterr().out
    assert "candidate voxel [1, 2, 3]: demo-sub:V_7" in out and "candidate voxel [2, 2, 3]: demo-sub:V_2" in out


def test_menti_debug_reraises_unexpected(demo, monkeypatch):
    from menti import cli

    def boom(args):
        raise RuntimeError("surprise")
    monkeypatch.setattr(cli, "run", boom)
    monkeypatch.setenv("MENTI_DEBUG", "1")
    with pytest.raises(RuntimeError, match="surprise"):
        main(["--data", str(demo), "resolve", "x"])
    monkeypatch.setenv("MENTI_DEBUG", "")
    assert main(["--data", str(demo), "resolve", "x"]) == 2


@pytest.mark.parametrize("value,on", [("1", True), ("true", True), ("TRUE", True), ("Yes", True),
                                      ("0", False), ("false", False), ("", False), ("no", False)])
def test_menti_debug_values(monkeypatch, value, on):
    from menti.data import debug_enabled
    monkeypatch.setenv("MENTI_DEBUG", value)
    assert debug_enabled() is on
    monkeypatch.delenv("MENTI_DEBUG")
    assert debug_enabled() is False


def test_debug_off_values_do_not_reraise(demo, monkeypatch):
    from menti import cli
    monkeypatch.setattr(cli, "run", lambda a: (_ for _ in ()).throw(RuntimeError("surprise")))
    for v in ("0", "false", ""):
        monkeypatch.setenv("MENTI_DEBUG", v)
        assert main(["--data", str(demo), "resolve", "x"]) == 2


def test_debug_reraises_code_bug_in_atlas_but_not_data_error(demo, monkeypatch, capsys):
    from menti import lookup as lk
    monkeypatch.setenv("MENTI_DEBUG", "1")
    # data error (corrupt volume): still a per-atlas error
    _corrupt_volume(demo)
    assert main(["--data", str(demo), "at", "-2,0.2,0", "--space", "demo"]) == 2
    doc = json.loads(capsys.readouterr().out)
    assert {r["atlas"]: r["status"] for r in doc["results"]}["demo-sub"] == "error"
    # code bug inside an atlas lookup: traceback with debug on, per-atlas error with it off
    monkeypatch.setattr(lk, "_surface", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        main(["--data", str(demo), "at", "-2,0.2,0", "--space", "demo", "--atlas", "demo"])
    monkeypatch.setenv("MENTI_DEBUG", "0")
    assert main(["--data", str(demo), "at", "-2,0.2,0", "--space", "demo", "--atlas", "demo"]) == 2
    res = json.loads(capsys.readouterr().out)["results"][0]
    assert res["status"] == "error" and "ZeroDivisionError" in res["reason"]
