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
