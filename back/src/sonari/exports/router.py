"""REST API routes for exports."""

from typing import Annotated, Literal

from fastapi import Depends, Query

from .constants import ExportConstants
from .services import (
    CorrectionsService,
    DumpService,
    MultiBaseService,
    PassesService,
    ProBatService,
    StatsService,
    TimeService,
    YearlyActivityService,
)
from sonari.filters.annotation_tasks import AnnotationTaskFilter
from sonari.routes.dependencies import Session, SonariSettings
from sonari.routes.dependencies.auth import create_authenticated_router

export_router = create_authenticated_router()


@export_router.get("/multibase/")
async def export_multibase(
    session: Session,
    annotation_project_ids: Annotated[list[int], Query()],
    tags: Annotated[list[str], Query()],
    statuses: Annotated[list[str] | None, Query()] = None,
):
    """Export annotation projects in MultiBase format."""
    service = MultiBaseService(session)
    return await service.export_multibase(annotation_project_ids, tags, statuses)


@export_router.get("/probat/")
async def export_probat(
    session: Session,
    annotation_project_ids: Annotated[list[int], Query()],
    tags: Annotated[list[str] | None, Query()] = None,
    statuses: Annotated[list[str] | None, Query()] = None,
    start_date: Annotated[str | None, Query()] = None,
    end_date: Annotated[str | None, Query()] = None,
    group_species: bool = False,
    posttrigger_ms: Annotated[int | None, Query(gt=0)] = None,
):
    """Export annotation projects in ProBat CSV format."""
    service = ProBatService(session)
    return await service.export_probat(
        annotation_project_ids,
        tags,
        statuses,
        start_date,
        end_date,
        group_species,
        posttrigger_ms,
    )


@export_router.get("/corrections/")
async def export_corrections(
    session: Session,
    settings: SonariSettings,
    annotation_project_ids: Annotated[list[int], Query()],
    source: Literal["history", "guano"] = "history",
):
    """Export reviewer corrections of detector predictions in CSV format.

    ``history`` compares the edit history with the live events. ``guano`` compares the
    detections in the GUANO files next to the audio instead, for edits made before
    versions existed.
    """
    service = CorrectionsService(session)
    return await service.export_corrections(annotation_project_ids, settings.audio_dir, source)


@export_router.get("/dump/")
async def export_dump(
    session: Session,
    annotation_project_ids: Annotated[list[int], Query()],
    task_filter: Annotated[AnnotationTaskFilter, Depends(AnnotationTaskFilter)],  # type: ignore
):
    """Export sound event annotation data in CSV format with streaming."""
    service = DumpService(session)
    return await service.export_dump(annotation_project_ids, task_filter)


@export_router.get("/passes/")
async def export_passes(
    session: Session,
    annotation_project_ids: Annotated[list[int], Query()],
    tags: Annotated[list[str], Query()],
    statuses: Annotated[list[str] | None, Query()] = None,
    event_count: int = ExportConstants.DEFAULT_EVENT_COUNT,
    time_period_type: str = "predefined",
    predefined_period: Annotated[str | None, Query()] = None,
    custom_period_value: Annotated[int | None, Query()] = None,
    custom_period_unit: Annotated[str | None, Query()] = None,
    start_date: Annotated[str | None, Query()] = None,
    end_date: Annotated[str | None, Query()] = None,
    group_species: bool = False,
):
    """Export passes analysis in CSV format or JSON with chart."""
    service = PassesService(session)
    return await service.export_passes(
        annotation_project_ids,
        tags,
        statuses,
        event_count,
        time_period_type,
        predefined_period,
        custom_period_value,
        custom_period_unit,
        start_date,
        end_date,
        group_species,
    )


@export_router.get("/stats/")
async def export_stats(
    session: Session,
    annotation_project_ids: Annotated[list[int], Query()],
    tags: Annotated[list[str], Query()],
    statuses: Annotated[list[str] | None, Query()] = None,
    group_species: bool = False,
):
    """Export recording statistics grouped by annotation project, status badge, and tag."""
    service = StatsService(session)
    return await service.export_stats(annotation_project_ids, tags, statuses, group_species)


@export_router.get("/time/")
async def export_time(
    session: Session,
    annotation_project_ids: Annotated[list[int], Query()],
    tags: Annotated[list[str], Query()],
    statuses: Annotated[list[str] | None, Query()] = None,
    time_period_type: str = "predefined",
    predefined_period: Annotated[str | None, Query()] = None,
    custom_period_value: Annotated[int | None, Query()] = None,
    custom_period_unit: Annotated[str | None, Query()] = None,
    start_date: Annotated[str | None, Query()] = None,
    end_date: Annotated[str | None, Query()] = None,
    group_species: bool = False,
):
    """Export time-based event counts in CSV format or JSON with chart."""
    service = TimeService(session)
    return await service.export_time(
        annotation_project_ids,
        tags,
        statuses,
        time_period_type,
        predefined_period,
        custom_period_value,
        custom_period_unit,
        start_date,
        end_date,
        group_species,
    )


@export_router.get("/yearly-activity/")
async def export_yearly_activity(
    session: Session,
    annotation_project_ids: Annotated[list[int], Query()],
    tags: Annotated[list[str], Query()],
    statuses: Annotated[list[str] | None, Query()] = None,
    start_date: Annotated[str | None, Query()] = None,
    end_date: Annotated[str | None, Query()] = None,
    group_species: bool = False,
):
    """Export yearly activity heatmap showing events by hour of day vs day of year."""
    service = YearlyActivityService(session)
    return await service.export_yearly_activity(
        annotation_project_ids,
        tags,
        statuses,
        start_date,
        end_date,
        group_species,
    )
