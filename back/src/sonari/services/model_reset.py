"""Hand sound events back to the model: reset to model label (sonari#154, design note §8.9).

A reset removes the human labels and rejections on the keys the model writes, gives the
event back to the model user, and, for a box the user moved, restores the box and model
labels from before the move. The state before the reset is kept as a version with reason
``reset``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import models
from sonari.core.call_levels import CALL_LEVEL_FEATURE_NAMES
from sonari.models import INCLUDE_VERSIONS
from sonari.services import sound_event_history as history
from sonari.services.label_resolution import HUMAN, MODEL_USERNAMES, REJECTED

__all__ = [
    "MODEL_KEYS",
    "RESET",
    "ResetResult",
    "model_user_ids",
    "reset_to_model",
    "NothingToUndo",
    "undo_reset",
]

#: Tag keys the model writes; a reset removes human labels and rejections on these only.
MODEL_KEYS = ("species", "type", "pass", "pass_state")

RESET = history.RESET

Sea = models.SoundEventAnnotation
SeaTag = models.SoundEventAnnotationTag
SeaFeature = models.SoundEventAnnotationFeature

#: Features a restore copies back with the box: confidence and the call levels measured in it.
_CONFIDENCE_PREFIXES = history.CONFIDENCE_PREFIXES
_TAG_COLUMNS = ("tag_id", "created_by_id", "created_on", "source_class", "confidence", "postprocess_revision_id")
_CHUNK = 1000


@dataclass
class ResetResult:
    """Which events a reset changed."""

    reset: list[int] = field(default_factory=list)
    skipped: list[int] = field(default_factory=list)
    """Nothing to reset: the model owns them and no human label or rejection is left."""
    unavailable: list[int] = field(default_factory=list)
    """No model state to go back to: boxes drawn by a human, or edited before versions."""


async def model_user_ids(session: AsyncSession) -> set[UUID]:
    """Ids of the users that write model labels."""
    return set(await session.scalars(select(models.User.id).where(models.User.username.in_(MODEL_USERNAMES))))


def _is_model_link(model_ids: set[UUID]) -> ColumnElement[bool]:
    return and_(
        SeaTag.created_by_id.in_(model_ids),
        or_(SeaTag.source_class.is_(None), SeaTag.source_class.not_in([HUMAN, REJECTED])),
    )


def _is_human_or_rejection(model_ids: set[UUID]) -> ColumnElement[bool]:
    return or_(
        SeaTag.source_class.in_([HUMAN, REJECTED]),
        and_(
            SeaTag.source_class.is_(None),
            or_(SeaTag.created_by_id.is_(None), SeaTag.created_by_id.not_in(model_ids)),
        ),
    )


def _on_model_keys() -> ColumnElement[bool]:
    return SeaTag.tag_id.in_(select(models.Tag.id).where(models.Tag.key.in_(MODEL_KEYS)))


def _is_restored_feature() -> ColumnElement[bool]:
    return or_(
        SeaFeature.name.in_([*_CONFIDENCE_PREFIXES, *CALL_LEVEL_FEATURE_NAMES]),
        *[SeaFeature.name.like(f"{prefix}:%") for prefix in _CONFIDENCE_PREFIXES],
    )


def _chunks(ids: Sequence[int]) -> Iterable[Sequence[int]]:
    for start in range(0, len(ids), _CHUNK):
        yield ids[start : start + _CHUNK]


async def _candidates(session: AsyncSession, event_ids: Sequence[int], model_ids: set[UUID]) -> list[int]:
    """Live events a reset may change: owned by a human, with human labels or rejections, or moved."""
    human_label = (
        select(SeaTag.id)
        .where(SeaTag.sound_event_annotation_id == Sea.id, _on_model_keys(), _is_human_or_rejection(model_ids))
        .correlate(Sea)
        .exists()
    )
    found: list[int] = []
    for chunk in _chunks(event_ids):
        query = select(Sea.id).where(
            Sea.id.in_(chunk),
            or_(
                Sea.created_by_id.is_(None),
                Sea.created_by_id.not_in(model_ids),
                human_label,
                and_(Sea.detector_user_id.is_not(None), Sea.detector_box_index.is_(None)),
            ),
        )
        found.extend(await session.scalars(query))
    return sorted(found)


async def _latest_version(session: AsyncSession, event_id: int, condition: ColumnElement[bool]):
    query = (
        select(
            Sea.id,
            Sea.geometry_type,
            Sea.geometry,
            Sea.created_by_id,
            Sea.detector_run_id,
            Sea.detector_box_index,
        )
        .where(
            Sea.version_of_id == event_id,
            Sea.superseded_on.is_not(None),
            or_(Sea.version_reason.is_(None), Sea.version_reason != history.GUANO),
            condition,
        )
        .order_by(Sea.superseded_on.desc(), Sea.id.desc())
        .limit(1)
        .execution_options(**INCLUDE_VERSIONS)
    )
    return (await session.execute(query)).one_or_none()


async def _box_index_is_free(session: AsyncSession, event, version) -> bool:
    """Whether a moved box may take its old index back (§8.9 step 2)."""
    task, model = event.annotation_task_id, event.detector_user_id
    newest_run = await session.scalar(
        select(func.max(Sea.detector_run_id)).where(Sea.annotation_task_id == task, Sea.detector_user_id == model)
    )
    if version.detector_run_id is None or version.detector_run_id != newest_run:
        return False
    taken = await session.scalar(
        select(Sea.id)
        .where(
            Sea.annotation_task_id == task,
            Sea.detector_user_id == model,
            Sea.detector_box_index == version.detector_box_index,
        )
        .limit(1)
    )
    return taken is None


async def _restore_from(session: AsyncSession, event_id: int, version_id: int, model_ids: set[UUID]) -> None:
    """Replace the event's model links and box features with those of a version."""
    await session.execute(delete(SeaTag).where(SeaTag.sound_event_annotation_id == event_id, _is_model_link(model_ids)))
    links = (
        await session.execute(
            select(*(getattr(SeaTag, column) for column in _TAG_COLUMNS)).where(
                SeaTag.sound_event_annotation_id == version_id, _is_model_link(model_ids)
            )
        )
    ).all()
    if links:
        await session.execute(
            insert(SeaTag),
            [{"sound_event_annotation_id": event_id, **dict(zip(_TAG_COLUMNS, link, strict=True))} for link in links],
        )
    await session.execute(
        delete(SeaFeature).where(SeaFeature.sound_event_annotation_id == event_id, _is_restored_feature())
    )
    features = (
        await session.execute(
            select(SeaFeature.name, SeaFeature.value, SeaFeature.created_on).where(
                SeaFeature.sound_event_annotation_id == version_id, _is_restored_feature()
            )
        )
    ).all()
    if features:
        await session.execute(
            insert(SeaFeature),
            [
                {"sound_event_annotation_id": event_id, "name": name, "value": value, "created_on": created_on}
                for name, value, created_on in features
            ],
        )


async def _reset_one(session: AsyncSession, event_id: int, model_ids: set[UUID]) -> bool:
    event = (
        await session.execute(
            select(
                Sea.id,
                Sea.annotation_task_id,
                Sea.detector_user_id,
                Sea.detector_box_index,
            ).where(Sea.id == event_id)
        )
    ).one_or_none()
    if event is None:
        return False

    values: dict = {}
    version = None
    if event.detector_user_id is None:
        # Written before per-stage writes (sonari#150): back to the latest state the model owned.
        version = await _latest_version(session, event_id, Sea.created_by_id.in_(model_ids))
        if version is None:
            return False
        values["created_by_id"] = version.created_by_id
    else:
        values["created_by_id"] = event.detector_user_id
        if event.detector_box_index is None:
            # The user moved the box: back to its state just before the first move.
            version = await _latest_version(session, event_id, Sea.detector_box_index.is_not(None))
            if version is not None and await _box_index_is_free(session, event, version):
                values["detector_box_index"] = version.detector_box_index
                values["detector_run_id"] = version.detector_run_id

    if version is not None:
        values["geometry_type"] = version.geometry_type
        values["geometry"] = version.geometry
        await _restore_from(session, event_id, version.id, model_ids)

    await session.execute(
        delete(SeaTag).where(
            SeaTag.sound_event_annotation_id == event_id,
            _on_model_keys(),
            _is_human_or_rejection(model_ids),
        )
    )
    await session.execute(
        update(Sea).where(Sea.id == event_id).values(**values).execution_options(synchronize_session=False)
    )
    return True


async def reset_to_model(
    session: AsyncSession,
    event_ids: Iterable[int],
    user_id: UUID | None,
) -> ResetResult:
    """Reset live events to their model labels; the caller commits.

    The reset is an edit session of its own, so every reset event gets a version with
    reason ``reset``, also right after other edits.
    """
    ids = sorted(set(event_ids))
    model_ids = await model_user_ids(session)
    candidates = await _candidates(session, ids, model_ids)
    ctx = history.EditContext(user_id=user_id)
    pending = await history.capture(session, candidates, ctx)

    result = ResetResult(skipped=[event_id for event_id in ids if event_id not in set(candidates)])
    for event_id in candidates:
        if await _reset_one(session, event_id, model_ids):
            result.reset.append(event_id)
        else:
            result.unavailable.append(event_id)
    await history.save(session, pending, ctx, result.reset, reason=RESET)
    await session.flush()
    return result


class NothingToUndo(Exception):
    """The event has no reset to undo, or changed after it."""


async def undo_reset(session: AsyncSession, event_id: int, user_id: UUID | None) -> None:
    """Put a live event back to its state before its last reset; the caller commits.

    Only while the reset is the event's latest change: the version the reset saved holds
    the state before it (box, owner, box index, every link and feature). The undo is an
    edit session of its own and keeps the state after the reset as a version.
    """
    latest = (
        await session.execute(
            select(Sea.id, Sea.version_reason, Sea.geometry_type, Sea.geometry, Sea.created_by_id)
            .add_columns(Sea.detector_user_id, Sea.detector_run_id, Sea.detector_box_index)
            .where(Sea.version_of_id == event_id, Sea.superseded_on.is_not(None))
            .order_by(Sea.superseded_on.desc(), Sea.id.desc())
            .limit(1)
            .execution_options(**INCLUDE_VERSIONS)
        )
    ).one_or_none()
    if latest is None or latest.version_reason != RESET:
        raise NothingToUndo("This sound event changed after the reset, or was never reset.")

    ctx = history.EditContext(user_id=user_id)
    pending = await history.capture(session, [event_id], ctx)

    await session.execute(delete(SeaTag).where(SeaTag.sound_event_annotation_id == event_id))
    links = (
        await session.execute(
            select(*(getattr(SeaTag, column) for column in _TAG_COLUMNS)).where(
                SeaTag.sound_event_annotation_id == latest.id
            )
        )
    ).all()
    if links:
        await session.execute(
            insert(SeaTag),
            [{"sound_event_annotation_id": event_id, **dict(zip(_TAG_COLUMNS, link, strict=True))} for link in links],
        )
    await session.execute(delete(SeaFeature).where(SeaFeature.sound_event_annotation_id == event_id))
    features = (
        await session.execute(
            select(SeaFeature.name, SeaFeature.value, SeaFeature.created_on).where(
                SeaFeature.sound_event_annotation_id == latest.id
            )
        )
    ).all()
    if features:
        await session.execute(
            insert(SeaFeature),
            [
                {"sound_event_annotation_id": event_id, "name": name, "value": value, "created_on": created_on}
                for name, value, created_on in features
            ],
        )
    await session.execute(
        update(Sea)
        .where(Sea.id == event_id)
        .values(
            geometry_type=latest.geometry_type,
            geometry=latest.geometry,
            created_by_id=latest.created_by_id,
            detector_user_id=latest.detector_user_id,
            detector_run_id=latest.detector_run_id,
            detector_box_index=latest.detector_box_index,
        )
        .execution_options(synchronize_session=False)
    )
    await history.save(session, pending, ctx, [event_id])
    await session.flush()
