# SPDX-License-Identifier: Apache-2.0
"""Checks on the shipped alias table (src/menti/aliases.yaml)."""
import json
import os
import re
from pathlib import Path

import pytest

from menti.aliases import load_aliases, normalize

ID = re.compile(r"hcpmmp1:([LR])_([A-Za-z0-9-]+)|tians4:([A-Za-z0-9-]+)-([lr])h")


def _split(rid):
    """(atlas, area, hemisphere) of an id, or None."""
    m = ID.fullmatch(rid)
    if not m:
        return None
    return ("hcpmmp1", m[2], m[1]) if m[1] else ("tians4", m[3], m[4].upper())


@pytest.fixture(scope="module")
def shipped():
    return load_aliases()


def test_shipped_table_loads_and_is_not_empty(shipped):
    assert len(shipped) > 0


def test_every_id_is_an_atlas_area_in_both_hemispheres(shipped):
    for a in shipped:
        sides = {"L": set(), "R": set()}
        for rid in a.ids:
            parts = _split(rid)
            assert parts, f"{a.term!r}: {rid!r} is not an hcpmmp1 or tians4 area id"
            atlas, area, hemi = parts
            sides[hemi].add((atlas, area))
        assert sides["L"] and sides["L"] == sides["R"], f"{a.term!r}: L and R areas differ"
        assert len(a.ids) == len(set(a.ids)), f"{a.term!r}: duplicate id"


def test_terms_are_unique(shipped):
    terms = [normalize(a.term) for a in shipped]
    assert len(terms) == len(set(terms))


# Sources a shipped citation may cite. A citation is one or more segments "<source>, p. <page>: “<quote>”"
# joined by " | ", one segment per source the entry relies on.
SOURCES = (
    "Glasser MF et al. (2016) A multi-modal parcellation of human cerebral cortex. Nature 536:171-178. "
    "Supplementary Neuroanatomical Results",
    "Sulpizio V et al. (2020) A common neural substrate for processing scenes and egomotion-compatible visual "
    "motion. Brain Struct Funct 225:2091-2110",
    "Rolls ET et al. (2024) A ventromedial visual cortical ‘Where’ stream to the human hippocampus for "
    "spatial scenes revealed with magnetoencephalography. Commun Biol 7:1047",
    "Tian Y et al. (2020) Topographic organization of the human subcortex unveiled with functional connectivity "
    "gradients. Nat Neurosci 23:1421-1432. Nomenclature for 3T parcellation hierarchy, "
    "github.com/yetianmed/subcortex, commit dcad934",
)
PAGE = r"\d+(?:-\d+)?(?: \(Table \d+\))?"
SEGMENT = re.compile(rf"(?P<source>.+?), p\. (?P<page>{PAGE}(?:[;,] {PAGE})*): \u201c(?P<quote>[^\u201d]+)\u201d")
# Area names a source spells differently from the HCP-MMP label, keyed by the start of the source.
SPELLINGS = {("Sulpizio V et al. (2020)", "ProS"): ("ProS", "Pros"),
             ("Tian Y et al. (2020)", "THA-VAs"): ("THA-Vas",)}


def _segments(citation):
    parts = citation.split(" | ")
    found = [SEGMENT.fullmatch(p) for p in parts]
    return found if all(found) else None


def test_every_citation_gives_source_page_and_quote(shipped):
    for a in shipped:
        segments = _segments(a.citation)
        assert segments, f"{a.term!r}: citation not in the expected form"
        for m in segments:
            assert m["source"] in SOURCES, f"{a.term!r}: unknown source {m['source']!r}"


def test_every_area_is_named_in_its_quote(shipped):
    """Catches an id that points at the wrong area in both hemispheres: some source's quote must name each area."""
    def names(source, area):
        for (prefix, label), spellings in SPELLINGS.items():
            if label == area and source.startswith(prefix):
                return spellings
        return (area,)

    for a in shipped:
        segments = _segments(a.citation)
        for area in {_split(rid)[1] for rid in a.ids}:
            assert any(re.search(rf"(?<![A-Za-z0-9-]){re.escape(name)}(?![A-Za-z0-9-])", m["quote"])
                       for m in segments for name in names(m["source"], area)), (
                f"{a.term!r}: area {area} is not named in the quoted text")


def test_parahippocampal_place_area_is_the_six_areas_both_sources_name(shipped):
    """The quotes also name V3, V4, V8 and VVC, so the check above would accept those areas."""
    by_term = {a.term: a.ids for a in shipped}
    expected = {f"hcpmmp1:{h}_{area}{n}" for h in "LR" for area in ("PHA", "VMV") for n in (1, 2, 3)}
    for term in ("parahippocampal place area", "PPA"):
        assert set(by_term[term]) == expected


# The Tian regions of every shipped term, left and right alike. Terms that share a line mean the same regions.
TIAN_TERMS = """
hippocampus; HIP = HIP-head-m1 HIP-head-m2 HIP-head-l HIP-body HIP-tail
anterior hippocampus; aHIP; hippocampus head; hippocampal head = HIP-head-m1 HIP-head-m2 HIP-head-l
hippocampus head, medial division; HIP-head-m = HIP-head-m1 HIP-head-m2
hippocampus head, lateral division = HIP-head-l
posterior hippocampus; pHIP = HIP-body HIP-tail
hippocampus body; hippocampal body = HIP-body
hippocampus tail; hippocampal tail = HIP-tail
thalamus; THA = THA-DAl THA-DAm THA-VAs THA-VAia THA-VAip THA-DP THA-VPm THA-VPl
anterior thalamus; aTHA = THA-DAl THA-DAm THA-VAs THA-VAia THA-VAip
dorsoanterior thalamus; THA-DA = THA-DAl THA-DAm
lateral dorsoanterior thalamus = THA-DAl
medial dorsoanterior thalamus = THA-DAm
ventroanterior thalamus; THA-VA = THA-VAs THA-VAia THA-VAip
superior ventroanterior thalamus = THA-VAs
inferior ventroanterior thalamus; THA-VAi = THA-VAia THA-VAip
posterior thalamus; pTHA = THA-DP THA-VPm THA-VPl
dorsoposterior thalamus = THA-DP
ventroposterior thalamus; THA-VP = THA-VPm THA-VPl
medial ventroposterior thalamus = THA-VPm
lateral ventroposterior thalamus = THA-VPl
amygdala; AMY = lAMY mAMY
lateral amygdala = lAMY
medial amygdala = mAMY
caudate nucleus; caudate; CAU = CAU-DA CAU-VA CAU-tail CAU-body
anterior caudate; aCAU = CAU-DA CAU-VA
dorsoanterior caudate = CAU-DA
ventroanterior caudate = CAU-VA
posterior caudate; pCAU = CAU-tail CAU-body
caudate tail = CAU-tail
caudate body = CAU-body
nucleus accumbens; NAc = NAc-shell NAc-core
nucleus accumbens, shell; nucleus accumbens shell = NAc-shell
nucleus accumbens, core; nucleus accumbens core = NAc-core
putamen; PUT = PUT-DA PUT-VA PUT-DP PUT-VP
anterior putamen; aPUT = PUT-DA PUT-VA
dorsoanterior putamen = PUT-DA
ventroanterior putamen = PUT-VA
posterior putamen; pPUT = PUT-DP PUT-VP
dorsoposterior putamen = PUT-DP
ventroposterior putamen = PUT-VP
globus pallidus; GP = aGP pGP
anterior globus pallidus = aGP
posterior globus pallidus = pGP
"""
TIAN = {term: set(regions.split())
        for terms, regions in (line.split(" = ") for line in TIAN_TERMS.strip().splitlines())
        for term in terms.split("; ")}
TIAN_REGIONS = set().union(*TIAN.values())


def _tian(alias):
    return {area for atlas, area, _ in map(_split, alias.ids) if atlas == "tians4"}


def test_every_tian_term_maps_to_its_regions(shipped):
    assert {a.term: _tian(a) for a in shipped if _tian(a)} == TIAN
    assert len(TIAN_REGIONS) == 27


def test_tian_quotes_name_no_region_the_entry_leaves_out(shipped):
    """With the check above, the regions named in a quote are exactly the entry's Tian regions."""
    for a in shipped:
        for m in _segments(a.citation):
            if m["source"].startswith("Tian Y"):
                named = {"THA-VAs" if w == "THA-Vas" else w for w in re.findall(r"[A-Za-z0-9-]+", m["quote"])}
                assert named & TIAN_REGIONS == _tian(a), a.term


def test_hippocampus_keeps_the_hcpmmp_area(shipped):
    ids = {a.term: a.ids for a in shipped}["hippocampus"]
    assert {"hcpmmp1:L_H", "hcpmmp1:R_H"} < set(ids)


def _real_catalog():
    """Region ids of the data folder MENTI_DATA names, by atlas, for the atlases the alias table uses."""
    root = os.environ.get("MENTI_DATA")
    if not root or not (Path(root) / "catalog.json").is_file():
        return {}
    cat = json.loads((Path(root) / "catalog.json").read_text())
    found = {}
    for region in cat.get("regions", []):
        atlas = region["id"].partition(":")[0]
        if atlas in ("hcpmmp1", "tians4"):
            found.setdefault(atlas, set()).add(region["id"])
    return found


def test_every_id_exists_in_a_built_catalog(shipped):
    found = _real_catalog()
    if not found:
        pytest.skip("MENTI_DATA does not point at a data folder with the hcpmmp1 or tians4 atlas")
    used = {rid for a in shipped for rid in a.ids if rid.partition(":")[0] in found}
    assert not sorted(used - set().union(*found.values()))
