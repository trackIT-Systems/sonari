"""Confidence of a sound event's labels (database-concept.md §8.4).

Since sonari#150, ecohub writes the confidence on each model tag link, per stage, and no
longer creates ``detection_confidence:*`` / ``species_confidence:*`` features. Events
written before keep their features and have no link confidence. Readers take the link's
confidence first and fall back to the features.

Export columns map the stages onto the two columns of before: ``detection_confidence`` is
the detector stage, ``species_confidence`` the species-list stage.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Optional

from sqlalchemy import and_, func, or_
from sqlalchemy.sql.elements import ColumnElement

from sonari import models

__all__ = [
    "CONFIDENCE_PREFIXES",
    "DETECTION_CONFIDENCE",
    "SPECIES_CONFIDENCE",
    "confidence_columns",
    "feature_confidence_clause",
    "link_confidence",
    "link_confidences",
    "max_feature_confidence",
]

DETECTION_CONFIDENCE = "detection_confidence"
SPECIES_CONFIDENCE = "species_confidence"

#: Confidence features as ecohub wrote them: "<prefix>:<tag value>", or the bare prefix in
#: older single-species imports.
CONFIDENCE_PREFIXES = (SPECIES_CONFIDENCE, DETECTION_CONFIDENCE)

#: Export column per stage of a link's confidence.
_COLUMN_OF_STAGE = {"detector": DETECTION_CONFIDENCE, "species_list": SPECIES_CONFIDENCE}

BIRDEDGE_USERNAME = "birdedge"


# --- SQL -----------------------------------------------------------------------------


def feature_confidence_clause(tag_creator_username) -> ColumnElement[bool]:
    """Feature that holds an old row's confidence, by the tag's creator (birdedge → species)."""
    feature = models.SoundEventAnnotationFeature
    return or_(
        and_(
            tag_creator_username == BIRDEDGE_USERNAME,
            feature.name.like(f"{SPECIES_CONFIDENCE}%"),
        ),
        and_(
            tag_creator_username.is_distinct_from(BIRDEDGE_USERNAME),
            feature.name.like(f"{DETECTION_CONFIDENCE}%"),
        ),
    )


def link_confidence(links, tag_creator_username) -> tuple[ColumnElement[bool], ColumnElement[float]]:
    """Join condition for the features and the confidence of a link of a joined event.

    Outer join ``models.SoundEventAnnotationFeature`` on the condition: it only matches when
    the link has no confidence of its own, so an old row reads its feature and a new one its
    link. The value is NULL when neither has one::

        on, value = link_confidence(links, creator.c.username)
        query.outerjoin(models.SoundEventAnnotationFeature, on).where(value > 0.5)
    """
    feature = models.SoundEventAnnotationFeature
    on = and_(
        feature.sound_event_annotation_id == links.sound_event_annotation_id,
        links.confidence.is_(None),
        feature_confidence_clause(tag_creator_username),
    )
    return on, func.coalesce(links.confidence, feature.value)


# --- Python --------------------------------------------------------------------------


def link_confidences(
    links: Iterable[models.SoundEventAnnotationTag],
    source_class: Optional[str] = None,
) -> dict[int, float]:
    """Per tag id: the highest confidence among the links (of one stage, if given)."""
    out: dict[int, float] = {}
    for link in links:
        if link.confidence is None or (source_class is not None and link.source_class != source_class):
            continue
        out[link.tag_id] = max(link.confidence, out.get(link.tag_id, link.confidence))
    return out


def max_feature_confidence(features: Iterable[models.SoundEventAnnotationFeature], prefix: str) -> float | None:
    """Highest value among the features named ``prefix`` or ``prefix:<label>``."""
    best = None
    for feature in features:
        if feature.name.startswith(prefix) and (best is None or feature.value > best):
            best = feature.value
    return best


def confidence_columns(
    annotation: models.SoundEventAnnotation,
    tag_ids: Optional[set[int]] = None,
) -> dict[str, float | None]:
    """``detection_confidence`` and ``species_confidence`` of an event for the exports.

    Needs ``tag_links`` and ``features`` loaded. With link confidences the columns are the
    detector and species-list stages, for the links of ``tag_ids`` if given; otherwise the
    highest feature of each prefix, as before.
    """
    columns: dict[str, float | None] = {DETECTION_CONFIDENCE: None, SPECIES_CONFIDENCE: None}
    links = [
        link
        for link in annotation.tag_links
        if link.confidence is not None and (tag_ids is None or link.tag_id in tag_ids)
    ]
    if any(link.confidence is not None for link in annotation.tag_links):
        for link in links:
            column = _COLUMN_OF_STAGE.get(link.source_class or "")
            if column is not None and (columns[column] is None or link.confidence > columns[column]):
                columns[column] = link.confidence
        return columns
    for prefix in (DETECTION_CONFIDENCE, SPECIES_CONFIDENCE):
        columns[prefix] = max_feature_confidence(annotation.features, prefix)
    return columns
