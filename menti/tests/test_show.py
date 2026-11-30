# SPDX-License-Identifier: Apache-2.0
"""`menti show` through main(): validation against the catalog and the printed link."""
import json

import pytest

from conftest import add_regions, region
from menti.cli import main


def run_show(demo, capsys, *argv):
    code = main(["--data", str(demo), "show", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_json_output_and_atlas_inferred(demo, capsys):
    code, out, _ = run_show(demo, capsys, "demo:L_1", "demo:R_2", "--view", "medial", "--hemi", "left")
    assert code == 0
    doc = json.loads(out)
    assert doc["url"] == "http://127.0.0.1:8765/?v=1&atlas=demo&ids=demo:L_1,demo:R_2&view=medial&hemi=left"
    assert doc["state"] == {"atlas": "demo", "ids": ["demo:L_1", "demo:R_2"], "surface": "inflated",
                            "view": "medial", "hemi": "left", "overlay": None, "opacity": 1.0}


def test_text_prints_the_bare_url(demo, capsys):
    code, out, _ = run_show(demo, capsys, "demo:L_1", "--text", "--base-url", "http://localhost:3000")
    assert code == 0 and out == "http://localhost:3000/?v=1&atlas=demo&ids=demo:L_1\n"


def test_no_ids_with_atlas_and_options(demo, capsys):
    code, out, _ = run_show(demo, capsys, "--atlas", "demo-sub", "--surface", "midthickness",
                            "--opacity", "0.4", "--overlay", "r/z.nii", "--text")
    assert code == 0
    assert out.strip() == "http://127.0.0.1:8765/?v=1&atlas=demo-sub&surface=midthickness&overlay=r/z.nii&opacity=0.4"


def test_no_ids_no_atlas(demo, capsys):
    assert run_show(demo, capsys, "--text")[1] == "http://127.0.0.1:8765/?v=1\n"


def test_duplicates_dropped_in_order(demo, capsys):
    _, out, _ = run_show(demo, capsys, "demo:R_1", "demo:L_1", "demo:R_1", "--text")
    assert "ids=demo:R_1,demo:L_1" in out


def test_state_reports_encoded_opacity(demo, capsys):
    doc = json.loads(run_show(demo, capsys, "--opacity", "0.0625")[1])
    assert doc["state"]["opacity"] == 0.063 and doc["url"].endswith("opacity=0.063")


ERRORS = [
    ("unknown id", ["demo:nope"], "not in the catalog"),
    ("unknown id among known", ["demo:L_1", "demo:zzz"], "demo:zzz"),
    ("malformed id", ["nocolon"], "invalid region id"),
    ("id with a comma", ["demo:a,b"], "invalid region id"),
    ("ids from two atlases, no --atlas", ["demo:L_1", "demo-sub:V_2"], "several atlases"),
    ("ids from other atlas than --atlas", ["demo:L_1", "--atlas", "demo-sub"], "not in atlas 'demo-sub'"),
    ("unknown atlas", ["--atlas", "nosuch"], "unknown atlas"),
    ("invalid atlas key", ["--atlas", "a b"], "invalid atlas key"),
    ("absolute overlay", ["demo:L_1", "--overlay", "/etc/passwd"], "invalid overlay path"),
    ("traversal overlay", ["demo:L_1", "--overlay", "../x.nii"], "invalid overlay path"),
    ("opacity above 1", ["--opacity", "1.5"], "invalid opacity"),
    ("opacity negative", ["--opacity=-0.5"], "invalid opacity"),
    ("opacity nan", ["--opacity", "nan"], "invalid opacity"),
    ("bad base url", ["--base-url", "ftp://x/"], "base URL"),
    ("base url with newline", ["--base-url", "http://a/\nb"], "base URL"),
    ("base url with space", ["--base-url", "http://a/ b"], "base URL"),
    ("base url with tab", ["--base-url", "http://a/\tb"], "base URL"),
    ("base url with DEL", ["--base-url", "http://a/\x7fb"], "base URL"),
    ("base url with backslash", ["--base-url", "http://a\\b/"], "base URL"),
]


@pytest.mark.parametrize("case", ERRORS, ids=[c[0] for c in ERRORS])
@pytest.mark.parametrize("text", [False, True], ids=["json", "text"])
def test_errors_exit_2(demo, capsys, case, text):
    _, argv, msg = case
    code, out, err = run_show(demo, capsys, *argv, *(["--text"] if text else []))
    assert code == 2 and msg in err
    assert "Traceback" not in err
    if text:
        assert out == ""
    else:
        assert "error" in json.loads(out)


def test_more_than_500_ids(demo, capsys):
    add_regions(demo, [region("demo", f"X{i}", f"Demo {i}") for i in range(501)])
    ids = [f"demo:X{i}" for i in range(500)]
    assert run_show(demo, capsys, *ids, "--text")[0] == 0
    code, _, err = run_show(demo, capsys, *ids, "demo:X500", "--text")
    assert code == 2 and "at most 500" in err


def test_unfinished_data_folder_refused(demo, capsys):
    manifest = json.loads((demo / "build-manifest.json").read_text())
    manifest["complete"] = False
    (demo / "build-manifest.json").write_text(json.dumps(manifest))
    code, _, err = run_show(demo, capsys, "demo:L_1")
    assert code == 2 and "unfinished build" in err


def test_negative_zero_opacity_matches_viewurl(demo, capsys):
    code, out, _ = run_show(demo, capsys, "--opacity", "-0", "--text")
    assert code == 0 and out == "http://127.0.0.1:8765/?v=1&opacity=0\n"
