"""Species catalog: relates tags that name the same species and assigns groups.

The catalog (``sonari/catalogs/species.json``, read by
``sonari.utils.species_catalog``) lists species with their scientific name,
code, German and English name, tag group (Bat, Bird, ...) and aliases. Bat
entries are generated from the bat taxonomy (``sonari.cli.generate_bat_catalog``).
It is synced into the ``species`` and ``species_name`` tables on startup. Tags whose value matches a catalog name are linked to the
species and, if they have no group yet, put into the species' group.

Only unlinked tags are touched, so a group changed by hand is kept.
"""

from __future__ import annotations

import datetime
from typing import Any

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import models
from sonari.shared_cache_global import get_shared_cache
from sonari.utils.species_catalog import (
    CATALOG_PATH,
    _entry_names,
    bat_call_types,
    entry_names,
    load_catalog,
    load_catalog_document,
    normalize_name,
)

__all__ = [
    "CATALOG_PATH",
    "bat_call_types",
    "entry_names",
    "find_species",
    "load_catalog",
    "load_catalog_document",
    "normalize_name",
    "sync_species_catalog",
]


_ADVISORY_LOCK_ID = 726_000_001
"""Serializes the sync between workers starting at the same time (Postgres)."""


async def _ensure_groups(session: AsyncSession, names: set[str]) -> dict[str, int]:
    rows = (await session.execute(select(models.TagGroup.name, models.TagGroup.id))).all()
    by_name = {name.lower(): group_id for name, group_id in rows}
    for name in sorted(names):
        if name.lower() not in by_name:
            group = models.TagGroup(name=name, project_keywords="")
            session.add(group)
            await session.flush()
            by_name[name.lower()] = group.id
    return {name: by_name[name.lower()] for name in names}


async def sync_species_catalog(session: AsyncSession) -> tuple[int, int]:
    """Sync the catalog into the database and link unlinked tags.

    Idempotent. The caller commits. Returns (tags linked, tags assigned to
    a group).
    """
    if session.bind.dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _ADVISORY_LOCK_ID})

    entries = load_catalog()
    names_in_use = {entry["scientific"] for entry in entries}
    now = datetime.datetime.now(datetime.timezone.utc)
    group_ids = await _ensure_groups(session, {e["group"] for e in entries})

    # Species. A row whose scientific name became an alias (e.g. "Myotis spec." is now
    # "Myotis") is renamed in place, so tags linked to it stay linked.
    existing = {s.scientific_name: s for s in (await session.scalars(select(models.Species))).all()}
    for entry in entries:
        if entry["scientific"] in existing:
            continue
        renamed = next(
            (existing[name] for name in entry.get("aliases", []) if name in existing and name not in names_in_use),
            None,
        )
        if renamed is not None:
            del existing[renamed.scientific_name]
            renamed.scientific_name = entry["scientific"]
            existing[entry["scientific"]] = renamed
    # Codes are unique: free a code before another species takes it.
    code_of = {entry["scientific"]: entry.get("code") for entry in entries}
    for species in existing.values():
        if species.code is not None and code_of.get(species.scientific_name) != species.code:
            species.code = None
    await session.flush()
    for entry in entries:
        values = {
            "code": entry.get("code"),
            "name_de": entry.get("de") or "",
            "name_en": entry.get("en") or "",
            "group_id": group_ids[entry["group"]],
        }
        species = existing.get(entry["scientific"])
        if species is None:
            species = models.Species(scientific_name=entry["scientific"], **values)
            session.add(species)
            existing[entry["scientific"]] = species
        else:
            for k, v in values.items():
                setattr(species, k, v)
    await session.flush()

    # Names: diff against the database so restarts do not churn rows.
    desired = {name: existing[entry["scientific"]].id for entry in entries for name in _entry_names(entry)}
    current = dict((await session.execute(select(models.SpeciesName.name, models.SpeciesName.species_id))).all())
    stale = [name for name, species_id in current.items() if desired.get(name) != species_id]
    if stale:
        await session.execute(delete(models.SpeciesName).where(models.SpeciesName.name.in_(stale)))
    missing = [name for name, species_id in desired.items() if current.get(name) != species_id]
    if missing:
        await session.execute(
            insert(models.SpeciesName),
            [{"name": name, "species_id": desired[name], "created_on": now} for name in missing],
        )

    # Link tags that are not linked yet.
    group_of = {s.id: s.group_id for s in existing.values()}
    tags = (
        await session.execute(
            select(models.Tag.id, models.Tag.key, models.Tag.value, models.Tag.group_id).where(
                models.Tag.species_id.is_(None)
            )
        )
    ).all()
    linked_keys: list[tuple[str, str]] = []
    tags_grouped = 0
    for tag_id, key, value, group_id in tags:
        species_id = desired.get(normalize_name(value))
        if species_id is None:
            continue
        values: dict[str, Any] = {"species_id": species_id}
        if group_id is None and group_of.get(species_id) is not None:
            values["group_id"] = group_of[species_id]
            tags_grouped += 1
        await session.execute(update(models.Tag).where(models.Tag.id == tag_id).values(**values))
        linked_keys.append((key, value))

    cache = get_shared_cache()
    if cache is not None:
        for pk in linked_keys:
            cache.pop(("Tag", pk), None)

    return len(linked_keys), tags_grouped


async def find_species(session: AsyncSession, value: str) -> models.Species | None:
    """The catalog species a tag value names, if any."""
    return await session.scalar(
        select(models.Species)
        .join(models.SpeciesName, models.SpeciesName.species_id == models.Species.id)
        .where(models.SpeciesName.name == normalize_name(value))
    )
