"""What reviewers did with the model's predictions, from the edit history.

Both the project stats and the corrections CSV export read the database only:

- A *prediction* is an imported sound event with a detector confidence. Detectors always
  write one, edits remove it from the live event, and versions keep it. Since sonari#150 a
  model writes its labels per stage, with the confidence on the link and no feature: an
  event with such a link is a prediction too.
- Tags compare in one stage: the request's, else the project's default (sonari#151). The
  labels that show there count, as the resolver decides (human labels win per key).
- An edited event is compared through its oldest version: the state before the first
  edit against the live event, or a delete.
- Untouched predictions in completed or verified tasks count as confirmed.
- Tags of the other events in those tasks count as added by reviewers.

Edits made before versions existed left no version; the GUANO files next to the audio
still hold those predictions, and the corrections export can read them instead
(``prediction_corrections``, sonari#158).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Sequence

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from sonari import models, schemas
from sonari.models import INCLUDE_VERSIONS
from sonari.services import sound_event_history as history
from sonari.services.label_resolution import (
    MODEL_USERNAMES,
    STAGE_CHAINS,
    Link,
    current_stage,
    default_stage,
    resolve_links,
)
from sonari.services.prediction_corrections import (
    PREDICTED_KEYS,
    REVIEWED_STATES,
    CorrectionRow,
    Outcome,
    ProjectCorrections,
    ProjectSource,
    _recordings,
    _reviewed_tasks,
)
from sonari.services.species_codes import species_tag_code

__all__ = [
    "get_history_corrections",
    "get_prediction_history_stats",
]

logger = logging.getLogger(__name__)

Sea = models.SoundEventAnnotation
SeaTag = models.SoundEventAnnotationTag
SeaFeature = models.SoundEventAnnotationFeature

#: A Core alias of the table: inside a statement on live events it reaches versions (the
#: ORM filter only targets the mapped entity), and as its own FROM it isn't correlated
#: with the outer query's sound_event_annotation.
_sea_table = Sea.__table__.alias("sea_version")

_CHUNK = 1000

SPECIES_KEY = "species"

_BOUNDS_TOLERANCE = 1e-6


def _reviewed(project_id: int) -> tuple:
    """Conditions on annotation_task for tasks marked completed or verified."""
    return (
        models.AnnotationTask.annotation_project_id == project_id,
        exists(
            select(1).where(
                models.AnnotationStatusBadge.annotation_task_id == models.AnnotationTask.id,
                models.AnnotationStatusBadge.state.in_(REVIEWED_STATES),
            )
        ),
    )


def _reviewed_task_ids(project_id: int):
    return select(models.AnnotationTask.id).where(*_reviewed(project_id)).scalar_subquery()


def _is_confidence(name_column):
    return or_(*(name_column.startswith(prefix) for prefix in history.CONFIDENCE_PREFIXES))


def _has_confidence():
    return exists(select(1).where(SeaFeature.sound_event_annotation_id == Sea.id, _is_confidence(SeaFeature.name)))


def _has_staged_prediction():
    """Whether the event in the statement carries a model label of a stage (sonari#150)."""
    link = aliased(SeaTag)
    return exists(
        select(1).where(link.sound_event_annotation_id == Sea.id, link.source_class.in_(STAGE_CHAINS)).correlate(Sea)
    )


def _has_versions():
    """Whether the live event in the statement has versions."""
    return exists(
        select(_sea_table.c.id).where(
            _sea_table.c.version_of_id == Sea.id,
            _sea_table.c.superseded_on.is_not(None),
        )
    )


def _same_bounds(a: history.Bounds, b: history.Bounds) -> bool:
    return all(
        (x is None and y is None) or (x is not None and y is not None and abs(x - y) <= _BOUNDS_TOLERANCE)
        for x, y in zip(a, b, strict=True)
    )


def _chunks(ids: Sequence[int]):
    for start in range(0, len(ids), _CHUNK):
        yield ids[start : start + _CHUNK]


@dataclass
class _TagOutcomes:
    counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    box_changed: int = 0
    relabeled_to: dict[tuple[str, str], int] = field(default_factory=lambda: defaultdict(int))


@dataclass
class _Oldest:
    """The oldest version of an event: its state before the first edit."""

    version_id: int
    event_id: int | None
    task_id: int
    geometry: Any
    tags: set[tuple[str, str]] = field(default_factory=set)
    has_confidence: bool = False

    @property
    def bounds(self) -> history.Bounds:
        return history.geometry_bounds(self.geometry)

    @property
    def is_prediction(self) -> bool:
        return self.has_confidence


async def _shown_tags(
    session: AsyncSession, event_ids: Sequence[int], stage: str
) -> dict[int, tuple[set[tuple[str, str]], bool]]:
    """Per event (live or version): the (key, value) tags that show in ``stage``, and
    whether it carries a model label of a stage. Events without links are missing."""
    links: dict[int, list[Link]] = defaultdict(list)
    values: dict[int, tuple[str, str]] = {}
    for chunk in _chunks(sorted(set(event_ids))):
        for event_id, tag_id, key, value, source_class, username in await session.execute(
            select(
                SeaTag.sound_event_annotation_id,
                SeaTag.tag_id,
                models.Tag.key,
                models.Tag.value,
                SeaTag.source_class,
                models.User.username,
            )
            .join(models.Tag, models.Tag.id == SeaTag.tag_id)
            .outerjoin(models.User, models.User.id == SeaTag.created_by_id)
            .where(SeaTag.sound_event_annotation_id.in_(chunk))
        ):
            links[event_id].append(Link(tag_id, key, source_class, username in MODEL_USERNAMES))
            values[tag_id] = (key, value)
    return {
        event_id: (
            {values[link.tag_id] for link in resolve_links(event_links, stage)},
            any(link.source_class in STAGE_CHAINS for link in event_links),
        )
        for event_id, event_links in links.items()
    }


async def _oldest_versions(session: AsyncSession, task_ids, stage: str) -> list[_Oldest]:
    """Oldest version per event in the tasks."""
    rows = (
        await session.execute(
            select(Sea.id, Sea.version_of_id, Sea.annotation_task_id, Sea.geometry, Sea.superseded_on)
            .where(Sea.annotation_task_id.in_(task_ids), Sea.superseded_on.is_not(None))
            .execution_options(**INCLUDE_VERSIONS)
        )
    ).all()
    oldest: dict[object, tuple] = {}
    for row in rows:
        key = row.version_of_id if row.version_of_id is not None else ("gone", row.id)
        rank = (row.superseded_on, row.id)
        if key not in oldest or rank < oldest[key][0]:
            oldest[key] = (rank, row)
    result = {
        row.id: _Oldest(
            version_id=row.id,
            event_id=row.version_of_id,
            task_id=row.annotation_task_id,
            geometry=row.geometry,
        )
        for _, row in oldest.values()
    }
    ids = list(result)
    for version_id, (tags, staged) in (await _shown_tags(session, ids, stage)).items():
        result[version_id].tags = tags
        result[version_id].has_confidence = staged
    for chunk in _chunks(ids):
        for (version_id,) in await session.execute(
            select(SeaFeature.sound_event_annotation_id)
            .where(SeaFeature.sound_event_annotation_id.in_(chunk), _is_confidence(SeaFeature.name))
            .distinct()
        ):
            result[version_id].has_confidence = True
    return list(result.values())


@dataclass
class _Record:
    """One predicted tag, or one tag a reviewer added, in a reviewed task."""

    task_id: int
    outcome: Outcome
    key: str
    predicted_value: str | None
    final_tags: tuple[tuple[str, str], ...]
    box_changed: bool | None = None
    event_id: int | None = None
    """The live event; None when it was deleted."""
    source_id: int | None = None
    """The event or version that holds the prediction, for its confidence."""
    predicted_geometry: Any = None
    final_geometry: Any = None


@dataclass
class _Comparison:
    records: list[_Record] = field(default_factory=list)
    predicted_events: int = 0
    edited_events: int = 0


def _species_code(value: str) -> str:
    """The code a bat species name converts to; other values unchanged."""
    return species_tag_code(value) or value


async def _compare(session: AsyncSession, project_id: int) -> _Comparison:
    """Every predicted tag and every tag reviewers added, in the reviewed tasks."""
    reviewed = _reviewed_task_ids(project_id)
    stage = await default_stage(session, current_stage(), project_id=project_id) or "passes"
    result = _Comparison()

    # Live events without versions: untouched, or edited before versions existed. The
    # confidence features name the predicted species ("detection_confidence:<species>") and
    # survive some older edits, so a relabel shows even without a version. Events with
    # model labels per stage (sonari#150) have no features: every edit leaves a version, so
    # without one they are untouched and their model labels are the prediction.
    without_versions = (Sea.annotation_task_id.in_(reviewed), ~_has_versions())
    confidences: dict[int, set[str]] = defaultdict(set)
    for event_id, name in await session.execute(
        select(SeaFeature.sound_event_annotation_id, SeaFeature.name)
        .join(Sea, Sea.id == SeaFeature.sound_event_annotation_id)
        .where(*without_versions, _is_confidence(SeaFeature.name))
    ):
        confidences[event_id].add(name)
    for (event_id,) in await session.execute(select(Sea.id).where(*without_versions, _has_staged_prediction())):
        confidences.setdefault(event_id, set())
    shown = await _shown_tags(session, list(confidences), stage)
    live = await _live_events(session, list(confidences))

    for event_id, names in sorted(confidences.items()):
        task_id, geometry = live[event_id]
        tags = shown[event_id][0] if event_id in shown else set()
        # Older features name the species, the tag stores its code (sonari#156).
        predicted = {_species_code(name.split(":", 1)[1]) for name in names if ":" in name}
        if not names:
            predicted = {value for key, value in tags if key == SPECIES_KEY}

        def record(outcome: Outcome, key: str, value: str, final, _event_id=event_id, _task=task_id, _geo=geometry):
            result.records.append(
                _Record(
                    task_id=_task,
                    outcome=outcome,
                    key=key,
                    predicted_value=value,
                    final_tags=tuple(sorted(final)),
                    event_id=_event_id,
                    source_id=_event_id,
                    predicted_geometry=_geo,
                    final_geometry=_geo,
                )
            )

        edited = False
        for key, value in sorted(tags):
            # Call types, and every tag of older imports whose bare confidence name doesn't say
            # which species was predicted, can only count as kept.
            if key in PREDICTED_KEYS and (key != SPECIES_KEY or not predicted):
                record("confirmed", key, value, [(key, value)])
        for value in sorted(predicted):
            if (SPECIES_KEY, value) in tags:
                record("confirmed", SPECIES_KEY, value, [(SPECIES_KEY, value)])
                continue
            edited = True
            targets = [(k, v) for k, v in tags if history.pairable(SPECIES_KEY, k) and v not in predicted]
            record("relabeled" if targets else "tag_removed", SPECIES_KEY, value, targets)
        result.edited_events += edited
    result.predicted_events += len(confidences)

    # Events with versions: the oldest version against the live event.
    oldest = await _oldest_versions(session, reviewed, stage)
    current = await _current_events(session, [o.event_id for o in oldest if o.event_id is not None], stage)
    for version in sorted(oldest, key=lambda o: o.version_id):
        event = current.get(version.event_id) if version.event_id is not None else None
        if not version.is_prediction:
            # Drawn by a reviewer (or imported without confidence) and edited since.
            if event is not None:
                for key, value in sorted(event[1]):
                    if key in PREDICTED_KEYS:
                        result.records.append(
                            _Record(
                                task_id=version.task_id,
                                outcome="added",
                                key=key,
                                predicted_value=None,
                                final_tags=((key, value),),
                                event_id=version.event_id,
                                final_geometry=event[0],
                            )
                        )
            continue
        result.predicted_events += 1
        box_changed = event is not None and not _same_bounds(version.bounds, history.geometry_bounds(event[0]))
        now = event[1] if event is not None else set()
        changed = event is None or box_changed
        for key, value in sorted(version.tags):
            if key not in PREDICTED_KEYS:
                continue
            if event is None:
                outcome: Outcome = "event_deleted"
                final: list[tuple[str, str]] = []
            elif (key, value) in now:
                outcome, final = "confirmed", [(key, value)]
            else:
                changed = True
                final = [(k, v) for k, v in now if history.pairable(key, k)]
                outcome = "relabeled" if final else "tag_removed"
            result.records.append(
                _Record(
                    task_id=version.task_id,
                    outcome=outcome,
                    key=key,
                    predicted_value=value,
                    final_tags=tuple(sorted(final)),
                    box_changed=None if event is None else box_changed,
                    event_id=version.event_id if event is not None else None,
                    source_id=version.version_id,
                    predicted_geometry=version.geometry,
                    final_geometry=event[0] if event is not None else None,
                )
            )
        result.edited_events += changed

    # Drawn by reviewers and never edited since.
    for event_id, task_id, geometry, key, value in await session.execute(
        select(Sea.id, Sea.annotation_task_id, Sea.geometry, models.Tag.key, models.Tag.value)
        .join(SeaTag, SeaTag.sound_event_annotation_id == Sea.id)
        .join(models.Tag, models.Tag.id == SeaTag.tag_id)
        .where(*without_versions, ~_has_confidence(), ~_has_staged_prediction(), models.Tag.key.in_(PREDICTED_KEYS))
        .distinct()
        .order_by(Sea.id, models.Tag.key, models.Tag.value)
    ):
        result.records.append(
            _Record(
                task_id=task_id,
                outcome="added",
                key=key,
                predicted_value=None,
                final_tags=((key, value),),
                event_id=event_id,
                final_geometry=geometry,
            )
        )
    return result


async def get_prediction_history_stats(session: AsyncSession, project_id: int) -> schemas.PredictionHistoryStats:
    """Outcomes per predicted tag in the project's completed and verified tasks."""
    reviewed_tasks = await session.scalar(select(func.count(models.AnnotationTask.id)).where(*_reviewed(project_id)))
    comparison = await _compare(session, project_id)

    outcomes: dict[tuple[str, str], _TagOutcomes] = defaultdict(_TagOutcomes)
    added_counts: dict[tuple[str, str], int] = defaultdict(int)
    for record in comparison.records:
        if record.outcome == "added":
            for target in record.final_tags:
                added_counts[target] += 1
            continue
        entry = outcomes[(record.key, record.predicted_value or "")]
        entry.counts[record.outcome] += 1
        if record.box_changed:
            entry.box_changed += 1
        if record.outcome == "relabeled":
            for target in record.final_tags:
                entry.relabeled_to[target] += 1

    species = [
        schemas.PredictionCorrectionCount(
            key=key,
            value=value,
            predicted=sum(entry.counts.values()),
            confirmed=entry.counts["confirmed"],
            relabeled=entry.counts["relabeled"],
            tag_removed=entry.counts["tag_removed"],
            event_deleted=entry.counts["event_deleted"],
            box_changed=entry.box_changed,
            relabeled_to=[
                schemas.PredictionCorrectionTarget(key=k, value=v, count=c)
                for (k, v), c in sorted(entry.relabeled_to.items(), key=lambda item: (-item[1], item[0]))
            ],
        )
        for (key, value), entry in outcomes.items()
    ]
    species.sort(key=lambda s: (-s.predicted, s.key, s.value))

    return schemas.PredictionHistoryStats(
        reviewed_tasks=reviewed_tasks or 0,
        predicted_events=comparison.predicted_events,
        edited_events=comparison.edited_events,
        species=species,
        added=[
            schemas.PredictionCorrectionTarget(key=key, value=value, count=count)
            for (key, value), count in sorted(added_counts.items(), key=lambda item: (-item[1], item[0]))
        ],
    )


def _coords(geometry: Any) -> tuple[float, ...] | None:
    coordinates = getattr(geometry, "coordinates", None)
    if isinstance(coordinates, (list, tuple)) and all(isinstance(c, (int, float)) for c in coordinates):
        return tuple(float(c) for c in coordinates)
    return None


def _feature_confidence(features: dict[str, float], prefix: str, value: str) -> float | None:
    """``<prefix>:<value>``, a feature naming the same bat code, or the bare prefix."""
    if f"{prefix}:{value}" in features:
        return features[f"{prefix}:{value}"]
    code = species_tag_code(value)
    if code is not None:
        for name, confidence in features.items():
            head, _, named = name.partition(":")
            if head == prefix and named and species_tag_code(named) == code:
                return confidence
    return features.get(prefix)


async def _source_confidences(
    session: AsyncSession, source_ids: Sequence[int]
) -> tuple[dict[int, dict[str, float]], dict[int, dict[tuple[str, str | None], float]]]:
    """Per event or version: its confidence features, and link confidences by (value, stage)."""
    features: dict[int, dict[str, float]] = defaultdict(dict)
    links: dict[int, dict[tuple[str, str | None], float]] = defaultdict(dict)
    for chunk in _chunks(sorted(set(source_ids))):
        for event_id, name, value in await session.execute(
            select(SeaFeature.sound_event_annotation_id, SeaFeature.name, SeaFeature.value).where(
                SeaFeature.sound_event_annotation_id.in_(chunk), _is_confidence(SeaFeature.name)
            )
        ):
            features[event_id][name] = value
        for event_id, value, source_class, confidence in await session.execute(
            select(SeaTag.sound_event_annotation_id, models.Tag.value, SeaTag.source_class, SeaTag.confidence)
            .join(models.Tag, models.Tag.id == SeaTag.tag_id)
            .where(SeaTag.sound_event_annotation_id.in_(chunk), SeaTag.confidence.is_not(None))
        ):
            stage_key = (value, source_class)
            links[event_id][stage_key] = max(confidence, links[event_id].get(stage_key, confidence))
    return features, links


async def get_history_corrections(session: AsyncSession, project: schemas.AnnotationProject) -> ProjectCorrections:
    """Correction rows of a project from the edit history: one per predicted or added tag."""
    comparison = await _compare(session, project.id)
    tasks = await _reviewed_tasks(session, project.id)
    recordings = await _recordings(session, sorted({t.recording_id for t in tasks.values()}))
    features, links = await _source_confidences(
        session, [r.source_id for r in comparison.records if r.source_id is not None]
    )

    def confidence(record: _Record, stage: str, prefix: str) -> float | None:
        if record.source_id is None or record.predicted_value is None:
            return None
        by_stage = links.get(record.source_id, {})
        stages = (stage, None) if stage == "detector" else (stage,)
        for source_class in stages:
            if (record.predicted_value, source_class) in by_stage:
                return by_stage[(record.predicted_value, source_class)]
        if by_stage:
            return None
        return _feature_confidence(features.get(record.source_id, {}), prefix, record.predicted_value)

    rows: list[CorrectionRow] = []
    for record in sorted(comparison.records, key=lambda r: (r.task_id, r.event_id or 0, r.key, r.outcome)):
        task = tasks.get(record.task_id)
        if task is None:
            continue
        recording = recordings.get(task.recording_id)
        rows.append(
            CorrectionRow(
                annotation_project=project.name,
                annotation_task_id=task.id,
                task_start_time=task.start_time,
                task_end_time=task.end_time,
                review_status=task.review_status,
                reviewed_by=task.reviewed_by,
                reviewed_on=task.reviewed_on,
                recording_path=str(recording.path) if recording else "",
                recording_date=recording.date if recording else None,
                recording_time=recording.time if recording else None,
                station=recording.station if recording else None,
                detector=project.detector,
                model_version=None,
                source_file="",
                outcome=record.outcome,
                key=record.key,
                predicted_value=record.predicted_value,
                predicted_label=None,
                detection_confidence=confidence(record, "detector", "detection_confidence"),
                species_confidence=confidence(record, "species_list", "species_confidence"),
                final_values=[value for _, value in record.final_tags],
                box_changed=record.box_changed,
                sound_event_annotation_id=record.event_id,
                predicted_coords=_coords(record.predicted_geometry),
                final_coords=_coords(record.final_geometry),
            )
        )
    return ProjectCorrections(
        source=ProjectSource(project.detector),
        rows=rows,
        reviewed_tasks=len(tasks),
        recordings=len(recordings),
    )


async def _live_events(session: AsyncSession, event_ids: Sequence[int]) -> dict[int, tuple[int, Any]]:
    """Task id and geometry of live events."""
    events: dict[int, tuple[int, Any]] = {}
    for chunk in _chunks(sorted(set(event_ids))):
        for event_id, task_id, geometry in await session.execute(
            select(Sea.id, Sea.annotation_task_id, Sea.geometry).where(Sea.id.in_(chunk))
        ):
            events[event_id] = (task_id, geometry)
    return events


async def _current_events(
    session: AsyncSession, event_ids: Sequence[int], stage: str
) -> dict[int, tuple[Any, set[tuple[str, str]]]]:
    """Geometry and (key, value) tags that show in ``stage`` of the live events that still exist."""
    events: dict[int, tuple[Any, set[tuple[str, str]]]] = {}
    for chunk in _chunks(sorted(set(event_ids))):
        for event_id, geometry in await session.execute(select(Sea.id, Sea.geometry).where(Sea.id.in_(chunk))):
            events[event_id] = (geometry, set())
    # SQLite doesn't enforce FKs, so a deleted event can leave tag links behind.
    for event_id, (tags, _) in (await _shown_tags(session, list(events), stage)).items():
        if event_id in events:
            events[event_id][1].update(tags)
    return events


# ---------------------------------------------------------------------------
# GUANO backfill
# ---------------------------------------------------------------------------
