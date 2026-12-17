"""Set-based SQL for bulk sound-event tag replace and delete."""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Iterable, Sequence
from uuid import UUID

from sqlalchemy import delete, exists, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import models, schemas
from sonari.api.sound_event_annotations import (
    CONFIDENCE_FEATURE_NAMES,
    ML_CONFIDENCE_USERNAMES,
    NO_REJECTION_KEYS,
    SINGLE_VALUE_KEYS,
)
from sonari.cache import invalidate_species_counts
from sonari.services import sound_event_history as history
from sonari.services.label_resolution import HUMAN, MODEL_USERNAMES, REJECTED, scoped_effective_links
from sonari.services.pass_tags import is_internal_tag

__all__ = [
    "BulkSoundEventTagReplaceParams",
    "BulkTagReplaceChunkResult",
    "invalidate_species_counts_for_tasks",
    "process_bulk_delete_sound_events_chunk",
    "process_bulk_tag_replace_chunk",
]

Sea = models.SoundEventAnnotation
SeaTag = models.SoundEventAnnotationTag
SeaFeature = models.SoundEventAnnotationFeature
Task = models.AnnotationTask


@dataclass(frozen=True)
class BulkSoundEventTagReplaceParams:
    """Resolved inputs for one bulk tag-replace request."""

    new_tag_id: int | None
    old_tag_id: int | None
    effective_replace_all: bool
    add_only: bool
    add_to_tagged: bool
    user_id: UUID
    retain_confidence: bool
    old_tag_ids: tuple[int, ...] = ()


@dataclass
class BulkTagReplaceChunkResult:
    tasks_updated: int
    sound_events_updated: int
    failures: list[schemas.AnnotationTaskBulkFailure]
    sound_events_skipped: int = 0


def _in_batches(ids: Sequence, size: int = 1000) -> Iterable[Sequence]:
    for start in range(0, len(ids), size):
        yield ids[start : start + size]


async def _shown_pairs(
    session: AsyncSession,
    task_ids: Sequence[int],
    params: BulkSoundEventTagReplaceParams,
) -> list[tuple[int, int, int, str]]:
    """(event, task, tag, key) of the labels the replace targets, as the request's stage shows them.

    Like the annotation view, a replace works on the labels shown (§8.6): a model label
    hidden by a human label of its key, or rejected earlier, isn't replaced.
    """
    if params.add_only:
        return []
    old_ids = params.old_tag_ids or ((params.old_tag_id,) if params.old_tag_id is not None else ())
    if not params.effective_replace_all and not old_ids:
        return []

    tag_scope = None
    if not params.effective_replace_all:
        # The rule works per key, so scope by the old tags' keys, never by single values.
        keys = select(models.Tag.key).where(models.Tag.id.in_(old_ids))
        tag_scope = lambda tag: tag.key.in_(keys)  # noqa: E731
    _, shown = scoped_effective_links(lambda event: event.annotation_task_id.in_(task_ids), tag_scope=tag_scope)
    query = (
        select(shown.c.sound_event_annotation_id, Sea.annotation_task_id, shown.c.tag_id, shown.c.tag_key)
        .join(Sea, Sea.id == shown.c.sound_event_annotation_id)
        .distinct()
    )
    if not params.effective_replace_all:
        query = query.where(shown.c.tag_id.in_(old_ids))
    # Pass bookkeeping isn't shown, so a replace of all labels leaves it (sonari#164).
    query = query.add_columns(shown.c.tag_value)
    return [tuple(row[:4]) for row in (await session.execute(query)).all() if not is_internal_tag(row[3], row[4])]


async def _remove_shown(
    session: AsyncSession,
    pairs: Sequence[tuple[int, int, int, str]],
    params: BulkSoundEventTagReplaceParams,
    model_ids: set[UUID],
    user_is_model: bool,
) -> set[int]:
    """Take the shown labels off, as × does (§8.8); returns the changed events.

    A model label gets a rejection and keeps its links, so a later revision can't bring it
    back. ``pass:`` and ``pass_state:`` labels and labels people set are deleted.
    """
    if not pairs or params.add_to_tagged:
        return set()
    wanted = {(event_id, tag_id): key for event_id, _, tag_id, key in pairs}
    event_ids = sorted({event_id for event_id, _ in wanted})
    tag_ids = sorted({tag_id for _, tag_id in wanted})

    links: dict[tuple[int, int], list] = {}
    for batch in _in_batches(event_ids):
        rows = await session.execute(
            select(
                SeaTag.id, SeaTag.sound_event_annotation_id, SeaTag.tag_id, SeaTag.created_by_id, SeaTag.source_class
            ).where(SeaTag.sound_event_annotation_id.in_(batch), SeaTag.tag_id.in_(tag_ids))
        )
        for row in rows.all():
            pair = (row.sound_event_annotation_id, row.tag_id)
            if pair in wanted:
                links.setdefault(pair, []).append(row)

    def by_model(link) -> bool:
        return link.created_by_id in model_ids and link.source_class not in (HUMAN, REJECTED)

    def by_human(link) -> bool:
        return link.source_class == HUMAN or (link.source_class is None and link.created_by_id not in model_ids)

    delete_ids: list[int] = []
    rejections: list[dict] = []
    now = datetime.datetime.now(datetime.timezone.utc)
    for pair, pair_links in links.items():
        rejects = (
            not user_is_model and wanted[pair] not in NO_REJECTION_KEYS and any(by_model(link) for link in pair_links)
        )
        if not rejects:
            delete_ids.extend(link.id for link in pair_links)
            continue
        delete_ids.extend(link.id for link in pair_links if by_human(link))
        if not any(link.source_class == REJECTED for link in pair_links):
            rejections.append(
                {
                    "sound_event_annotation_id": pair[0],
                    "tag_id": pair[1],
                    "created_by_id": params.user_id,
                    "created_on": now,
                    "source_class": REJECTED,
                }
            )

    for batch in _in_batches(delete_ids):
        await session.execute(delete(SeaTag).where(SeaTag.id.in_(batch)))
    if rejections:
        await session.execute(insert(SeaTag), rejections)
    return {event_id for event_id, _ in links}


async def _add_new_tag(
    session: AsyncSession,
    params: BulkSoundEventTagReplaceParams,
    event_ids: Sequence[int],
    model_ids: set[UUID],
) -> set[int]:
    """Add the new tag as a human label, as adding it by hand does (§8.8); returns changed events.

    Where the user rejected the tag earlier and the model wrote it, the rejection goes and
    the model's label shows again. Events that already have it as a human label are left.
    """
    if params.new_tag_id is None or not event_ids:
        return set()
    links: dict[int, list] = {}
    for batch in _in_batches(list(event_ids)):
        rows = await session.execute(
            select(SeaTag.id, SeaTag.sound_event_annotation_id, SeaTag.created_by_id, SeaTag.source_class).where(
                SeaTag.sound_event_annotation_id.in_(batch), SeaTag.tag_id == params.new_tag_id
            )
        )
        for row in rows.all():
            links.setdefault(row.sound_event_annotation_id, []).append(row)

    changed: set[int] = set()
    drop: list[int] = []
    rows_to_insert: list[dict] = []
    now = datetime.datetime.now(datetime.timezone.utc)
    for event_id in event_ids:
        event_links = links.get(event_id, [])
        rejections = [link.id for link in event_links if link.source_class == REJECTED]
        by_model = any(
            link.created_by_id in model_ids and link.source_class not in (HUMAN, REJECTED) for link in event_links
        )
        if rejections and by_model:
            drop.extend(rejections)
            changed.add(event_id)
            continue
        if any(
            link.source_class == HUMAN
            or (
                link.source_class is None
                and (link.created_by_id not in model_ids or link.created_by_id == params.user_id)
            )
            for link in event_links
        ):
            continue
        drop.extend(rejections)
        rows_to_insert.append(
            {
                "sound_event_annotation_id": event_id,
                "tag_id": params.new_tag_id,
                "created_by_id": params.user_id,
                "created_on": now,
            }
        )
        changed.add(event_id)

    for batch in _in_batches(drop):
        await session.execute(delete(SeaTag).where(SeaTag.id.in_(batch)))
    if rows_to_insert:
        await session.execute(insert(SeaTag), rows_to_insert)
    # Adding a species or type replaces the box's one; replacing A with C touches A only,
    # so a box of an older project with several species keeps the others (sonari#164).
    if params.add_only or params.add_to_tagged:
        await _drop_other_human_values(session, params.new_tag_id, sorted(changed), model_ids)
    return changed


async def _drop_other_human_values(
    session: AsyncSession,
    new_tag_id: int,
    event_ids: Sequence[int],
    model_ids: set[UUID],
) -> None:
    """Drop the human label a new species or type replaces on each box (sonari#164)."""
    key = await session.scalar(select(models.Tag.key).where(models.Tag.id == new_tag_id))
    if key not in SINGLE_VALUE_KEYS or not event_ids:
        return
    drop: list[int] = []
    for batch in _in_batches(list(event_ids)):
        rows = await session.execute(
            select(SeaTag.id, SeaTag.created_by_id, SeaTag.source_class)
            .join(models.Tag, models.Tag.id == SeaTag.tag_id)
            .where(SeaTag.sound_event_annotation_id.in_(batch), models.Tag.key == key, SeaTag.tag_id != new_tag_id)
        )
        drop.extend(
            row.id
            for row in rows.all()
            if row.source_class == HUMAN or (row.source_class is None and row.created_by_id not in model_ids)
        )
    for batch in _in_batches(drop):
        await session.execute(delete(SeaTag).where(SeaTag.id.in_(batch)))


async def _mark_seas_edited(
    session: AsyncSession,
    changed_sea_ids: set[int],
    params: BulkSoundEventTagReplaceParams,
) -> None:
    if not changed_sea_ids:
        return

    await session.execute(
        update(Sea)
        .where(Sea.id.in_(changed_sea_ids))
        .values(created_by_id=params.user_id),
    )

    if not params.retain_confidence:
        await session.execute(
            delete(SeaFeature).where(
                SeaFeature.sound_event_annotation_id.in_(changed_sea_ids),
                SeaFeature.name.in_(CONFIDENCE_FEATURE_NAMES),
            ),
        )


async def invalidate_species_counts_for_tasks(
    session: AsyncSession,
    task_ids: Sequence[int],
) -> None:
    if not task_ids:
        return

    result = await session.execute(
        select(Task.annotation_project_id)
        .where(Task.id.in_(task_ids))
        .distinct(),
    )
    for project_id in result.scalars().all():
        if project_id is not None:
            invalidate_species_counts(project_id)


async def process_bulk_tag_replace_chunk(
    session: AsyncSession,
    task_ids: list[int],
    params: BulkSoundEventTagReplaceParams,
    edit: history.EditContext | None = None,
) -> BulkTagReplaceChunkResult:
    """Apply tag replace for one chunk of task ids inside the current transaction."""
    failures: list[schemas.AnnotationTaskBulkFailure] = []

    existing_result = await session.execute(select(Task.id).where(Task.id.in_(task_ids)))
    existing_ids = set(existing_result.scalars().all())
    for task_id in task_ids:
        if task_id not in existing_ids:
            failures.append(
                schemas.AnnotationTaskBulkFailure(
                    annotation_task_id=task_id,
                    message="Annotation task not found.",
                ),
            )

    if not existing_ids:
        return BulkTagReplaceChunkResult(0, 0, failures)

    pairs = await _shown_pairs(session, list(existing_ids), params)
    if params.add_only:
        rows = await session.execute(
            select(Sea.id, Sea.annotation_task_id).where(Sea.annotation_task_id.in_(existing_ids))
        )
        sea_to_task = {row[0]: row[1] for row in rows.all()}
    else:
        sea_to_task = {event_id: task_id for event_id, task_id, _, _ in pairs}
    if not sea_to_task:
        return BulkTagReplaceChunkResult(0, 0, failures)

    model_ids = set(await session.scalars(select(models.User.id).where(models.User.username.in_(MODEL_USERNAMES))))
    user_is_model = params.user_id in model_ids

    ctx = edit or history.EditContext(user_id=params.user_id)
    pending = await history.capture(session, sea_to_task.keys(), ctx)
    removed = await _remove_shown(session, pairs, params, model_ids, user_is_model)
    added = await _add_new_tag(session, params, sorted(sea_to_task), model_ids)
    changed_sea_ids = removed | added

    await _mark_seas_edited(session, changed_sea_ids, params)
    await history.save(session, pending, ctx, changed_sea_ids)

    tasks_with_changes = {sea_to_task[sea_id] for sea_id in changed_sea_ids if sea_id in sea_to_task}

    if tasks_with_changes:
        await invalidate_species_counts_for_tasks(session, list(tasks_with_changes))

    return BulkTagReplaceChunkResult(
        tasks_updated=len(tasks_with_changes),
        sound_events_updated=len(changed_sea_ids),
        failures=failures,
    )


async def process_bulk_delete_sound_events_chunk(
    session: AsyncSession,
    task_ids: list[int],
    tag_id: int,
    edit: history.EditContext | None = None,
) -> BulkTagReplaceChunkResult:
    """Delete sound event annotations whose only tag is ``tag_id`` (with their features).

    Sound events that carry ``tag_id`` alongside any other tag are skipped.
    """
    failures: list[schemas.AnnotationTaskBulkFailure] = []

    existing_result = await session.execute(select(Task.id).where(Task.id.in_(task_ids)))
    existing_ids = set(existing_result.scalars().all())
    for task_id in task_ids:
        if task_id not in existing_ids:
            failures.append(
                schemas.AnnotationTaskBulkFailure(
                    annotation_task_id=task_id,
                    message="Annotation task not found.",
                ),
            )

    if not existing_ids:
        return BulkTagReplaceChunkResult(0, 0, failures)

    has_other_tag = exists(
        select(1).where(
            SeaTag.sound_event_annotation_id == Sea.id,
            SeaTag.tag_id != tag_id,
        ),
    )
    target_result = await session.execute(
        select(Sea.id, Sea.annotation_task_id, has_other_tag).where(
            Sea.annotation_task_id.in_(existing_ids),
            exists(
                select(1).where(
                    SeaTag.sound_event_annotation_id == Sea.id,
                    SeaTag.tag_id == tag_id,
                ),
            ),
        ),
    )
    rows = target_result.all()
    sea_to_task = {row[0]: row[1] for row in rows if not row[2]}
    skipped = len(rows) - len(sea_to_task)
    if not sea_to_task:
        return BulkTagReplaceChunkResult(0, 0, failures, sound_events_skipped=skipped)

    sea_ids = list(sea_to_task.keys())
    await history.record_deleted(session, sea_ids, edit or history.EditContext(user_id=None))
    # Explicit child deletes so this does not rely on DB-level ON DELETE CASCADE.
    await session.execute(delete(SeaTag).where(SeaTag.sound_event_annotation_id.in_(sea_ids)))
    await session.execute(
        delete(SeaFeature).where(SeaFeature.sound_event_annotation_id.in_(sea_ids)),
    )
    await session.execute(delete(Sea).where(Sea.id.in_(sea_ids)))

    tasks_with_changes = set(sea_to_task.values())
    await invalidate_species_counts_for_tasks(session, list(tasks_with_changes))

    return BulkTagReplaceChunkResult(
        tasks_updated=len(tasks_with_changes),
        sound_events_updated=len(sea_ids),
        failures=failures,
        sound_events_skipped=skipped,
    )


def build_bulk_params(
    *,
    new_tag_id: int | None,
    old_tag_id: int | None,
    effective_replace_all: bool,
    old_tag_provided: bool,
    add_to_tagged: bool,
    user: schemas.SimpleUser,
    old_tag_ids: Sequence[int] = (),
) -> BulkSoundEventTagReplaceParams:
    """Build params from resolved tag ids and request flags."""
    add_only = (
        not effective_replace_all
        and old_tag_id is None
        and not old_tag_ids
        and not old_tag_provided
        and not add_to_tagged
    )
    return BulkSoundEventTagReplaceParams(
        new_tag_id=new_tag_id,
        old_tag_id=old_tag_id,
        effective_replace_all=effective_replace_all,
        add_only=add_only,
        add_to_tagged=add_to_tagged,
        user_id=user.id,
        retain_confidence=user.username in ML_CONFIDENCE_USERNAMES,
        old_tag_ids=tuple(old_tag_ids),
    )
