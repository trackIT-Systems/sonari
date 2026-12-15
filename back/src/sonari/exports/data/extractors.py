"""Data extraction utilities for exports."""

from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from sonari import models
from sonari.filters.annotation_tasks import AnnotationTaskFilter
from sonari.routes.dependencies import Session
from sonari.utils.species_catalog import scientific_name


def recording_station(recording: models.Recording) -> str:
    """Return a deterministic station label for a recording.

    If the recording belongs to one or more datasets, the station is the
    sorted, comma-separated join of all dataset names. Otherwise it falls back
    to the recording's root-relative path. This is deterministic when a
    recording is linked to multiple datasets, unlike picking the first link.
    """
    if recording.recording_datasets:
        return ", ".join(
            sorted({dr.dataset.name for dr in recording.recording_datasets})
        )
    return str(recording.path)


async def extract_batch(
    session: Session,
    project_ids: List[int],
    offset: int,
    batch_size: int,
    task_filter: AnnotationTaskFilter | None = None,
) -> List[models.SoundEventAnnotation]:
    """Extract a batch of sound event annotations filtered by project IDs and task filters."""
    stmt = (
        select(models.SoundEventAnnotation)
        .join(models.AnnotationTask)
        .where(models.AnnotationTask.annotation_project_id.in_(project_ids))
        .options(
            # Essential relationships with optimized eager loading
            selectinload(models.SoundEventAnnotation.features),
            joinedload(models.SoundEventAnnotation.recording)
            .selectinload(models.Recording.recording_datasets)
            .joinedload(models.DatasetRecording.dataset),
            selectinload(models.SoundEventAnnotation.tags),
            joinedload(models.SoundEventAnnotation.created_by),
            joinedload(models.SoundEventAnnotation.annotation_task)
            .selectinload(models.AnnotationTask.status_badges)
            .joinedload(models.AnnotationStatusBadge.user),
            joinedload(models.SoundEventAnnotation.annotation_task).selectinload(models.AnnotationTask.tags),
        )
        .order_by(models.SoundEventAnnotation.id.asc())
        .offset(offset)
        .limit(batch_size)
    )

    if task_filter is not None:
        stmt = task_filter.filter(stmt)

    result = await session.execute(stmt)
    batch_annotations = result.unique().scalars().all()

    return batch_annotations


async def load_status_badges_for_batch(session: Session, annotations: List[models.SoundEventAnnotation]) -> None:
    """Load status badges separately to avoid complex nested joins."""
    # Get all annotation task IDs from the batch
    task_ids = []
    for annotation in annotations:
        if annotation.annotation_task:
            task_ids.append(annotation.annotation_task.id)

    if not task_ids:
        return

    # Load status badges for all tasks in one query
    badges_stmt = (
        select(models.AnnotationStatusBadge)
        .options(joinedload(models.AnnotationStatusBadge.user))
        .filter(models.AnnotationStatusBadge.annotation_task_id.in_(task_ids))
    )

    await session.execute(badges_stmt)


async def extract_annotation_data(annotation: models.SoundEventAnnotation) -> Dict[str, Any]:
    """Extract data from a single sound event annotation."""
    recording = annotation.recording

    station = recording_station(recording)

    # Extract filename
    filename = str(recording.path)

    # Extract sound event tags
    sound_event_tags = [scientific_name(tag.value) if tag.key == "species" else tag.value for tag in annotation.tags]
    sound_event_tags_str = ", ".join(sound_event_tags)

    features = {
        "media_duration": None,
        "detection_confidence": None,
        "species_confidence": None,
    }

    for feature_rel in annotation.features:
        feature_name = feature_rel.name
        feature_value = feature_rel.value

        if feature_name == "media_duration":
            features["media_duration"] = feature_value
        elif feature_name.startswith("detection_confidence"):
            if features["detection_confidence"] is None or feature_value > features["detection_confidence"]:
                features["detection_confidence"] = feature_value
        elif feature_name.startswith("species_confidence"):
            if features["species_confidence"] is None or feature_value > features["species_confidence"]:
                features["species_confidence"] = feature_value

    # Extract bounding box coordinates from geometry
    from .processors import extract_bounding_box_coordinates

    geometry = annotation.geometry
    bbox_coords = extract_bounding_box_coordinates(geometry)

    # Extract user who created the sound event
    created_by_user = annotation.created_by.username if annotation.created_by else None

    # Extract task status badges per user
    status_badges = {}
    if annotation.annotation_task:
        for badge in annotation.annotation_task.status_badges:
            username = badge.user.username if badge.user else "system"
            status_badges[username] = badge.state.value

    status_badges_str = ", ".join([f"{user}:{status}" for user, status in status_badges.items()])

    # Extract annotation task tags (key: value)
    task_tags_str = ""
    if annotation.annotation_task and annotation.annotation_task.tags:
        task_tags_str = ", ".join(
            f"{tag.key}: {tag.value}" for tag in annotation.annotation_task.tags
        )

    # Extract recording fields (date, time, longitude, latitude)
    recording_date = recording.date.strftime("%Y-%m-%d") if recording.date else None
    recording_time = recording.time.strftime("%H:%M:%S") if recording.time else None
    recording_longitude = recording.longitude
    recording_latitude = recording.latitude

    return {
        "filename": filename,
        "station": station,
        "date": recording_date,
        "time": recording_time,
        "longitude": recording_longitude,
        "latitude": recording_latitude,
        "sound_event_tags": sound_event_tags_str,
        "media_duration": features["media_duration"],
        "detection_confidence": features["detection_confidence"],
        "species_confidence": features["species_confidence"],
        "start_time": bbox_coords["start_time"],
        "lower_frequency": bbox_coords["lower_frequency"],
        "end_time": bbox_coords["end_time"],
        "higher_frequency": bbox_coords["higher_frequency"],
        "user": created_by_user,
        "task_status_badges": status_badges_str,
        "task_tags": task_tags_str,
        "geometry_type": annotation.geometry_type,
    }
