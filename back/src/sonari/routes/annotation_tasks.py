"""REST API routes for annotation tasks."""

from datetime import datetime, timedelta, timezone
from typing import Annotated, Dict, Sequence

from astral import LocationInfo
from astral.sun import sun
from fastapi import Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import Field
from soundevent.data import AnnotationState
from sqlalchemy import select, update

from sonari import api, models, schemas
from sonari.api.main_frequencies import compute_main_frequencies
from sonari.filters.annotation_tasks import NO_RECORDING_TIME, AnnotationTaskFilter
from sonari.filters.recordings import IDFilter as RecordingIDFilter
from sonari.routes.dependencies import CurrentEdit, Session
from sonari.routes.dependencies.auth import CurrentUser, create_authenticated_router
from sonari.routes.dependencies.settings import SonariSettings
from sonari.routes.types import Limit, Offset
from sonari.services import sound_event_history, task_restore
from sonari.services.label_resolution import default_stage, resolve_task_tags, use_stage

# Nights per request for status counts: a page of the task table at most
MAX_NIGHT_STATS = 200

__all__ = [
    "get_annotation_tasks_router",
]


async def _filter_stage(session, stage: schemas.Stage | None, filter) -> str | None:
    """``stage``, else the default stage of the project the filter selects."""
    project_id = next((value for name, value in filter if name == "annotation_project__eq"), None)
    return await default_stage(session, stage, project_id=project_id)


def _get_night_day_tasks(
    tasks: Sequence[schemas.AnnotationTask],
    tz: str,
    night: bool,
) -> tuple[Sequence[schemas.AnnotationTask], int]:
    done_days = {}
    kept_tasks = []

    for task in tasks:
        recording: schemas.Recording = task.recording
        if recording.time is None or recording.date is None:
            kept_tasks.append(task)
            continue

        if recording.latitude is None or recording.longitude is None:
            observer = LocationInfo(timezone=tz).observer
        else:
            observer = LocationInfo(latitude=recording.latitude, longitude=recording.longitude).observer

        if recording.date not in done_days:
            s: Dict[str, datetime] = sun(observer, date=recording.date)
            done_days[recording.date] = (s["sunset"], s["sunrise"])

        sunset, sunrise = done_days[recording.date]
        rec_datetime = datetime.combine(recording.date, recording.time).replace(tzinfo=timezone.utc)

        if night:
            sunset_buffer = sunset - timedelta(hours=1)
            sunrise_buffer = sunrise + timedelta(hours=1)
            is_night_time = rec_datetime >= sunset_buffer or rec_datetime <= sunrise_buffer
            if is_night_time:
                kept_tasks.append(task)
        else:
            sunrise_buffer = sunrise - timedelta(hours=1)
            sunset_buffer = sunset + timedelta(hours=1)
            is_day_time = rec_datetime >= sunrise_buffer and rec_datetime <= sunset_buffer
            if is_day_time:
                kept_tasks.append(task)

    return kept_tasks, len(kept_tasks)


def get_annotation_tasks_router(settings: SonariSettings):
    """Get the API router for annotation tasks."""
    annotation_tasks_router = create_authenticated_router()

    @annotation_tasks_router.post(
        "/",
        response_model=list[schemas.AnnotationTask],
    )
    async def create_tasks(
        session: Session,
        annotation_project_id: int,
        data: list[tuple[int, schemas.AnnotationTaskCreate]],
    ):
        """Create multiple annotation tasks.

        Parameters
        ----------
        annotation_project_id
            The ID of the annotation project.
        data
            List of tuples (recording_id, task_create_data).

        """
        annotation_project = await api.annotation_projects.get(
            session,
            annotation_project_id,
        )

        # Get all recordings
        recording_ids = list(set(recording_id for recording_id, _ in data))
        recordings, _ = await api.recordings.get_many(
            session,
            filters=[RecordingIDFilter(isin=recording_ids)],
            limit=None,
            sort_by=None,
        )
        recording_mapping = {recording.id: recording for recording in recordings}

        # Create annotation tasks directly
        tasks = await api.annotation_tasks.create_many_without_duplicates(
            session,
            data=[
                dict(
                    annotation_project_id=annotation_project.id,
                    recording_id=recording_mapping[recording_id].id,
                    start_time=task_data.start_time,
                    end_time=task_data.end_time,
                )
                for recording_id, task_data in data
                if recording_id in recording_mapping
            ],
            return_all=True,
        )
        await session.commit()
        return tasks

    @annotation_tasks_router.get(
        "/",
        response_model=schemas.Page[schemas.AnnotationTask],
    )
    async def get_tasks(
        session: Session,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        limit: Limit = 10,
        offset: Offset = 0,
        sort_by: str = "recording_datetime",
        include_recording: bool = False,
        include_annotation_project: bool = False,
        include_sound_event_annotations: bool = False,
        include_sound_event_tags: bool = False,
        include_tags: bool = False,
        include_notes: bool = False,
        include_features: bool = False,
        include_status_badges: bool = False,
        include_status_badge_users: bool = False,
        include_sound_event_annotation_features: bool = False,
        include_sound_event_annotation_users: bool = False,
        include_note_users: bool = False,
        stage: schemas.Stage | None = None,
    ):
        """Get a page of annotation tasks.

        Sound event tags and tag filters follow ``stage`` (default: each project's
        default stage).
        """
        nigh_filter = next((f for f in filter if f[0] == "night__tz" and f[1] is not None), None)
        day_filter = next((f for f in filter if f[0] == "day__tz" and f[1] is not None), None)

        with use_stage(await _filter_stage(session, stage, filter)):
            tasks, total = await api.annotation_tasks.get_many(
                session,
                limit=limit,
                offset=offset,
                filters=[filter],
                sort_by=sort_by,
                include_recording=include_recording,
                include_annotation_project=include_annotation_project,
                include_sound_event_annotations=include_sound_event_annotations,
                include_sound_event_tags=include_sound_event_tags,
                include_tags=include_tags,
                include_notes=include_notes,
                include_features=include_features,
                include_status_badges=include_status_badges,
                include_status_badge_users=include_status_badge_users,
                include_sound_event_annotation_features=include_sound_event_annotation_features,
                include_sound_event_annotation_users=include_sound_event_annotation_users,
                include_note_users=include_note_users,
            )
            tasks = await resolve_task_tags(session, tasks)

        if nigh_filter is not None:
            tasks, total = _get_night_day_tasks(tasks, nigh_filter[1], True)
        if day_filter is not None:
            tasks, total = _get_night_day_tasks(tasks, day_filter[1], False)

        return schemas.Page(
            items=tasks,
            total=total,
            limit=limit,
            offset=offset,
        )

    @annotation_tasks_router.get(
        "/index",
        response_model=schemas.Page[schemas.AnnotationTaskIndex],
    )
    async def get_tasks_index(
        session: Session,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        limit: Limit | None = None,
        offset: Offset = 0,
        sort_by: str = "recording_datetime",
        stage: schemas.Stage | None = None,
    ):
        """Get minimal task index for navigation."""
        with use_stage(await _filter_stage(session, stage, filter)):
            tasks, total = await api.annotation_tasks.get_index(
                session,
                limit=limit,
                offset=offset,
                filters=[filter],
                sort_by=sort_by,
            )

        return schemas.Page(
            items=tasks,
            total=total,
            limit=limit or total,
            offset=offset,
        )

    @annotation_tasks_router.get(
        "/nights/",
        response_model=schemas.Page[schemas.AnnotationTaskNightTotal],
    )
    async def get_task_nights(
        session: Session,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        utc_offset: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
        limit: Limit | None = None,
        offset: Offset = 0,
        stage: schemas.Stage | None = None,
    ):
        """The nights (noon to noon local time) of the matching tasks, with their task counts.

        Meant for cheap filters (project, station, date range). ``utc_offset`` is
        the local UTC offset in minutes. Status counts under the full filter
        come from ``/nights/stats/``, the tasks of one night from the task list
        with ``recording_night__eq`` and the same offset.
        """
        with use_stage(await _filter_stage(session, stage, filter)):
            nights, total = await api.annotation_tasks.get_nights(
                session,
                filters=[filter],
                utc_offset=utc_offset,
                limit=limit,
                offset=offset,
            )
        return schemas.Page(items=nights, total=total, limit=limit or total, offset=offset)

    @annotation_tasks_router.get(
        "/nights/stats/",
        response_model=list[schemas.AnnotationTaskNight],
    )
    async def get_task_night_stats(
        session: Session,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        night: Annotated[
            list[Annotated[str, Field(pattern=r"^(\d{4}-\d{2}-\d{2}|none)$")]],
            Query(min_length=1, max_length=MAX_NIGHT_STATS),
        ],
        utc_offset: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
        stage: schemas.Stage | None = None,
    ):
        """Status counts of the matching tasks of each ``night`` ("YYYY-MM-DD", or "none").

        Only the tasks of the nights asked for are filtered and counted, so the
        full filter stays cheap on large projects. In the order asked.
        """
        nights = [None if n == NO_RECORDING_TIME else n for n in night]
        try:
            with use_stage(await _filter_stage(session, stage, filter)):
                return await api.annotation_tasks.get_night_stats(
                    session, nights, filters=[filter], utc_offset=utc_offset
                )
        except ValueError as error:
            # A well-formed but impossible date, e.g. 2026-02-30
            raise HTTPException(status_code=422, detail=str(error)) from error

    @annotation_tasks_router.get(
        "/stats",
        response_model=schemas.AnnotationTaskStats,
    )
    async def get_tasks_stats(
        session: Session,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        stage: schemas.Stage | None = None,
    ):
        """Get aggregate statistics for tasks."""
        with use_stage(await _filter_stage(session, stage, filter)):
            stats = await api.annotation_tasks.get_stats(
                session,
                filters=[filter],
            )

        return stats

    @annotation_tasks_router.delete(
        "/detail/",
        response_model=schemas.AnnotationTask,
    )
    async def delete_task(
        session: Session,
        annotation_task_id: int,
    ):
        """Delete an annotation task."""
        annotation_task = await api.annotation_tasks.get(
            session,
            annotation_task_id,
        )
        annotation_task = await api.annotation_tasks.delete(
            session,
            annotation_task,
        )
        await session.commit()
        return annotation_task

    @annotation_tasks_router.get(
        "/detail/time_neighbours/",
        response_model=schemas.AnnotationTaskTimeNeighbours,
    )
    async def get_task_time_neighbours(
        session: Session,
        annotation_task_id: int,
        before: Annotated[int, Query(ge=0, le=20)] = 3,
        after: Annotated[int, Query(ge=0, le=20)] = 3,
    ):
        """The tasks of the task's project just before and after it in time, ignoring any filter.

        Lets reviewers check the calls around a task, e.g. whether the same
        animal was labelled as another species a moment earlier.
        """
        before_tasks, after_tasks = await api.annotation_tasks.get_time_neighbours(
            session, annotation_task_id, before=before, after=after
        )
        return schemas.AnnotationTaskTimeNeighbours(before=before_tasks, after=after_tasks)

    @annotation_tasks_router.get(
        "/detail/history/",
        response_model=schemas.SoundEventTaskHistory,
    )
    async def get_task_history(
        session: Session,
        annotation_task_id: int,
    ):
        """Original state of the task's imported sound events and every user edit since."""
        await api.annotation_tasks.get(session, annotation_task_id)
        return await sound_event_history.get_task_history(session, annotation_task_id)

    @annotation_tasks_router.post(
        "/detail/restore/",
        response_model=schemas.AnnotationTaskRestoreResult,
    )
    async def restore_task(
        session: Session,
        user: CurrentUser,
        annotation_task_id: int,
        body: schemas.AnnotationTaskRestore,
    ):
        """Put the whole task back to a step of its history ("Reset to this point").

        A model step (``stage``) restores the state before any edit and makes the task show
        that stage. The restore is an edit of its own and shows in the history.
        """
        if body.stage is not None and body.edit_id is not None:
            raise HTTPException(status_code=422, detail="A model step has no edit id.")
        task = await api.annotation_tasks.get(session, annotation_task_id)
        try:
            result = await task_restore.restore_task(session, annotation_task_id, body.edit_id, user.id)
        except task_restore.UnknownStep as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        if body.stage is not None:
            project_stage = await session.scalar(
                select(models.AnnotationProject.default_stage).where(
                    models.AnnotationProject.id == task.annotation_project_id
                )
            )
            await session.execute(
                update(models.AnnotationTask)
                .where(models.AnnotationTask.id == annotation_task_id)
                .values(stage=None if body.stage == project_stage else body.stage)
                .execution_options(synchronize_session=False)
            )
        api.sound_event_annotations.forget_cached(result.changed)
        api.annotation_tasks._clear_from_cache(task)
        if result.changed or body.stage is not None:
            await api.annotation_projects.invalidate_species_counts_for_task(session, annotation_task_id)
        await session.commit()
        return schemas.AnnotationTaskRestoreResult(
            restored=len(result.restored),
            recreated=len(result.recreated),
            deleted=len(result.deleted),
            stage=await default_stage(session, None, task_id=annotation_task_id),
        )

    @annotation_tasks_router.get(
        "/detail/main_frequencies/",
        response_model=list[schemas.SoundEventMainFrequency],
    )
    async def get_task_main_frequencies(
        session: Session,
        annotation_task_id: int,
        channel: int = 0,
    ):
        """Main (peak) frequency of each sound event of the task.

        The frequency of maximum power within the sound event's bounding box
        (10 to 110 kHz without a frequency range), averaged over its time span.
        """
        task = await api.annotation_tasks.get(
            session,
            annotation_task_id,
            include_recording=True,
            include_sound_event_annotations=True,
        )
        # Close the session before the audio is loaded and analysed
        await session.close()
        if task.recording is None:
            raise HTTPException(status_code=404, detail="Recording of the task not found")
        frequencies = await run_in_threadpool(
            compute_main_frequencies,
            task.recording,
            task.start_time,
            task.end_time,
            task.sound_event_annotations or [],
            settings.audio_dir,
            channel,
        )
        return [
            schemas.SoundEventMainFrequency(sound_event_annotation_id=sea_id, main_frequency=frequency)
            for sea_id, frequency in frequencies.items()
        ]

    @annotation_tasks_router.get(
        "/detail/",
        response_model=schemas.AnnotationTask,
    )
    async def get_task(
        session: Session,
        annotation_task_id: int,
        include_recording: bool = False,
        include_annotation_project: bool = False,
        include_sound_event_annotations: bool = False,
        include_sound_event_tags: bool = False,
        include_tags: bool = False,
        include_notes: bool = False,
        include_features: bool = False,
        include_status_badges: bool = False,
        include_status_badge_users: bool = False,
        include_sound_event_annotation_features: bool = False,
        include_sound_event_annotation_users: bool = False,
        include_note_users: bool = False,
        stage: schemas.Stage | None = None,
    ):
        """Get an annotation task; sound event tags follow ``stage`` (default: the project's)."""
        with use_stage(await default_stage(session, stage, task_id=annotation_task_id)):
            task = await api.annotation_tasks.get(
                session,
                annotation_task_id,
                include_recording=include_recording,
                include_annotation_project=include_annotation_project,
                include_sound_event_annotations=include_sound_event_annotations,
                include_sound_event_tags=include_sound_event_tags,
                include_tags=include_tags,
                include_notes=include_notes,
                include_features=include_features,
                include_status_badges=include_status_badges,
                include_status_badge_users=include_status_badge_users,
                include_sound_event_annotation_features=include_sound_event_annotation_features,
                include_sound_event_annotation_users=include_sound_event_annotation_users,
                include_note_users=include_note_users,
            )
            return (await resolve_task_tags(session, [task]))[0]

    @annotation_tasks_router.post(
        "/detail/tags/",
        response_model=schemas.AnnotationTask,
    )
    async def add_tag_to_task(
        session: Session,
        annotation_task_id: int,
        tag: schemas.TagCreate,
        user: CurrentUser,
        stage: schemas.Stage | None = None,
    ):
        """Add a tag to an annotation task."""
        annotation_task = await api.annotation_tasks.get(
            session,
            annotation_task_id,
            include_notes=True,
            include_recording=True,
            include_sound_event_annotations=True,
            include_tags=True,
            include_features=True,
            include_note_users=True,
        )
        tag_obj = await api.tags.get(session, (tag.key, tag.value))
        updated = await api.annotation_tasks.add_tag(
            session,
            annotation_task,
            tag_obj,
            user=user,
        )
        await session.commit()
        with use_stage(await default_stage(session, stage, task_id=annotation_task_id)):
            return (await resolve_task_tags(session, [updated]))[0]

    @annotation_tasks_router.delete(
        "/detail/tags/",
        response_model=schemas.AnnotationTask,
    )
    async def remove_tag_from_task(
        session: Session,
        annotation_task_id: int,
        key: str,
        value: str,
        stage: schemas.Stage | None = None,
    ):
        """Remove a tag from an annotation task."""
        annotation_task = await api.annotation_tasks.get(
            session,
            annotation_task_id,
            include_notes=True,
            include_recording=True,
            include_sound_event_annotations=True,
            include_tags=True,
            include_features=True,
            include_note_users=True,
        )
        tag = await api.tags.get(session, (key, value))
        updated = await api.annotation_tasks.remove_tag(
            session,
            annotation_task,
            tag,
        )
        await session.commit()
        with use_stage(await default_stage(session, stage, task_id=annotation_task_id)):
            return (await resolve_task_tags(session, [updated]))[0]

    @annotation_tasks_router.post(
        "/detail/notes/",
        response_model=schemas.AnnotationTask,
    )
    async def add_note_to_task(
        session: Session,
        annotation_task_id: int,
        note: schemas.NoteCreate,
        user: CurrentUser,
        stage: schemas.Stage | None = None,
    ):
        """Add a note to an annotation task."""
        annotation_task = await api.annotation_tasks.get(
            session,
            annotation_task_id,
            include_notes=True,
            include_recording=True,
            include_sound_event_annotations=True,
            include_status_badges=True,
            include_status_badge_users=True,
            include_tags=True,
            include_features=True,
            include_note_users=True,
        )
        note_obj = await api.notes.create(
            session,
            message=note.message,
            is_issue=note.is_issue,
            created_by=user,
            annotation_task_id=annotation_task.id,
        )
        # The created note does not carry its author. Without it the note is
        # cached on the task (and shown) as "anonymous" until the next reload.
        note_obj = note_obj.model_copy(update={"created_by": schemas.SimpleUser.model_validate(user)})
        updated = await api.annotation_tasks.add_note(
            session,
            annotation_task,
            note_obj,
        )
        await session.commit()
        with use_stage(await default_stage(session, stage, task_id=annotation_task_id)):
            return (await resolve_task_tags(session, [updated]))[0]

    @annotation_tasks_router.delete(
        "/detail/notes/",
        response_model=schemas.AnnotationTask,
    )
    async def remove_note_from_task(
        session: Session,
        annotation_task_id: int,
        note_id: int,
        stage: schemas.Stage | None = None,
    ):
        """Remove a note from an annotation task."""
        annotation_task = await api.annotation_tasks.get(
            session,
            annotation_task_id,
            include_notes=True,
            include_recording=True,
            include_sound_event_annotations=True,
            include_status_badges=True,
            include_status_badge_users=True,
            include_tags=True,
            include_features=True,
            include_note_users=True,
        )
        note = await api.notes.get(session, note_id)
        updated = await api.annotation_tasks.remove_note(
            session,
            annotation_task,
            note,
        )
        await session.commit()
        with use_stage(await default_stage(session, stage, task_id=annotation_task_id)):
            return (await resolve_task_tags(session, [updated]))[0]

    @annotation_tasks_router.post(
        "/detail/badges/",
        response_model=schemas.AnnotationTask,
    )
    async def add_annotation_status_badge(
        session: Session,
        annotation_task_id: int,
        state: AnnotationState,
        user: CurrentUser,
    ):
        """Add a badge to an annotation task.

        Returns the task with its status badges only: no other relationship is
        loaded, so the request stays cheap however many sound events the task
        has. Clients update just the badges of the task they hold.
        """
        annotation_task = await api.annotation_tasks.get(
            session,
            annotation_task_id,
            include_status_badges=True,
            include_status_badge_users=True,
        )
        updated = await api.annotation_tasks.add_status_badge(
            session,
            annotation_task,
            state,
            user,
        )
        await api.annotation_projects.invalidate_species_counts_for_task(
            session,
            annotation_task_id,
        )
        await session.commit()
        return updated

    @annotation_tasks_router.post(
        "/bulk/badges/",
        response_model=schemas.AnnotationTaskBulkResult,
    )
    async def bulk_add_annotation_status_badges(
        session: Session,
        user: CurrentUser,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        body: schemas.AnnotationTaskBulkAddBadge,
    ):
        """Add a status badge to many annotation tasks (skip duplicates)."""
        task_ids = await api.annotation_tasks.resolve_bulk_task_ids(
            session,
            filters=[filter],
            annotation_task_ids=body.annotation_task_ids,
        )
        result = await api.annotation_tasks.bulk_add_status_badge(
            session,
            task_ids=task_ids,
            state=body.state,
            user=user,
        )
        return result

    @annotation_tasks_router.post(
        "/bulk/badges/remove/",
        response_model=schemas.AnnotationTaskBulkResult,
    )
    async def bulk_remove_annotation_status_badges(
        session: Session,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        body: schemas.AnnotationTaskBulkRemoveBadge,
    ):
        """Remove a status badge from many annotation tasks (skip tasks without it)."""
        task_ids = await api.annotation_tasks.resolve_bulk_task_ids(
            session,
            filters=[filter],
            annotation_task_ids=body.annotation_task_ids,
        )
        return await api.annotation_tasks.bulk_remove_status_badge(
            session,
            task_ids=task_ids,
            state=body.state,
            user_id=body.user_id,
        )

    @annotation_tasks_router.post(
        "/bulk/ids/",
        response_model=list[int],
    )
    async def resolve_bulk_annotation_task_ids(
        session: Session,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        body: schemas.AnnotationTaskBulkResolve,
    ):
        """List the IDs a bulk action would target, so clients can send them in batches."""
        return await api.annotation_tasks.resolve_bulk_task_ids(
            session,
            filters=[filter],
            annotation_task_ids=body.annotation_task_ids,
        )

    @annotation_tasks_router.post(
        "/bulk/tags/",
        response_model=schemas.AnnotationTaskBulkResult,
    )
    async def bulk_add_annotation_task_tags(
        session: Session,
        user: CurrentUser,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        body: schemas.AnnotationTaskBulkAddTag,
    ):
        """Add a tag to many annotation tasks (skip tasks that already have it)."""
        task_ids = await api.annotation_tasks.resolve_bulk_task_ids(
            session,
            filters=[filter],
            annotation_task_ids=body.annotation_task_ids,
        )
        return await api.annotation_tasks.bulk_add_tag(
            session,
            task_ids=task_ids,
            tag=body.tag,
            user=user,
        )

    @annotation_tasks_router.post(
        "/bulk/sound_event_tags/summary/",
        response_model=list[schemas.SoundEventTagBulkCount],
    )
    async def bulk_sound_event_tag_summary(
        session: Session,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        body: schemas.AnnotationTaskBulkTagSummary,
        stage: schemas.Stage | None = None,
    ):
        """Aggregate sound event tag counts for bulk replace UI, as ``stage`` shows them."""
        with use_stage(await _filter_stage(session, stage, filter)):
            task_ids = await api.annotation_tasks.resolve_bulk_task_ids(
                session,
                filters=[filter],
                annotation_task_ids=body.annotation_task_ids,
            )
            return await api.annotation_tasks.bulk_sound_event_tag_counts(
                session,
                task_ids=task_ids,
            )

    @annotation_tasks_router.post(
        "/bulk/sound_event_tags/replace/",
        response_model=schemas.AnnotationTaskBulkResult,
    )
    async def bulk_replace_sound_event_tags(
        session: Session,
        user: CurrentUser,
        edit: CurrentEdit,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        body: schemas.AnnotationTaskBulkReplaceSoundEventTags,
        stage: schemas.Stage | None = None,
    ):
        """Replace sound event annotation tags across many annotation tasks.

        Works on the labels ``stage`` shows; removing a model label leaves a rejection (§8.8).
        """
        with use_stage(await _filter_stage(session, stage, filter)):
            task_ids = await api.annotation_tasks.resolve_bulk_task_ids(
                session,
                filters=[filter],
                annotation_task_ids=body.annotation_task_ids,
            )
            return await api.annotation_tasks.bulk_replace_sound_event_tags(
                session,
                task_ids=task_ids,
                old_tag=body.old_tag,
                new_tag=body.new_tag,
                replace_all=body.replace_all,
                add_to_tagged=body.add_to_tagged,
                replace_group=body.replace_group,
                user=user,
                edit=edit,
            )

    @annotation_tasks_router.post(
        "/bulk/sound_events/delete/",
        response_model=schemas.AnnotationTaskBulkResult,
    )
    async def bulk_delete_sound_events_by_tag(
        session: Session,
        edit: CurrentEdit,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        body: schemas.AnnotationTaskBulkDeleteSoundEvents,
    ):
        """Delete sound event annotations whose only tag is the given tag across many tasks."""
        task_ids = await api.annotation_tasks.resolve_bulk_task_ids(
            session,
            filters=[filter],
            annotation_task_ids=body.annotation_task_ids,
        )
        result = await api.annotation_tasks.bulk_delete_sound_events_by_tag(
            session,
            task_ids=task_ids,
            tag=body.tag,
            edit=edit,
        )
        return result

    @annotation_tasks_router.post(
        "/bulk/sound_events/reset/",
        response_model=schemas.AnnotationTaskBulkResult,
    )
    async def bulk_reset_sound_events_to_model(
        session: Session,
        user: CurrentUser,
        filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
        body: schemas.AnnotationTaskBulkResolve,
    ):
        """Reset the sound events of many tasks to their model labels (sonari#154)."""
        task_ids = await api.annotation_tasks.resolve_bulk_task_ids(
            session,
            filters=[filter],
            annotation_task_ids=body.annotation_task_ids,
        )
        return await api.annotation_tasks.bulk_reset_sound_events_to_model(
            session,
            task_ids=task_ids,
            user=user,
        )

    @annotation_tasks_router.delete(
        "/detail/badges/",
        response_model=schemas.AnnotationTask,
    )
    async def remove_annotation_status_badge(
        session: Session,
        annotation_task_id: int,
        state: AnnotationState,
        user_id: str | None = None,
    ):
        """Remove a badge from an annotation task.

        Returns the task with its status badges only (see adding a badge).
        """
        annotation_task = await api.annotation_tasks.get(
            session,
            annotation_task_id,
            include_status_badges=True,
            include_status_badge_users=True,
        )
        updated = await api.annotation_tasks.remove_status_badge(
            session,
            annotation_task,
            state,
            user_id,
        )
        await api.annotation_projects.invalidate_species_counts_for_task(
            session,
            annotation_task_id,
        )
        await session.commit()
        return updated

    return annotation_tasks_router
