"""The species catalog file (``sonari/catalogs/species.json``), without database access.

Kept free of other Sonari imports, so utilities such as ``bat_groups`` can use
it without import cycles. ``sonari.api.species_catalog`` syncs it into the
database.
"""

from __future__ import annotations

import json
import unicodedata
from functools import cache
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).parent.parent / "catalogs" / "species.json"


def normalize_name(name: str) -> str:
    """Normalize a species name for matching: NFC, lower case, single spaces."""
    return " ".join(unicodedata.normalize("NFC", name).lower().split())


def entry_names(entry: dict[str, Any]) -> list[str]:
    """Names of a catalog entry as written: scientific, code, German, English, aliases."""
    names = [
        entry["scientific"],
        entry.get("code") or "",
        entry.get("de") or "",
        entry.get("en") or "",
        *entry.get("aliases", []),
    ]
    return list(dict.fromkeys(name for name in names if name))


def _entry_names(entry: dict[str, Any]) -> set[str]:
    """Normalized names of a catalog entry, for matching tag values."""
    return {normalize_name(name) for name in entry_names(entry)}


@cache
def load_catalog_document() -> dict[str, Any]:
    """The whole catalog file, including the taxonomy versions it was built from."""
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def bat_call_types() -> frozenset[str]:
    """Bat call types (``type:`` tag values) of the bat taxonomy the catalog was built from."""
    return frozenset(load_catalog_document()["taxonomies"]["bats"]["call_types"])


@cache
def load_catalog() -> tuple[dict[str, Any], ...]:
    """Load the catalog entries and check that no name points to two species."""
    entries = tuple(load_catalog_document()["species"])
    seen: dict[str, str] = {}
    for entry in entries:
        for name in _entry_names(entry):
            other = seen.setdefault(name, entry["scientific"])
            if other != entry["scientific"]:
                raise ValueError(f"Catalog name '{name}' is used by '{other}' and '{entry['scientific']}'")
    return entries


@cache
def _entries_by_name() -> dict[str, dict[str, Any]]:
    return {name: entry for entry in load_catalog() for name in _entry_names(entry)}


def find_entry(value: str) -> dict[str, Any] | None:
    """The catalog entry a tag value names (code, any name or alias, case-insensitive)."""
    return _entries_by_name().get(normalize_name(value))


def bat_code(value: str) -> str | None:
    """The taxonomy code of the bat a tag value names, or None if it names no bat with a code."""
    entry = find_entry(value)
    if entry is None or entry["group"] != "Bat":
        return None
    return entry.get("code")


def scientific_name(value: str) -> str:
    """The scientific name of the bat a tag value names; other values unchanged.

    Exports write bat species by scientific name, also when the tag stores the code.
    """
    entry = find_entry(value)
    if entry is None or entry["group"] != "Bat":
        return value
    return entry["scientific"]


def species_search_names() -> list[list[str]]:
    """Every name of every catalog species (scientific first, aliases last), for search."""
    return [entry_names(entry) for entry in load_catalog()]


def bat_species_names() -> list[dict[str, str]]:
    """Code, scientific, German and English name of every bat with a code, for display.

    Aliases are left out: they resolve stored values but are never shown or offered.
    """
    return [
        {
            "code": entry["code"],
            "scientific": entry["scientific"],
            "de": entry.get("de") or "",
            "en": entry.get("en") or "",
        }
        for entry in load_catalog()
        if entry["group"] == "Bat" and entry.get("code")
    ]
