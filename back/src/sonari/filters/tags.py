"""Filters for tags."""

from sqlalchemy import ColumnElement, Select, String, case, false, func, literal, or_, select, type_coerce

from sonari import models
from sonari.filters import base
from sonari.services.label_resolution import effective_links
from sonari.utils.tag_search import MIN_INSIDE, Tier, fold, matching_species_names

__all__ = [
    "KeyFilter",
    "ValueFilter",
    "SearchFilter",
    "TagFilter",
    "search_condition",
    "search_order",
]


KeyFilter = base.string_filter(models.Tag.key)
"""Filter tags by key."""

ValueFilter = base.string_filter(models.Tag.value)
"""Filter tags by value."""


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _text_tiers(column, search: str) -> dict[Tier, ColumnElement[bool]]:
    """Where a tag's key or value matches the search as typed (no typos: SQL can't fold)."""
    term = " ".join(search.lower().split())
    escaped = _escape(term)
    tiers = {
        Tier.EXACT: func.lower(column) == term,
        Tier.PREFIX: column.ilike(f"{escaped}%", escape="\\"),
        Tier.WORD: column.ilike(f"% {escaped}%", escape="\\"),
    }
    if len(term) >= MIN_INSIDE:
        tiers[Tier.INSIDE] = column.ilike(f"%{escaped}%", escape="\\")
    return tiers


def _search_ranks(search: str) -> list[tuple[str, ColumnElement[bool]]]:
    """Sort keys, best first, and the tags each covers: by key or value, or by any name of their species.

    Species names come from the catalog, aliases and known misspellings included, and
    match by the rules of :mod:`sonari.utils.tag_search`, typos too (sonari#160). On the
    same tier a tag's own key or value ranks before a name of its species.
    """
    ranks: list[tuple[str, ColumnElement[bool]]] = []
    text: dict[Tier, list[ColumnElement[bool]]] = {}
    for column in (models.Tag.value, models.Tag.key):
        for tier, condition in _text_tiers(column, search).items():
            text.setdefault(tier, []).append(condition)
    for tier, conditions in text.items():
        ranks.append((f"{int(tier)}0", or_(*conditions)))
    names_by_tier: dict[Tier, list[str]] = {}
    for name, tier in matching_species_names(search).items():
        names_by_tier.setdefault(tier, []).append(name)
    for tier, names in names_by_tier.items():
        species = select(models.SpeciesName.species_id).where(models.SpeciesName.name.in_(sorted(names)))
        ranks.append((f"{int(tier)}1", models.Tag.species_id.in_(species)))
    return sorted(ranks, key=lambda rank: rank[0])


def search_condition(search: str) -> ColumnElement[bool]:
    """Tags the search finds (see :func:`_search_ranks`)."""
    if not fold(search):
        return false()
    return or_(*(condition for _, condition in _search_ranks(search)))


def search_order(search: str) -> ColumnElement[str]:
    """Sort key for search results: best match first, then by value."""
    rank = case(*[(condition, literal(key)) for key, condition in _search_ranks(search)], else_=literal("99"))
    return type_coerce(rank, String) + func.lower(models.Tag.value)


class SearchFilter(base.SearchFilter):
    """Search tags by key, value, and species tags by any name of their species.

    ``species:Ppip`` is found by "Ppip", "Pipistrellus pipistrellus",
    "Zwergfledermaus", "Common Pipistrelle", by aliases and old spellings, and
    despite a typo ("Zwergfeldermaus"). ``species:Amsel`` and
    ``species:Turdus merula`` are both found by either name.
    """

    def filter(self, query: Select) -> Select:
        if not self.search or not self.search.strip():
            return query
        return query.where(search_condition(self.search))


class SoundEventAnnotationFilter(base.Filter):
    """Get tags for a sound event annotation."""

    eq: int | None = None

    def filter(self, query: Select) -> Select:
        """Filter tags by sound event annotation."""
        if self.eq is None:
            return query

        links = effective_links()
        return (
            query.join(
                links,
                links.tag_id == models.Tag.id,
            )
            .join(
                models.SoundEventAnnotation,
                models.SoundEventAnnotation.id == links.sound_event_annotation_id,
            )
            .where(models.SoundEventAnnotation.id == self.eq)
        )


class AnnotationTaskFilter(base.Filter):
    """Get tags for an annotation task."""

    eq: int | None = None

    def filter(self, query: Select) -> Select:
        """Filter tags by annotation task."""
        if self.eq is None:
            return query

        return (
            query.join(
                models.AnnotationTaskTag,
                models.AnnotationTaskTag.tag_id == models.Tag.id,
            )
            .join(
                models.AnnotationTask,
                models.AnnotationTask.id == models.AnnotationTaskTag.annotation_task_id,
            )
            .where(models.AnnotationTask.id == self.eq)
        )


TagFilter = base.combine(
    SearchFilter,
    key=KeyFilter,
    value=ValueFilter,
    sound_event_annotation=SoundEventAnnotationFilter,
    annotation_task=AnnotationTaskFilter,
)
