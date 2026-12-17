# SPDX-License-Identifier: Apache-2.0
"""Alias table: term -> candidate region ids, each entry with a required citation."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .data import MentiError

DEFAULT_ALIASES = Path(__file__).with_name("aliases.yaml")


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


@dataclass(frozen=True)
class Alias:
    term: str
    ids: tuple[str, ...]
    citation: str


def load_aliases(path: Path | None = None) -> list[Alias]:
    path = Path(path) if path else DEFAULT_ALIASES
    try:
        doc = yaml.safe_load(path.read_text())
    except FileNotFoundError:
        raise MentiError(f"alias file not found: {path}") from None
    except yaml.YAMLError as exc:
        raise MentiError(f"invalid YAML in {path}: {exc}") from None
    if doc is None:
        return []
    if not isinstance(doc, dict) or not isinstance(doc.get("aliases", []), list):
        raise MentiError(f"{path}: expected a mapping with an 'aliases' list")
    out: list[Alias] = []
    seen: dict[str, int] = {}
    for n, entry in enumerate(doc.get("aliases") or [], start=1):
        where = f"{path}: alias entry {n}"
        if not isinstance(entry, dict):
            raise MentiError(f"{where} is not a mapping")
        term, ids, citation = entry.get("term"), entry.get("ids"), entry.get("citation")
        if not isinstance(term, str) or not term.strip():
            raise MentiError(f"{where} has no term")
        if not isinstance(citation, str) or not citation.strip():
            raise MentiError(f"{where} ({term!r}) has no citation; every alias needs one")
        if (not isinstance(ids, list) or not ids
                or not all(isinstance(i, str) and ":" in i for i in ids)):
            raise MentiError(f"{where} ({term!r}) needs a list of '<atlas>:<label>' ids")
        key = normalize(term)
        if key in seen:
            raise MentiError(f"{where} ({term!r}) repeats the term of alias entry {seen[key]}; "
                             "list all of a term's ids in one entry")
        seen[key] = n
        out.append(Alias(term.strip(), tuple(ids), citation.strip()))
    return out
