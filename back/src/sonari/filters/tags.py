"""Filters for tags."""

from sqlalchemy import Select, or_, select

from sonari import models
from sonari.filters import base
from sonari.services.label_resolution import effective_links

__all__ = [
    "KeyFilter",
    "ValueFilter",
    "SearchFilter",
    "TagFilter",
]


KeyFilter = base.string_filter(models.Tag.key)
"""Filter tags by key."""

ValueFilter = base.string_filter(models.Tag.value)
"""Filter tags by value."""


class SearchFilter(base.SearchFilter):
    """Search tags by key or value, and species tags by any name of their species.

    ``species:Ppip`` is found by "Ppip", "Pipistrellus pipistrellus",
    "Zwergfledermaus" and "Common Pipistrelle". Aliases are not searched.
    """

    def filter(self, query: Select) -> Select:
        if not self.search:
            return query
        term = f"%{self.search}%"
        Species = models.Species
        named = select(Species.id).where(
            or_(
                Species.code.ilike(term),
                Species.scientific_name.ilike(term),
                Species.name_de.ilike(term),
                Species.name_en.ilike(term),
            )
        )
        return query.where(
            or_(
                models.Tag.key.ilike(term),
                models.Tag.value.ilike(term),
                models.Tag.species_id.in_(named),
            )
        )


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
