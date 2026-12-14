"""Bat species to group mapping shared by exports and bulk tag replace.

The groups are the genus labels of the bat taxonomy (Myotis, Nyctalus,
Pipistrellus, Plecotus, Rhinolophus), read from the species catalog. A species
belongs to a genus label when the label lists it as a member; a merged class
(e.g. ``Mmys-complex``) belongs to it when all its members do. Species of a
genus without a label (Eptesicus, Vespertilio, Hypsugo, ...) have no group.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from sonari.utils.species_catalog import entry_names, load_catalog

SPECIES_TAG_KEY = "species"
GROUP_TAG_KEY = "group"


def _is_genus_label(entry: dict[str, Any]) -> bool:
    scientific = entry["scientific"]
    return bool(entry.get("members")) and " " not in scientific and "/" not in scientific


@cache
def _bat_group_members() -> dict[str, tuple[dict[str, Any], ...]]:
    """Genus label → catalog entries in it (the label itself, its species and merged classes)."""
    bats = [e for e in load_catalog() if e["group"] == "Bat" and e.get("code")]
    groups: dict[str, tuple[dict[str, Any], ...]] = {}
    for label in sorted((e for e in bats if _is_genus_label(e)), key=lambda e: e["scientific"]):
        members = set(label["members"])
        groups[label["scientific"]] = tuple(
            e
            for e in bats
            if e is label
            or e["code"] in members
            or (e.get("members") and not _is_genus_label(e) and set(e["members"]) <= members)
        )
    return groups


@cache
def bat_groups() -> dict[str, str]:
    """Tag value (any name of a catalog entry, as written) → its genus label."""
    return {
        name: group
        for group, entries in _bat_group_members().items()
        for entry in entries
        for name in entry_names(entry)
    }


def replaceable_bat_groups() -> tuple[str, ...]:
    """Groups offered by the "replace with group" tag action."""
    return tuple(_bat_group_members())


def species_in_group(group: str) -> list[str]:
    """Species tag values that belong to ``group``."""
    return [name for entry in _bat_group_members().get(group, ()) for name in entry_names(entry)]


def bat_group_species() -> dict[str, list[str]]:
    """Every group with the species tag values that belong to it."""
    return {group: species_in_group(group) for group in replaceable_bat_groups()}


def bat_group_of(tag_value: str) -> str:
    """The group of a species tag value, or the value itself if it has none."""
    return bat_groups().get(tag_value, tag_value)
