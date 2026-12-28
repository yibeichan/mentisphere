# SPDX-License-Identifier: Apache-2.0
"""Resolve a term to candidate regions.

Tiers, in order: exact, alias, fuzzy. A region appears once, under its best
tier. Every match in every tier is returned; the caller picks, never this code.

exact   casefolded equality with a region's id, label or name, or with the
        label or name without its hemisphere part ("V1" for label "L_V1" or
        name "V1 (L)"), which matches every region of that name, in each
        hemisphere and each atlas that has one. A region matched exactly that
        an alias also names keeps that alias's citation. Regions whose id, label
        or name also has the term's letter case come first.
alias   casefolded equality with an alias term (citation attached)
fuzzy   term appears as a whole token inside the label, the label with spaces for
        underscores ("PFCl 1" in "LH_Cont_PFCl_1") or the name (score 0.95), or
        difflib ratio >= FUZZY_THRESHOLD. A fuzzy match is dropped when its digit
        tokens differ from the term's, so "parcel 1" never returns "parcel 10"
        or "parcel 3".
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from .aliases import Alias, normalize
from .data import Data, MentiError

FUZZY_THRESHOLD = 0.85
SUBSTRING_SCORE = 0.95
MIN_SUBSTRING_LEN = 3
TIERS = {"exact": 0, "alias": 1, "fuzzy": 2}


def _digits(text: str) -> list[str]:
    return re.findall(r"\d+", text)


def _fuzzy(term: str, text: str) -> float | None:
    if len(term) >= MIN_SUBSTRING_LEN and re.search(
        rf"(?<![0-9a-z]){re.escape(term)}(?![0-9a-z])", text
    ):
        return SUBSTRING_SCORE
    if _digits(term) != _digits(text):
        return None
    ratio = SequenceMatcher(None, term, text).ratio()
    return round(ratio, 4) if ratio >= FUZZY_THRESHOLD else None


HEMI_PREFIXES = {"L": ("L_", "LH_"), "R": ("R_", "RH_")}


def _spaced_label(region: dict[str, Any]) -> str | None:
    """`LH_Cont_PFCl_1` as `Cont PFCl 1 (L)`; None for a label without such parts."""
    hemi, label = region.get("hemisphere"), str(region["label"])
    for prefix in HEMI_PREFIXES.get(hemi, ()):
        if label.startswith(prefix) and "_" in label[len(prefix):]:
            return f"{label[len(prefix):].replace('_', ' ')} ({hemi})"
    return None


def _bare_forms(region: dict[str, Any]) -> list[str]:
    """Other exact forms: label and name without the region's own hemisphere part, and the label
    with spaces for underscores ("Vis 1" and "Vis 1 (L)" for "LH_Vis_1")."""
    hemi = region.get("hemisphere")
    if hemi not in HEMI_PREFIXES:
        return []
    out = []
    label, name = str(region["label"]), str(region["name"])
    for prefix in HEMI_PREFIXES[hemi]:
        if label.startswith(prefix):
            out.append(label[len(prefix):])
            break
    suffix = f" ({hemi})"
    if name.endswith(suffix):
        out.append(name[:-len(suffix)])
    spaced = _spaced_label(region)
    if spaced:
        out += [spaced[:-len(suffix)], spaced]
    return out


def _candidate(region: dict[str, Any], match_type: str, matched: str, score: float,
               citation: str | None = None) -> dict[str, Any]:
    return {
        "id": region["id"],
        "atlas": region["atlas"],
        "label": region["label"],
        "name": region["name"],
        "hemisphere": region.get("hemisphere"),
        "space": region.get("space"),
        "match_type": match_type,
        "matched_text": matched,
        "score": score,
        "alias_citation": citation,
    }


def resolve(data: Data, term: str, aliases: list[Alias], atlas: str | None = None
            ) -> tuple[list[dict[str, Any]], list[str]]:
    """Return (candidates, warnings)."""
    if atlas is not None and atlas not in data.atlases:
        raise MentiError(f"unknown atlas {atlas!r}; available: {', '.join(sorted(data.atlases))}")
    q = normalize(term)
    if not q:
        raise MentiError("empty search term")
    regions = [r for r in data.regions if atlas is None or r["atlas"] == atlas]
    by_id = {r["id"]: r for r in regions}
    found: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    typed = " ".join(term.split())
    same_case: set[str] = set()

    def offer(cand: dict[str, Any]) -> None:
        cur = found.get(cand["id"])
        if cur is not None and cand["alias_citation"] and not cur["alias_citation"]:
            cur["alias_citation"] = cand["alias_citation"]
        if cur is None or (TIERS[cand["match_type"]], -cand["score"]) < (
                TIERS[cur["match_type"]], -cur["score"]):
            found[cand["id"]] = cand

    for r in regions:
        forms = [text for text in [str(r[f]) for f in ("id", "label", "name")] + _bare_forms(r)
                 if normalize(text) == q]
        if forms:
            cased = [text for text in forms if " ".join(text.split()) == typed]
            if cased:
                same_case.add(r["id"])
            offer(_candidate(r, "exact", (cased or forms)[0], 1.0))

    for alias in aliases:
        if normalize(alias.term) != q:
            continue
        missing: dict[str, list[str]] = {}
        for rid in alias.ids:
            if rid in by_id:
                offer(_candidate(by_id[rid], "alias", alias.term, 1.0, alias.citation))
            elif atlas is None or rid.split(":", 1)[0] == atlas:
                missing.setdefault(rid.split(":", 1)[0], []).append(rid)
        for key, rids in missing.items():
            if key not in data.atlases:
                warnings.append(f"alias {alias.term!r} names {len(rids)} region(s) of atlas {key!r}, "
                                "which is not in this data folder")
            else:
                warnings.append(f"alias {alias.term!r} names {', '.join(rids)}, "
                                "which this data folder does not have")

    for r in regions:
        best = None
        for text in (str(r["label"]), str(r["name"]), _spaced_label(r)):
            score = _fuzzy(q, normalize(text)) if text else None
            if score is not None and (best is None or score > best[0]):
                best = (score, text)
        if best:
            offer(_candidate(r, "fuzzy", best[1], best[0]))

    ordered = sorted(found.values(),
                     key=lambda c: (TIERS[c["match_type"]], -c["score"], c["id"] not in same_case,
                                    c["atlas"], c["id"]))
    return ordered, warnings
