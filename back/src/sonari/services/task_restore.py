"""Put a whole task back to a step of its history ("Reset to this point").

The history of a task is a row of edit sessions (see ``sound_event_history``). Step 0 is
the import, step k the state after the k-th session, oldest first. The frontend builds
the same steps from the same versions (``front/src/utils/soundEventTimeline.ts``), so the
step a user picks there is the step restored here.

The restore is an edit session of its own: every event it changes keeps its state
before as a version with reason ``restored``, and so the restore shows in the history
and can itself be restored away.

Model labels of a live event stay as they are: ecohub's revisions overwrite them without
versions, so the live ones are the newest. Only for a box that was moved after the step
(and so lost its box index) do the model labels of the step come back with the box.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import models
from sonari.core.call_levels import CALL_LEVEL_FEATURE_NAMES
from sonari.models import INCLUDE_VERSIONS
from sonari.services import sound_event_history as history
from sonari.services.label_resolution import HUMAN, MODEL_USERNAMES, REJECTED

__all__ = ["RESTORED", "RestoreResult", "UnknownStep", "restore_task", "task_steps"]

RESTORED = history.RESTORED

Sea = models.SoundEventAnnotation
SeaTag = models.SoundEventAnnotationTag
SeaFeature = models.SoundEventAnnotationFeature

_TAG_COLUMNS = ("tag_id", "created_by_id", "created_on", "source_class", "confidence", "postprocess_revision_id")


#: Features a restore copies back with a moved box: confidence and the call levels measured in it.
_CONFIDENCE_PREFIXES = history.CONFIDENCE_PREFIXES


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


def _is_restored_feature() -> ColumnElement[bool]:
    return or_(
        SeaFeature.name.in_([*_CONFIDENCE_PREFIXES, *CALL_LEVEL_FEATURE_NAMES]),
        *[SeaFeature.name.like(f"{prefix}:%") for prefix in _CONFIDENCE_PREFIXES],
    )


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
            select(*history.tag_columns(session)).where(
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
            select(SeaFeature.name, SeaFeature.value, history.copied_time(session, SeaFeature.created_on)).where(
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


class UnknownStep(Exception):
    """The edit session is not part of the task's history."""


@dataclass
class RestoreResult:
    """Which events the restore changed."""

    restored: list[int] = field(default_factory=list)
    recreated: list[int] = field(default_factory=list)
    deleted: list[int] = field(default_factory=list)

    @property
    def changed(self) -> list[int]:
        return sorted({*self.restored, *self.recreated, *self.deleted})


@dataclass
class _Version:
    id: int
    version_of_id: int
    edit_id: Optional[UUID]
    created_on: datetime.datetime
    superseded_on: datetime.datetime
    superseded_edit_id: Optional[UUID]


@dataclass
class _Live:
    id: int
    edit_id: Optional[UUID]
    created_on: datetime.datetime


@dataclass
class TaskSteps:
    """The task's edit sessions in history order, and each event's state per step."""

    sessions: list[UUID]
    versions: dict[int, list[_Version]]
    live: dict[int, _Live]

    def step_of(self, edit_id: Optional[UUID]) -> int:
        """Step after the given session; ``None`` is the import (step 0)."""
        if edit_id is None:
            return 0
        try:
            return self.sessions.index(edit_id) + 1
        except ValueError as error:
            raise UnknownStep(f"Edit {edit_id} is not in this task's history.") from error

    def state_at(self, event_id: int, step: int) -> _Version | _Live | None:
        """Return the event's state at a step: a version, the live event, or ``None`` (absent)."""
        steps = {edit_id: index + 1 for index, edit_id in enumerate(self.sessions)}
        last = max(len(self.sessions), 1)
        versions = self.versions.get(event_id, [])
        live = self.live.get(event_id)
        first = versions[0] if versions else live
        start = steps.get(first.edit_id, 0) if first is not None and first.edit_id is not None else 0
        for version in versions:
            # Versions without a known session end with the import, as in the frontend.
            until = steps.get(version.superseded_edit_id, 1) if version.superseded_edit_id is not None else 1
            if until > start and start <= step < until:
                return version
            start = max(start, until)
        if live is None:
            return None
        if live.edit_id is not None and live.edit_id in steps:
            start = max(start, steps[live.edit_id])
        return live if min(start, last) <= step else None


async def task_steps(session: AsyncSession, annotation_task_id: int) -> TaskSteps:
    """Read the task's sessions and states, ordered as the frontend orders them."""
    version_rows = (
        await session.execute(
            select(
                Sea.id,
                Sea.version_of_id,
                Sea.edit_id,
                Sea.created_on,
                Sea.superseded_on,
                Sea.superseded_edit_id,
            )
            .where(
                Sea.annotation_task_id == annotation_task_id,
                Sea.superseded_on.is_not(None),
                Sea.version_of_id.is_not(None),
            )
            .order_by(Sea.superseded_on, Sea.id)
            .execution_options(**INCLUDE_VERSIONS)
        )
    ).all()
    live_rows = (
        await session.execute(
            select(Sea.id, Sea.edit_id, Sea.created_on).where(Sea.annotation_task_id == annotation_task_id)
        )
    ).all()

    versions: dict[int, list[_Version]] = {}
    for row in version_rows:
        versions.setdefault(row.version_of_id, []).append(_Version(*row))
    live = {row.id: _Live(*row) for row in live_rows}

    times: dict[UUID, datetime.datetime] = {}

    def note(edit_id: Optional[UUID], time: datetime.datetime) -> None:
        if edit_id is not None and (edit_id not in times or time < times[edit_id]):
            times[edit_id] = time

    for lineage in versions.values():
        for version in lineage:
            note(version.superseded_edit_id, version.superseded_on)
    for event_id in versions.keys() | live.keys():
        lineage = versions.get(event_id)
        first = lineage[0] if lineage else live[event_id]
        note(first.edit_id, first.created_on)
    # A session that only brought deleted events back (a restore) is known by them alone.
    for state in live.values():
        if state.edit_id is not None and state.edit_id not in times:
            times[state.edit_id] = state.created_on
    sessions = sorted(times, key=lambda edit_id: (times[edit_id], str(edit_id)))
    return TaskSteps(sessions=sessions, versions=versions, live=live)


async def _copy_links(session: AsyncSession, source_id: int, target_id: int, *conditions: Any) -> None:
    links = (
        await session.execute(
            select(*history.tag_columns(session)).where(
                SeaTag.sound_event_annotation_id == source_id, *conditions
            )
        )
    ).all()
    if links:
        await session.execute(
            insert(SeaTag),
            [{"sound_event_annotation_id": target_id, **dict(zip(_TAG_COLUMNS, link, strict=True))} for link in links],
        )


async def _copy_features(session: AsyncSession, source_id: int, target_id: int, *conditions: Any) -> None:
    features = (
        await session.execute(
            select(SeaFeature.name, SeaFeature.value, history.copied_time(session, SeaFeature.created_on)).where(
                SeaFeature.sound_event_annotation_id == source_id, *conditions
            )
        )
    ).all()
    if features:
        await session.execute(
            insert(SeaFeature),
            [
                {"sound_event_annotation_id": target_id, "name": name, "value": value, "created_on": created_on}
                for name, value, created_on in features
            ],
        )


async def _version_row(session: AsyncSession, version_id: int):
    return (
        await session.execute(select(Sea).where(Sea.id == version_id).execution_options(**INCLUDE_VERSIONS))
    ).scalar_one()


async def _human_links(session: AsyncSession, event_id: int, model_ids: set[UUID]) -> set[tuple]:
    rows = await session.execute(
        select(SeaTag.tag_id, SeaTag.created_by_id, SeaTag.source_class).where(
            SeaTag.sound_event_annotation_id == event_id, _is_human_or_rejection(model_ids)
        )
    )
    return set(rows.all())


async def _restore_live(
    session: AsyncSession,
    event_id: int,
    version: models.SoundEventAnnotation,
    pending: history.PendingVersion,
    model_ids: set[UUID],
) -> bool:
    """Put a live event back to a version; return whether anything changed."""
    values: dict[str, Any] = {}
    if pending.geometry != version.geometry or pending.geometry_type != version.geometry_type:
        values["geometry_type"] = version.geometry_type
        values["geometry"] = version.geometry
    if pending.created_by_id != version.created_by_id:
        values["created_by_id"] = version.created_by_id

    # The box index: the version's, if the box had one then and nobody holds it now.
    box_back = False
    if version.detector_box_index != pending.detector_box_index:
        if version.detector_box_index is None:
            values["detector_box_index"] = None
        elif await _box_index_is_free(session, pending, version):
            values["detector_box_index"] = version.detector_box_index
            values["detector_run_id"] = version.detector_run_id
            box_back = pending.detector_box_index is None
        elif pending.detector_box_index is not None:
            values["detector_box_index"] = None

    human_now = await _human_links(session, event_id, model_ids)
    human_then = await _human_links(session, version.id, model_ids)
    if not values and human_now == human_then:
        return False

    if human_now != human_then:
        await session.execute(
            delete(SeaTag).where(SeaTag.sound_event_annotation_id == event_id, _is_human_or_rejection(model_ids))
        )
        await _copy_links(session, version.id, event_id, _is_human_or_rejection(model_ids))
    if box_back:
        # The box was moved after the step, so revisions skipped it: its model labels
        # and confidences come back from the step too.
        await _restore_from(session, event_id, version.id, model_ids)
    if "geometry" in values:
        # Call levels were measured in the box.
        await session.execute(
            delete(SeaFeature).where(
                SeaFeature.sound_event_annotation_id == event_id, SeaFeature.name.in_(CALL_LEVEL_FEATURE_NAMES)
            )
        )
        await _copy_features(session, version.id, event_id, SeaFeature.name.in_(CALL_LEVEL_FEATURE_NAMES))
    if values:
        await session.execute(
            update(Sea).where(Sea.id == event_id).values(**values).execution_options(synchronize_session=False)
        )
    return True


async def _recreate(session: AsyncSession, event_id: int, version: models.SoundEventAnnotation) -> None:
    """Bring a deleted event back under its old id, as it was in the version."""
    box_index = version.detector_box_index
    if box_index is not None and not await _box_index_is_free(session, version, version):
        box_index = None
    # Links and features a database without ON DELETE CASCADE left behind.
    await session.execute(delete(SeaTag).where(SeaTag.sound_event_annotation_id == event_id))
    await session.execute(delete(SeaFeature).where(SeaFeature.sound_event_annotation_id == event_id))
    await session.execute(
        insert(Sea).values(
            id=event_id,
            annotation_task_id=version.annotation_task_id,
            recording_id=version.recording_id,
            geometry_type=version.geometry_type,
            geometry=version.geometry,
            created_by_id=version.created_by_id,
            # Brought back now: the history places the restore by this time.
            created_on=datetime.datetime.now(datetime.timezone.utc),
            detector_user_id=version.detector_user_id,
            detector_run_id=version.detector_run_id if box_index is not None else None,
            detector_box_index=box_index,
        )
    )
    await _copy_links(session, version.id, event_id)
    await _copy_features(session, version.id, event_id)


async def restore_task(
    session: AsyncSession,
    annotation_task_id: int,
    edit_id: Optional[UUID],
    user_id: UUID | None,
) -> RestoreResult:
    """Put every sound event of the task back to the state after ``edit_id``; the caller commits.

    ``edit_id=None`` is the import, before any edit. Events created later are deleted,
    events deleted later come back.
    """
    steps = await task_steps(session, annotation_task_id)
    step = steps.step_of(edit_id)
    result = RestoreResult()
    to_restore: dict[int, int] = {}
    for event_id in sorted(steps.versions.keys() | steps.live.keys()):
        target = steps.state_at(event_id, step)
        live = event_id in steps.live
        if target is None and live:
            result.deleted.append(event_id)
        elif isinstance(target, _Version) and live:
            to_restore[event_id] = target.id
        elif isinstance(target, _Version):
            result.recreated.append(event_id)
            to_restore[event_id] = target.id

    ctx = history.EditContext(user_id=user_id)
    model_ids = await model_user_ids(session)

    restore_live = [event_id for event_id in to_restore if event_id in steps.live]
    pending = await history.capture(session, restore_live, ctx)
    for event_id in restore_live:
        version = await _version_row(session, to_restore[event_id])
        if await _restore_live(session, event_id, version, pending[event_id], model_ids):
            result.restored.append(event_id)
    await history.save(session, pending, ctx, result.restored, reason=RESTORED)

    for event_id in result.recreated:
        await _recreate(session, event_id, await _version_row(session, to_restore[event_id]))
    await history.mark_produced(session, result.recreated, ctx)

    if result.deleted:
        await history.record_deleted(session, result.deleted, ctx)
        await session.execute(delete(SeaTag).where(SeaTag.sound_event_annotation_id.in_(result.deleted)))
        await session.execute(delete(SeaFeature).where(SeaFeature.sound_event_annotation_id.in_(result.deleted)))
        await session.execute(
            delete(Sea).where(Sea.id.in_(result.deleted)).execution_options(synchronize_session=False)
        )
    await session.flush()
    return result
