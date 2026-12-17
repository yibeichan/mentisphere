# SPDX-License-Identifier: Apache-2.0
"""Checks on the shipped alias table (src/menti/aliases.yaml)."""
import json
import os
import re
from pathlib import Path

import pytest

from menti.aliases import load_aliases, normalize

ID = re.compile(r"hcpmmp1:([LR])_([A-Za-z0-9-]+)")


@pytest.fixture(scope="module")
def shipped():
    return load_aliases()


def test_shipped_table_loads_and_is_not_empty(shipped):
    assert len(shipped) > 0


def test_every_id_is_an_hcpmmp_area_in_both_hemispheres(shipped):
    for a in shipped:
        sides = {"L": set(), "R": set()}
        for rid in a.ids:
            m = ID.fullmatch(rid)
            assert m, f"{a.term!r}: {rid!r} is not an hcpmmp1 area id"
            sides[m.group(1)].add(m.group(2))
        assert sides["L"] and sides["L"] == sides["R"], f"{a.term!r}: L and R areas differ"
        assert len(a.ids) == len(set(a.ids)), f"{a.term!r}: duplicate id"


def test_terms_are_unique(shipped):
    terms = [normalize(a.term) for a in shipped]
    assert len(terms) == len(set(terms))


def test_every_citation_gives_source_and_page(shipped):
    for a in shipped:
        assert "Glasser" in a.citation and "Nature 536:171-178" in a.citation, a.term
        assert re.search(r"p\. \d+", a.citation), f"{a.term!r}: citation has no page"


def _real_catalog():
    root = os.environ.get("MENTI_DATA")
    if not root or not (Path(root) / "catalog.json").is_file():
        return None
    cat = json.loads((Path(root) / "catalog.json").read_text())
    ids = {r["id"] for r in cat.get("regions", [])}
    return ids if any(i.startswith("hcpmmp1:") for i in ids) else None


def test_every_id_exists_in_a_built_hcpmmp_catalog(shipped):
    ids = _real_catalog()
    if ids is None:
        pytest.skip("MENTI_DATA does not point at a data folder with the hcpmmp1 atlas")
    missing = sorted({rid for a in shipped for rid in a.ids} - ids)
    assert not missing
