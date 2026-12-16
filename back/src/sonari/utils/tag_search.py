"""How a search text matches a tag or species name (sonari#160).

One set of rules for the server's tag search and the browser's tag pickers
(``front/src/utils/tagSearch.ts`` implements the same rules; keep both in step):

1. Both sides are folded: lower case, accents dropped (``ä`` → ``a``), ``ß`` → ``ss``,
   punctuation as spaces, single spaces.
2. A name matches in one of these tiers, best first:

   ======== =================================================================
   EXACT    the whole name, e.g. "amsel" → "Amsel"
   PREFIX   the start of the name, e.g. "zwerg" → "Zwergfledermaus"
   WORD     the start of a later word, e.g. "merula" → "Turdus merula"
   INSIDE   anywhere inside a word, e.g. "fleder" → "Zwergfledermaus"
   WORDS    every word of a search of several words starts a word of the name,
            in any order, e.g. "pipistrellus nathusii" → "Pipistrellus nathusii"
            and "nathusii pipistrellus"
   TYPO     one wrong, missing, extra or swapped letter (two from eight letters
            on) against the whole name, a word of it or its start, e.g.
            "zwergfeldermaus" → "Zwergfledermaus"
   ======== =================================================================

3. Short searches match less, so that two letters don't find half the list:
   INSIDE needs three letters, TYPO four.
"""

from __future__ import annotations

import re
import unicodedata
from enum import IntEnum
from functools import cache, lru_cache
from typing import Iterable

__all__ = [
    "Tier",
    "fold",
    "match_tier",
    "best_match",
    "matching_species_names",
]


class Tier(IntEnum):
    """How well a search matches a name; lower is better."""

    EXACT = 0
    PREFIX = 1
    WORD = 2
    INSIDE = 3
    WORDS = 4
    TYPO = 5


#: Fewest letters a search needs for a match inside a word, and for a typo.
MIN_INSIDE = 3
MIN_TYPO = 4
#: From this many letters on, a search may have two typos instead of one.
TWO_TYPOS_FROM = 8

_NOT_WORD = re.compile(r"[^0-9a-z]+")


def fold(text: str) -> str:
    """Fold text for matching: lower case, no accents, ``ß`` as ``ss``, words split by single spaces."""
    text = unicodedata.normalize("NFKD", text.lower().replace("ß", "ss"))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(_NOT_WORD.sub(" ", text).split())


def _typos_allowed(query: str) -> int:
    if len(query) < MIN_TYPO:
        return 0
    return 2 if len(query) >= TWO_TYPOS_FROM else 1


def _within(a: str, b: str, limit: int) -> bool:
    """Whether ``a`` and ``b`` differ by at most ``limit`` edits (adjacent swaps count as one)."""
    if abs(len(a) - len(b)) > limit:
        return False
    previous2: list[int] = []
    previous = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        current = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                current[j] = min(current[j], previous2[j - 2] + 1)
        # A swap reaches back two rows, so stop only when two rows in a row are over.
        if min(current) > limit and min(previous) > limit:
            return False
        previous2, previous = previous, current
    return previous[len(b)] <= limit


def match_tier(query: str, name: str) -> Tier | None:
    """How a folded search matches a folded name, or None."""
    if not query or not name:
        return None
    if name == query:
        return Tier.EXACT
    if name.startswith(query):
        return Tier.PREFIX
    words = name.split(" ")
    if any(word.startswith(query) for word in words[1:]):
        return Tier.WORD
    if len(query) >= MIN_INSIDE and query in name:
        return Tier.INSIDE
    parts = query.split(" ")
    if len(parts) > 1 and all(any(word.startswith(part) for word in words) for part in parts):
        return Tier.WORDS
    limit = _typos_allowed(query)
    if limit:
        targets = [name, *words]
        # While typing, the search is the start of the name: compare it with a start as long.
        targets += [target[: len(query)] for target in (name, *words) if len(target) > len(query)]
        if any(_within(query, target, limit) for target in targets):
            return Tier.TYPO
    return None


def best_match(query: str, names: Iterable[str]) -> tuple[Tier, str] | None:
    """Return the best tier among ``names`` and the name that reached it (the first on a tie)."""
    folded = fold(query)
    best: tuple[Tier, str] | None = None
    for name in names:
        tier = match_tier(folded, fold(name))
        if tier is not None and (best is None or tier < best[0]):
            best = (tier, name)
            if tier == Tier.EXACT:
                break
    return best


@cache
def _catalog_names() -> tuple[tuple[str, str], ...]:
    """(folded, normalized) for every name in the species catalog, aliases included."""
    from sonari.utils.species_catalog import entry_names, load_catalog, normalize_name

    names: dict[str, str] = {}
    for entry in load_catalog():
        for name in entry_names(entry):
            names.setdefault(normalize_name(name), fold(name))
    return tuple((folded, normalized) for normalized, folded in names.items())


@lru_cache(maxsize=1024)
def matching_species_names(query: str) -> dict[str, Tier]:
    """Catalog names (normalized as in ``species_name.name``) a search matches, with their tier.

    The catalog holds a few thousand names, so matching them in Python is quick; the
    result is cached per search text.
    """
    folded = fold(query)
    matches: dict[str, Tier] = {}
    for name, normalized in _catalog_names():
        tier = match_tier(folded, name)
        if tier is not None:
            matches[normalized] = tier
    return matches
