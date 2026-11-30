# SPDX-License-Identifier: Apache-2.0
"""The Python URL encoder against docs/url-state-vectors.json, shared with the frontend test."""
import json
from pathlib import Path

import pytest

from menti.data import MentiError
from menti.viewurl import (MAX_IDS, ViewState, build_url, encode_view_state, format_opacity,
                           normalize_base_url, overlay_path_error, parse_opacity)

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "docs" / "url-state-vectors.json").read_text())


def state_from(d: dict) -> ViewState:
    return ViewState(**d)


@pytest.mark.parametrize("case", VECTORS["encode"], ids=[c["name"] for c in VECTORS["encode"]])
def test_encode_vector(case):
    assert encode_view_state(state_from(case["state"])) == case["query"]


@pytest.mark.parametrize("case", VECTORS["reject"], ids=[c["name"] for c in VECTORS["reject"]])
def test_reject_vector(case):
    with pytest.raises(MentiError):
        encode_view_state(state_from(case["state"]))


def test_vector_file_has_cases():
    assert len(VECTORS["encode"]) >= 15 and len(VECTORS["reject"]) >= 30


def test_id_cap():
    ids = [f"a:l{i}" for i in range(MAX_IDS)]
    assert encode_view_state(ViewState(ids=ids)).count(",") == MAX_IDS - 1
    with pytest.raises(MentiError, match="more than 500"):
        encode_view_state(ViewState(ids=ids + ["a:x"]))


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_opacity_rejected(value):
    with pytest.raises(MentiError):
        encode_view_state(ViewState(opacity=value))


@pytest.mark.parametrize("text", ["nan", "inf", "0x1", "", " 1", "1_0", "1e999", "--1", "1,5"])
def test_parse_opacity_rejects(text):
    with pytest.raises(MentiError):
        parse_opacity(text)


@pytest.mark.parametrize("text,value", [("0.5", 0.5), (".5", 0.5), ("1.", 1.0), ("1e-05", 1e-05), ("+1", 1.0)])
def test_parse_opacity_accepts(text, value):
    assert parse_opacity(text) == value


def test_format_opacity_matches_to_fixed_ties():
    assert [format_opacity(x) for x in (0.0625, 0.1875, 0.3125, 0.5, 0, 1, 0.0004)] == [
        "0.063", "0.188", "0.313", "0.5", "0", "1", "0"]


def test_overlay_error_messages_name_the_problem():
    assert overlay_path_error("a/../b") == "dot segment"
    assert overlay_path_error("/x") == "absolute path"
    assert overlay_path_error("ok/file.nii.gz") is None


@pytest.mark.parametrize("base,out", [("http://127.0.0.1:8765/", "http://127.0.0.1:8765/"),
                                      ("http://host", "http://host/"),
                                      ("https://h.example/app", "https://h.example/app/")])
def test_base_url(base, out):
    assert normalize_base_url(base) == out
    assert build_url(base, ViewState()) == out + "?v=1"


@pytest.mark.parametrize("base", ["ftp://h/", "javascript:alert(1)", "http://", "/relative", "http://h/?a=1",
                                  "http://h/#x", "http://u:p@h/", "http://h:99999/"])
def test_bad_base_url(base):
    with pytest.raises(MentiError):
        normalize_base_url(base)
