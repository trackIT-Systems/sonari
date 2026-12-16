"""REST API routes for sound_event_annotations."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from sonari import api, schemas
from sonari.filters.sound_event_annotations import SoundEventAnnotationFilter
from sonari.routes.dependencies import CurrentEdit, Session
from sonari.routes.dependencies.auth import CurrentUser, create_authenticated_router
from sonari.routes.dependencies.settings import SonariSettings
from sonari.routes.types import Limit, Offset
from sonari.services import sound_event_history as history
from sonari.services.label_resolution import default_stage, resolve_event_tags, use_stage
from sonari.services.model_reset import NothingToUndo, reset_to_model, undo_reset

__all__ = [
    "get_sound_event_annotations_router",
]


def get_sound_event_annotations_router(settings: SonariSettings) -> APIRouter:
    """Get the API router for sound_event_annotations."""
    sound_event_annotations_router = create_authenticated_router()

    @sound_event_annotations_router.post(
        "/",
        response_model=schemas.SoundEventAnnotation,
    )
    async def create_annotation(
        session: Session,
        user: CurrentUser,
        edit: CurrentEdit,
        annotation_task_id: int,
        data: schemas.SoundEventAnnotationCreate,
    ):
        """Create a sound event annotation."""
        annotation_task = await api.annotation_tasks.get(
            session,
            annotation_task_id,
        )

        # Create the annotation
        sound_event_annotation = await api.sound_event_annotations.create(
            session,
            annotation_task=annotation_task,
            geometry=data.geometry,
            created_by=user,
        )
        await history.mark_produced(session, [sound_event_annotation.id], edit)

        # Add tags
        for tag_data in data.tags:
            tag = await api.tags.get(session, (tag_data.key, tag_data.value))
            sound_event_annotation = await api.sound_event_annotations.add_tag(
                session,
                sound_event_annotation,
                tag,
                user,
            )

        await session.commit()
        return sound_event_annotation

    @sound_event_annotations_router.get(
        "/detail/",
        response_model=schemas.SoundEventAnnotation,
    )
    async def get_annotation(
        session: Session,
        sound_event_annotation_id: int,
        include_tags: bool = False,
        include_features: bool = False,
        include_created_by: bool = False,
        stage: schemas.Stage | None = None,
    ):
        """Get a sound event annotation; its tags follow ``stage`` (default: the project's)."""
        annotation = await api.sound_event_annotations.get(
            session,
            sound_event_annotation_id,
            include_tags=include_tags,
            include_features=include_features,
            include_created_by=include_created_by,
        )
        with use_stage(await default_stage(session, stage, event_id=sound_event_annotation_id)):
            return (await resolve_event_tags(session, [annotation]))[0]

    @sound_event_annotations_router.get("/", response_model=schemas.Page[schemas.SoundEventAnnotation])
    async def get_sound_event_annotations(
        session: Session,
        filter: Annotated[
            SoundEventAnnotationFilter,  # type: ignore
            Depends(SoundEventAnnotationFilter),
        ],
        limit: Limit = 10,
        offset: Offset = 0,
        sort_by: str = "-created_on",
        stage: schemas.Stage | None = None,
    ):
        """Get a page of sound event annotations; tags and tag filters follow ``stage``."""
        with use_stage(stage):
            (
                sound_event_annotations,
                total,
            ) = await api.sound_event_annotations.get_many(
                session,
                limit=limit,
                offset=offset,
                filters=[filter],
                sort_by=sort_by,
            )
            sound_event_annotations = await resolve_event_tags(session, sound_event_annotations)
        return schemas.Page(
            items=sound_event_annotations,
            total=total,
            limit=limit,
            offset=offset,
        )

    @sound_event_annotations_router.patch(
        "/detail/",
        response_model=schemas.SoundEventAnnotation,
    )
    async def update_annotation(
        session: Session,
        user: CurrentUser,
        edit: CurrentEdit,
        sound_event_annotation_id: int,
        data: schemas.SoundEventAnnotationUpdate,
        stage: schemas.Stage | None = None,
    ):
        """Update a sound event annotation."""
        sound_event_annotation = await api.sound_event_annotations.get(
            session,
            sound_event_annotation_id,
            include_tags=True,
            include_features=True,
        )
        before = sound_event_annotation
        pending = await history.capture(session, [sound_event_annotation.id], edit)

        # Update geometry
        sound_event_annotation = await api.sound_event_annotations.update_geometry(
            session,
            sound_event_annotation,
            data.geometry,
        )

        # Mark as edited by user (remove confidence and update ownership)
        sound_event_annotation = await api.sound_event_annotations.mark_as_edited_by_user(
            session,
            sound_event_annotation,
            user,
        )
        if history.geometry_bounds(before.geometry) != history.geometry_bounds(sound_event_annotation.geometry):
            await history.save(session, pending, edit)

        await session.commit()
        with use_stage(await default_stage(session, stage, event_id=sound_event_annotation.id)):
            return (await resolve_event_tags(session, [sound_event_annotation]))[0]

    @sound_event_annotations_router.delete(
        "/detail/",
        response_model=schemas.SoundEventAnnotation,
    )
    async def delete_annotation(
        session: Session,
        edit: CurrentEdit,
        sound_event_annotation_id: int,
    ):
        """Delete a sound event annotation."""
        sound_event_annotation = await api.sound_event_annotations.get(
            session,
            sound_event_annotation_id,
            include_created_by=True,
            include_features=True,
            include_tags=True,
        )
        await history.record_deleted(session, [sound_event_annotation.id], edit)
        sound_event_annotation = await api.sound_event_annotations.delete(
            session,
            sound_event_annotation,
        )
        await session.commit()
        return sound_event_annotation

    @sound_event_annotations_router.post(
        "/detail/tags/",
        response_model=schemas.SoundEventAnnotation,
    )
    async def add_annotation_tag(
        session: Session,
        sound_event_annotation_id: int,
        key: str,
        value: str,
        user: CurrentUser,
        edit: CurrentEdit,
        stage: schemas.Stage | None = None,
    ):
        """Add a tag to a sound event annotation."""
        sound_event_annotation = await api.sound_event_annotations.get(
            session,
            sound_event_annotation_id,
            include_tags=True,
            include_features=True,
        )
        tag = await api.tags.get(session, (key, value))
        pending = await history.capture(session, [sound_event_annotation.id], edit)
        # Refused (duplicate) adds raise before anything changes.
        sound_event_annotation = await api.sound_event_annotations.add_tag(
            session,
            sound_event_annotation,
            tag,
            user,
        )
        await history.save(session, pending, edit)

        # Mark as edited by user (remove confidence and update ownership)
        sound_event_annotation = await api.sound_event_annotations.mark_as_edited_by_user(
            session,
            sound_event_annotation,
            user,
        )

        await api.annotation_projects.invalidate_species_counts_for_task(
            session,
            sound_event_annotation.annotation_task_id,
        )

        await session.commit()
        with use_stage(await default_stage(session, stage, event_id=sound_event_annotation.id)):
            return (await resolve_event_tags(session, [sound_event_annotation]))[0]

    @sound_event_annotations_router.delete(
        "/detail/tags/",
        response_model=schemas.SoundEventAnnotation,
    )
    async def remove_annotation_tag(
        session: Session,
        sound_event_annotation_id: int,
        key: str,
        value: str,
        user: CurrentUser,
        edit: CurrentEdit,
        stage: schemas.Stage | None = None,
    ):
        """Remove a tag from a sound event annotation."""
        sound_event_annotation = await api.sound_event_annotations.get(
            session,
            sound_event_annotation_id,
            include_tags=True,
            include_features=True,
        )
        tag = await api.tags.get(session, (key, value))
        had_tag = any((t.key, t.value) == (tag.key, tag.value) for t in sound_event_annotation.tags)
        pending = await history.capture(session, [sound_event_annotation.id], edit)
        sound_event_annotation = await api.sound_event_annotations.remove_tag(
            session,
            sound_event_annotation,
            tag,
            user,
        )
        if had_tag:
            await history.save(session, pending, edit)

        # Mark as edited by user (remove confidence and update ownership)
        sound_event_annotation = await api.sound_event_annotations.mark_as_edited_by_user(
            session,
            sound_event_annotation,
            user,
        )

        await api.annotation_projects.invalidate_species_counts_for_task(
            session,
            sound_event_annotation.annotation_task_id,
        )

        await session.commit()
        with use_stage(await default_stage(session, stage, event_id=sound_event_annotation.id)):
            return (await resolve_event_tags(session, [sound_event_annotation]))[0]

    @sound_event_annotations_router.post(
        "/detail/reset/",
        response_model=schemas.SoundEventAnnotation,
    )
    async def reset_annotation_to_model(
        session: Session,
        sound_event_annotation_id: int,
        user: CurrentUser,
        stage: schemas.Stage | None = None,
    ):
        """Hand a sound event back to the model (§8.9).

        Removes human labels and rejections on species, type, pass and pass state, gives
        the event back to the model user, and puts a box the user moved back where the
        model drew it. The state before is kept as a version with reason ``reset``.
        """
        event = await api.sound_event_annotations.get(session, sound_event_annotation_id)
        result = await reset_to_model(session, [event.id], user.id)
        if result.unavailable:
            raise HTTPException(status_code=409, detail="This sound event has no model label to go back to.")
        api.sound_event_annotations.forget_cached(result.reset)
        if result.reset:
            await api.annotation_projects.invalidate_species_counts_for_task(session, event.annotation_task_id)
        await session.commit()
        event = await api.sound_event_annotations.get(session, event.id, include_tags=True, include_features=True)
        with use_stage(await default_stage(session, stage, event_id=event.id)):
            return (await resolve_event_tags(session, [event]))[0]

    @sound_event_annotations_router.post(
        "/detail/reset/undo/",
        response_model=schemas.SoundEventAnnotation,
    )
    async def undo_reset_annotation_to_model(
        session: Session,
        sound_event_annotation_id: int,
        user: CurrentUser,
        stage: schemas.Stage | None = None,
    ):
        """Undo the event's last reset to model label, while nothing changed after it."""
        event = await api.sound_event_annotations.get(session, sound_event_annotation_id)
        try:
            await undo_reset(session, event.id, user.id)
        except NothingToUndo as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        api.sound_event_annotations.forget_cached([event.id])
        await api.annotation_projects.invalidate_species_counts_for_task(session, event.annotation_task_id)
        await session.commit()
        event = await api.sound_event_annotations.get(session, event.id, include_tags=True, include_features=True)
        with use_stage(await default_stage(session, stage, event_id=event.id)):
            return (await resolve_event_tags(session, [event]))[0]

    return sound_event_annotations_router
