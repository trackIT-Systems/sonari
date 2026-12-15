"""REST API routes for annotation projects."""

from typing import Annotated

from fastapi import BackgroundTasks, Depends, HTTPException, Query
from soundevent.data import AnnotationState
from sqlalchemy import func, select

from sonari import api, models, schemas
from sonari.cache import invalidate_species_counts
from sonari.filters.annotation_projects import AnnotationProjectFilter
from sonari.filters.guided_tour import ExcludeGuidedToursFilter
from sonari.routes.dependencies import Session, SonariSettings
from sonari.routes.dependencies.auth import CurrentUser, create_authenticated_router
from sonari.routes.types import Limit, Offset
from sonari.services.guided_tour import (
    ensure_guided_tour,
    first_task_id,
    get_available_guided_tour_variants,
    get_guided_tour_progress,
    get_user_guided_tours,
)
from sonari.services import call_level_jobs, prediction_history
from sonari.services.label_resolution import project_has_stages
from sonari.services.prediction_corrections import get_prediction_corrections, summarize_corrections

__all__ = [
    "annotation_projects_router",
]


annotation_projects_router = create_authenticated_router()


@annotation_projects_router.get(
    "/",
    response_model=schemas.Page[schemas.AnnotationProject],
)
async def get_annotation_projects(
    session: Session,
    filter: Annotated[
        AnnotationProjectFilter, Depends(AnnotationProjectFilter)  # type: ignore
    ],
    limit: Limit = 10,
    offset: Offset = 0,
    include_guided_tours: bool = False,
):
    """Get a page of annotation projects."""
    filters: list = [filter]
    if not include_guided_tours:
        filters.append(ExcludeGuidedToursFilter())
    projects, total = await api.annotation_projects.get_many(
        session,
        limit=limit,
        offset=offset,
        filters=filters,
    )
    return schemas.Page(
        items=projects,
        total=total,
        limit=limit,
        offset=offset,
    )


@annotation_projects_router.get(
    "/guided_tour/",
    response_model=schemas.GuidedTourAvailableResponse,
)
async def get_guided_tour_available(session: Session, user: CurrentUser):
    """List available tour variants and the tours the current user has started."""
    variants = await get_available_guided_tour_variants(session)
    tours = await get_user_guided_tours(session, user.id)
    return schemas.GuidedTourAvailableResponse(variants=variants, tours=tours)


@annotation_projects_router.post(
    "/guided_tour/",
    response_model=schemas.GuidedTourEnsureResponse,
)
async def ensure_guided_tour_project(
    session: Session,
    user: CurrentUser,
    body: schemas.GuidedTourEnsureRequest,
):
    """Create or return the current user's personal guided tour project."""
    try:
        project, created = await ensure_guided_tour(
            session,
            user,
            body.variant,
            reset=body.reset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    task_id = await first_task_id(session, project.id)
    _, _, resume_task_id = await get_guided_tour_progress(session, project.id)
    await session.commit()
    return schemas.GuidedTourEnsureResponse(
        annotation_project_id=project.id,
        first_annotation_task_id=task_id,
        resume_annotation_task_id=resume_task_id,
        created=created,
        variant=body.variant,
    )


@annotation_projects_router.post(
    "/",
    response_model=schemas.AnnotationProject,
)
async def create_annotation_project(
    session: Session,
    data: schemas.AnnotationProjectCreate,
):
    """Create an annotation project."""
    annotation_project = await api.annotation_projects.create(
        session,
        name=data.name,
        description=data.description,
        annotation_instructions=data.annotation_instructions,
    )
    await session.commit()
    return annotation_project


@annotation_projects_router.get(
    "/detail/",
    response_model=schemas.AnnotationProject,
)
async def get_annotation_project(
    session: Session,
    annotation_project_id: int,
):
    """Get an annotation project."""
    return await _with_stages(session, await api.annotation_projects.get(session, annotation_project_id))


async def _with_stages(session, annotation_project: schemas.AnnotationProject) -> schemas.AnnotationProject:
    """Return the project with ``has_stages`` set (sonari#152)."""
    has_stages = await project_has_stages(session, annotation_project.id)
    return annotation_project.model_copy(update={"has_stages": has_stages})


@annotation_projects_router.patch(
    "/detail/",
    response_model=schemas.AnnotationProject,
)
async def update_annotation_project(
    session: Session,
    annotation_project_id: int,
    data: schemas.AnnotationProjectUpdate,
):
    """Update an annotation project."""
    annotation_project = await api.annotation_projects.get(
        session,
        annotation_project_id,
    )
    if data.tag_group_id is not None:
        await api.tag_management.get_group(session, data.tag_group_id)
    if data.tag_preset_id is not None:
        await api.tag_management.get_preset_model(session, data.tag_preset_id)
    scope = data.tag_scope or annotation_project.tag_scope
    group_id = data.tag_group_id if "tag_group_id" in data.model_fields_set else annotation_project.tag_group_id
    preset_id = data.tag_preset_id if "tag_preset_id" in data.model_fields_set else annotation_project.tag_preset_id
    if scope == "group" and group_id is None:
        raise HTTPException(status_code=422, detail="Select a tag group.")
    if scope == "preset" and preset_id is None:
        raise HTTPException(status_code=422, detail="Select a tag preset.")
    if "default_stage" in data.model_fields_set and data.default_stage is None:
        raise HTTPException(status_code=422, detail="Select a default stage.")
    stage_changed = data.default_stage is not None and data.default_stage != annotation_project.default_stage
    annotation_project = await api.annotation_projects.update(
        session,
        annotation_project,
        data,
    )
    await session.commit()
    if stage_changed:
        invalidate_species_counts(annotation_project_id)
    return await _with_stages(session, annotation_project)


@annotation_projects_router.get(
    "/detail/tag_scope/",
    response_model=schemas.ProjectTagScope,
)
async def get_annotation_project_tag_scope(
    session: Session,
    annotation_project_id: int,
):
    """Get the tag group or preset that an annotation project uses."""
    annotation_project = await api.annotation_projects.get(session, annotation_project_id)
    return await api.tag_management.get_project_tag_scope(session, annotation_project)


@annotation_projects_router.delete(
    "/detail/",
    response_model=schemas.AnnotationProject,
)
async def delete_annotation_project(
    session: Session,
    annotation_project_id: int,
):
    """Delete an annotation project."""
    annotation_project = await api.annotation_projects.get(
        session,
        annotation_project_id,
    )
    project = await api.annotation_projects.delete(session, annotation_project)
    await session.commit()
    return project


@annotation_projects_router.get(
    "/detail/progress/",
    response_model=schemas.AnnotationProjectProgress,
)
async def get_annotation_project_progress(
    session: Session,
    annotation_project_id: int,
):
    """Get progress statistics for an annotation project.

    This endpoint efficiently computes task status counts using SQL aggregation,
    avoiding the need to load all task objects into memory.
    """
    # Get total count of tasks for this project
    total_query = select(func.count(models.AnnotationTask.id)).where(
        models.AnnotationTask.annotation_project_id == annotation_project_id
    )
    total_result = await session.execute(total_query)
    total = total_result.scalar_one()

    # Count tasks by status badge state
    # For each task, we count if it has a badge with each state
    status_query = (
        select(
            models.AnnotationStatusBadge.state,
            func.count(func.distinct(models.AnnotationStatusBadge.annotation_task_id)),
        )
        .join(models.AnnotationTask, models.AnnotationTask.id == models.AnnotationStatusBadge.annotation_task_id)
        .where(models.AnnotationTask.annotation_project_id == annotation_project_id)
        .group_by(models.AnnotationStatusBadge.state)
    )

    status_result = await session.execute(status_query)
    status_counts = dict(status_result.all())

    # Extract counts for each state
    verified = status_counts.get(AnnotationState.verified, 0)
    rejected = status_counts.get(AnnotationState.rejected, 0)
    completed = status_counts.get(AnnotationState.completed, 0)
    assigned = status_counts.get(AnnotationState.assigned, 0)

    # Count tasks that are "done" (verified, rejected, or completed)
    # A task is done if it has at least one of these badges
    done_query = (
        select(func.count(func.distinct(models.AnnotationTask.id)))
        .select_from(models.AnnotationTask)
        .join(models.AnnotationStatusBadge, models.AnnotationTask.id == models.AnnotationStatusBadge.annotation_task_id)
        .where(
            models.AnnotationTask.annotation_project_id == annotation_project_id,
            models.AnnotationStatusBadge.state.in_([
                AnnotationState.verified,
                AnnotationState.rejected,
                AnnotationState.completed,
            ]),
        )
    )
    done_result = await session.execute(done_query)
    done_count = done_result.scalar_one()

    # Pending is total minus done
    pending = total - done_count

    return schemas.AnnotationProjectProgress(
        total=total,
        verified=verified,
        rejected=rejected,
        completed=completed,
        assigned=assigned,
        pending=pending,
    )


@annotation_projects_router.get(
    "/detail/species_counts/",
    response_model=list[schemas.SpeciesTagCount],
)
async def get_annotation_project_species_counts(
    session: Session,
    annotation_project_id: int,
    stage: schemas.Stage | None = None,
):
    """Get species tag counts for sound event annotations in a project.

    Counts the tags that show in ``stage`` (default: the project's default stage).
    """
    return await api.annotation_projects.get_species_counts(
        session,
        annotation_project_id,
        stage=stage,
    )


@annotation_projects_router.get(
    "/detail/prediction_corrections/",
    response_model=schemas.PredictionCorrectionStats,
)
async def get_annotation_project_prediction_corrections(
    session: Session,
    settings: SonariSettings,
    annotation_project_id: int,
):
    """Compare completed and verified tasks with the detector predictions in their GUANO files."""
    annotation_project = await api.annotation_projects.get(session, annotation_project_id)
    corrections = await get_prediction_corrections(session, annotation_project, settings.audio_dir)
    return summarize_corrections(corrections)


@annotation_projects_router.get(
    "/detail/prediction_history/",
    response_model=schemas.PredictionHistoryStats,
)
async def get_annotation_project_prediction_history(
    session: Session,
    annotation_project_id: int,
):
    """What reviewers did with the predictions in completed and verified tasks, from the edit history."""
    await api.annotation_projects.get(session, annotation_project_id)
    return await prediction_history.get_prediction_history_stats(session, annotation_project_id)


@annotation_projects_router.post(
    "/detail/prediction_history/backfill/",
    response_model=schemas.PredictionBackfillStatus,
)
async def start_annotation_project_prediction_backfill(
    session: Session,
    settings: SonariSettings,
    background_tasks: BackgroundTasks,
    annotation_project_id: int,
):
    """Start creating originals from the GUANO files, for edits made before the history existed."""
    await api.annotation_projects.get(session, annotation_project_id)
    status = await prediction_history.start_guano_backfill(session, annotation_project_id)
    background_tasks.add_task(prediction_history.run_guano_backfill, annotation_project_id, settings.audio_dir)
    return status


async def _project_with_call_boxes(session, annotation_project_id: int) -> schemas.AnnotationProject:
    project = await api.annotation_projects.get(session, annotation_project_id)
    if not project.has_call_boxes:
        raise HTTPException(
            status_code=400,
            detail=f"The sound events of {project.detector} projects are not boxes around calls.",
        )
    return project


async def _tag_id(session, tag_key: str, tag_value: str) -> int:
    tag_id = await session.scalar(
        select(models.Tag.id).where(models.Tag.key == tag_key, models.Tag.value == tag_value)
    )
    if tag_id is None:
        raise HTTPException(status_code=404, detail=f"No tag {tag_key}={tag_value}")
    return tag_id


@annotation_projects_router.get(
    "/detail/reference_calls/",
    response_model=schemas.ReferenceCalls,
)
async def get_annotation_project_reference_calls(
    session: Session,
    annotation_project_id: int,
    tag_key: str,
    tag_value: str,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """The clearest, loudest calls of a tag found so far, from as many recordings as possible."""
    await _project_with_call_boxes(session, annotation_project_id)
    tag_id = await _tag_id(session, tag_key, tag_value)
    return await call_level_jobs.get_reference_calls(session, annotation_project_id, tag_id, limit)


@annotation_projects_router.post(
    "/detail/reference_calls/",
    response_model=schemas.ReferenceCalls,
)
async def start_annotation_project_reference_calls(
    session: Session,
    settings: SonariSettings,
    background_tasks: BackgroundTasks,
    annotation_project_id: int,
    tag_key: str,
    tag_value: str,
):
    """Start searching for reference calls of the tag; a rerun searches further recordings."""
    await _project_with_call_boxes(session, annotation_project_id)
    tag_id = await _tag_id(session, tag_key, tag_value)
    await call_level_jobs.start_reference_search(session, annotation_project_id, tag_id)
    background_tasks.add_task(
        call_level_jobs.run_reference_search, annotation_project_id, tag_id, settings.audio_dir
    )
    return await call_level_jobs.get_reference_calls(session, annotation_project_id, tag_id)
