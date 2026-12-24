# SPDX-License-Identifier: Apache-2.0
import json

import pytest

from conftest import add_regions, region
from menti.aliases import load_aliases
from menti.cli import main
from menti.data import Data, MentiError
from menti.resolve import resolve

ALIAS_YAML = """
aliases:
  - term: dlPFC
    ids: ["demo:L_1", "demo:R_1"]
    citation: "Synthetic test fixture, not a real source"
  - term: "Demo parcel 3"
    ids: ["demo:L_1"]
    citation: "Synthetic test fixture, not a real source"
"""


@pytest.fixture
def aliases(tmp_path):
    p = tmp_path / "aliases.yaml"
    p.write_text(ALIAS_YAML)
    return p


def run(demo, aliases, term, atlas=None):
    return resolve(Data(demo), term, load_aliases(aliases), atlas)[0]


def test_exact_then_alias_then_fuzzy(demo, aliases):
    cands = run(demo, aliases, "demo parcel 3")
    types = [(c["id"], c["match_type"]) for c in cands]
    assert types[0] == ("demo:R_1", "exact")
    assert types[1] == ("demo:L_1", "alias")
    assert cands[1]["alias_citation"] == "Synthetic test fixture, not a real source"
    assert all(t != "demo:R_1" for t, _ in types[1:])


def test_fuzzy_is_last_and_never_off_by_one(demo, aliases):
    add_regions(demo, [region("demo", "L_10", "Demo parcel 10")])
    ids = [c["id"] for c in run(demo, aliases, "parcel 1")]
    assert "demo:L_1" in ids
    assert "demo:L_10" not in ids and "demo:R_1" not in ids  # parcel 10 and parcel 3 differ in digits
    near = {c["id"]: c["match_type"] for c in run(demo, aliases, "demo parcell 1")}
    assert near == {"demo:L_1": "fuzzy"}


def test_ambiguous_term_returns_all_candidates(demo, aliases):
    add_regions(demo, [region("demo-sub", "L_1", "Demo block L1")])
    cands = run(demo, aliases, "L_1")
    assert [(c["id"], c["match_type"]) for c in cands] == [("demo:L_1", "exact"), ("demo-sub:L_1", "exact")]
    alias = run(demo, aliases, "dlpfc")
    assert {c["id"] for c in alias} == {"demo:L_1", "demo:R_1"}
    assert all(c["match_type"] == "alias" for c in alias)


def test_alias_without_citation_rejected(tmp_path):
    p = tmp_path / "a.yaml"
    p.write_text('aliases:\n  - term: x\n    ids: ["demo:L_1"]\n')
    with pytest.raises(MentiError, match="no citation"):
        load_aliases(p)
    p.write_text('aliases:\n  - term: x\n    ids: ["demo:L_1"]\n    citation: "  "\n')
    with pytest.raises(MentiError, match="no citation"):
        load_aliases(p)


def test_atlas_filter(demo, aliases):
    add_regions(demo, [region("demo-sub", "L_1", "Demo block L1")])
    assert [c["id"] for c in run(demo, aliases, "L_1", "demo")] == ["demo:L_1"]
    assert [c["id"] for c in run(demo, aliases, "L_1", "demo-sub")] == ["demo-sub:L_1"]
    with pytest.raises(MentiError, match="unknown atlas"):
        run(demo, aliases, "L_1", "nope")


def test_alias_to_missing_region_warns(demo, tmp_path):
    p = tmp_path / "a.yaml"
    p.write_text('aliases:\n  - term: ghost\n    ids: ["demo:L_99"]\n    citation: "c"\n')
    cands, warns = resolve(Data(demo), "ghost", load_aliases(p))
    assert cands == [] and "demo:L_99" in warns[0]


def test_alias_to_missing_atlas_warns_once(demo, tmp_path):
    p = tmp_path / "a.yaml"
    p.write_text('aliases:\n  - term: ghost\n    ids: ["nope:L_1", "nope:R_1", "nope:L_2"]\n    citation: "c"\n')
    cands, warns = resolve(Data(demo), "ghost", load_aliases(p))
    assert cands == [] and warns == ["alias 'ghost' names 3 region(s) of atlas 'nope', which is not in this data folder"]


def test_cli_json_schema_and_exit_codes(demo, aliases, capsys):
    assert main(["--data", str(demo), "resolve", "dlPFC", "--aliases", str(aliases)]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert set(doc) == {"term", "atlas", "candidates", "warnings"}
    assert set(doc["candidates"][0]) == {"id", "atlas", "label", "name", "hemisphere", "space",
                                         "match_type", "matched_text", "score", "alias_citation"}
    assert main(["--data", str(demo), "resolve", "zzzzzz"]) == 1
    assert json.loads(capsys.readouterr().out)["candidates"] == []


def test_cli_text_output(demo, capsys):
    assert main(["resolve", "L_1", "--data", str(demo), "--text"]) == 0
    assert capsys.readouterr().out.startswith("demo:L_1\tDemo parcel 1\tdemo\texact")


def test_bare_area_name_matches_both_hemispheres(demo, aliases):
    add_regions(demo, [region("demo", "L_V1", "V1 (L)", "L"), region("demo", "R_V1", "V1 (R)", "R"),
                       region("demo", "L_V1v", "V1v (L)", "L")])
    cands = run(demo, aliases, "v1")
    assert [(c["id"], c["match_type"], c["matched_text"]) for c in cands if c["match_type"] == "exact"] == [
        ("demo:L_V1", "exact", "V1"), ("demo:R_V1", "exact", "V1")]
    assert "demo:L_V1v" not in {c["id"] for c in cands if c["match_type"] == "exact"}
    assert [c["id"] for c in run(demo, aliases, "L_V1") if c["match_type"] == "exact"] == ["demo:L_V1"]
    assert [c["id"] for c in run(demo, aliases, "V1 (R)") if c["match_type"] == "exact"] == ["demo:R_V1"]


def test_bare_schaefer_label_and_name(demo, aliases):
    add_regions(demo, [region("demo", "LH_Vis_Cent_1", "Vis Cent 1 (L)", "L"),
                       region("demo", "RH_Vis_Cent_1", "Vis Cent 1 (R)", "R")])
    for term in ("Vis_Cent_1", "vis cent 1"):
        exact = {c["id"] for c in run(demo, aliases, term) if c["match_type"] == "exact"}
        assert exact == {"demo:LH_Vis_Cent_1", "demo:RH_Vis_Cent_1"}


def test_bare_label_with_spaces_matches_when_the_name_has_full_words(demo, aliases):
    add_regions(demo, [region("demo", "LH_Vis_1", "visual 1 (L)", "L"),
                       region("demo", "RH_Vis_1", "visual 1 (R)", "R"),
                       region("demo", "LH_Vis_10", "visual 10 (L)", "L")])
    for term in ("Vis 1", "vis_1", "Visual 1"):
        exact = {c["id"] for c in run(demo, aliases, term) if c["match_type"] == "exact"}
        assert exact == {"demo:LH_Vis_1", "demo:RH_Vis_1"}


def test_part_of_a_label_with_spaces_matches_when_the_name_has_full_words(demo, aliases):
    add_regions(demo, [region("demo", "LH_Cont_PFCl_1", "control, lateral prefrontal cortex 1 (L)", "L"),
                       region("demo", "RH_Cont_PFCl_1", "control, lateral prefrontal cortex 1 (R)", "R"),
                       region("demo", "LH_Cont_PFCl_10", "control, lateral prefrontal cortex 10 (L)", "L")])
    both = {"demo:LH_Cont_PFCl_1", "demo:RH_Cont_PFCl_1"}
    hits = {c["id"]: c for c in run(demo, aliases, "PFCl 1")}
    assert set(hits) == both and {c["match_type"] for c in hits.values()} == {"fuzzy"}
    assert hits["demo:LH_Cont_PFCl_1"]["matched_text"] == "Cont PFCl 1 (L)"
    assert {c["id"] for c in run(demo, aliases, "Cont PFCl")} == both | {"demo:LH_Cont_PFCl_10"}
    exact = [c["id"] for c in run(demo, aliases, "Cont PFCl 1 (L)") if c["match_type"] == "exact"]
    assert exact == ["demo:LH_Cont_PFCl_1"]


def test_bare_form_needs_the_regions_own_hemisphere(demo, aliases):
    add_regions(demo, [region("demo", "L_Odd", "Odd (L)", "R"), region("demo", "R_Lone", "Lone region", None)])
    assert not [c for c in run(demo, aliases, "odd") if c["match_type"] == "exact"]
    assert not [c for c in run(demo, aliases, "lone") if c["match_type"] == "exact"]


def test_bare_term_respects_atlas_filter(demo, aliases):
    add_regions(demo, [region("demo", "LH_Vis_1", "Vis 1 (L)", "L"), region("demo-sub", "LH_Vis_1", "Vis 1 (L)", "L")])
    exact = {c["id"] for c in run(demo, aliases, "vis_1", atlas="demo-sub") if c["match_type"] == "exact"}
    assert exact == {"demo-sub:LH_Vis_1"}


def test_exact_match_keeps_alias_citation(demo, tmp_path):
    add_regions(demo, [region("demo", "L_V1", "V1 (L)", "L"), region("demo", "R_V1", "V1 (R)", "R")])
    p = tmp_path / "a.yaml"
    p.write_text('aliases:\n  - term: V1\n    ids: ["demo:L_V1", "demo:R_V1", "demo:L_2"]\n'
                 '    citation: "Synthetic test fixture, not a real source"\n')
    by_id = {c["id"]: c for c in run(demo, p, "V1")}
    assert by_id["demo:L_V1"]["match_type"] == "exact" and by_id["demo:R_V1"]["match_type"] == "exact"
    assert by_id["demo:L_V1"]["alias_citation"] == "Synthetic test fixture, not a real source"
    assert by_id["demo:R_V1"]["alias_citation"] == "Synthetic test fixture, not a real source"
    assert by_id["demo:L_2"]["match_type"] == "alias"


def test_repeated_alias_term_rejected(tmp_path):
    p = tmp_path / "a.yaml"
    p.write_text('aliases:\n  - term: V1\n    ids: ["demo:L_1"]\n    citation: "a"\n'
                 '  - term: " v1 "\n    ids: ["demo:R_1"]\n    citation: "b"\n')
    with pytest.raises(MentiError, match="repeats the term of alias entry 1"):
        load_aliases(p)


@pytest.mark.parametrize("term, first, second", [
    ("PGp", ["demo:L_PGp", "demo:R_PGp"], ["demo-sub:pGP-lh", "demo-sub:pGP-rh"]),
    ("pGP", ["demo-sub:pGP-lh", "demo-sub:pGP-rh"], ["demo:L_PGp", "demo:R_PGp"]),
    ("  PGp ", ["demo:L_PGp", "demo:R_PGp"], ["demo-sub:pGP-lh", "demo-sub:pGP-rh"]),
    ("pgp", ["demo:L_PGp", "demo:R_PGp"], ["demo-sub:pGP-lh", "demo-sub:pGP-rh"]),  # no case match: atlas order
])
def test_exact_matches_in_the_terms_letter_case_come_first(demo, aliases, term, first, second):
    add_regions(demo, [region("demo", "L_PGp", "PGp (L)", "L"), region("demo", "R_PGp", "PGp (R)", "R"),
                       region("demo-sub", "pGP-lh", "pGP (L)", "L"), region("demo-sub", "pGP-rh", "pGP (R)", "R")])
    cands = run(demo, aliases, term)
    assert [c["id"] for c in cands] == first + second
    assert all(c["match_type"] == "exact" for c in cands)


def test_matched_text_is_the_form_in_the_terms_letter_case(demo, aliases):
    add_regions(demo, [region("demo-sub", "hippocampus", "Hippocampus")])
    for term in ("Hippocampus", "hippocampus"):
        assert [c["matched_text"] for c in run(demo, aliases, term)] == [term]
