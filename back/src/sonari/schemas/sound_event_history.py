"""Schemas for sound event versions (edit history) and prediction stats."""

import datetime
from typing import Optional
from uuid import UUID

from pydantic import Field
from soundevent import Geometry

from sonari.schemas.annotation_projects import PredictionCorrectionCount, PredictionCorrectionTarget
from sonari.schemas.base import BaseSchema

__all__ = [
    "PredictionHistoryStats",
    "SoundEventLiveState",
    "SoundEventTaskHistory",
    "SoundEventVersion",
    "SoundEventVersionTag",
]


class SoundEventVersionTag(BaseSchema):
    """A tag of a sound event version."""

    key: str
    value: str

    confidence: Optional[float] = None
    """Detector confidence for this tag, if the version had one."""


class SoundEventVersion(BaseSchema):
    """An old state of a sound event, replaced by an edit or ended by a delete."""

    id: int

    version_of_id: Optional[int] = None
    """The event's id."""

    annotation_task_id: int
    geometry_type: str
    geometry: Geometry = Field(..., discriminator="type")
    tags: list[SoundEventVersionTag] = Field(default_factory=list)

    created_by_id: Optional[UUID] = None
    """Owner of this state, e.g. the detector user for an import."""

    created_by_username: Optional[str] = None

    created_on: datetime.datetime
    """When the event was created."""

    edit_id: Optional[UUID] = None
    """Edit session that produced this state; None for imports."""

    superseded_on: datetime.datetime
    superseded_by_id: Optional[UUID] = None
    superseded_by_username: Optional[str] = None

    superseded_edit_id: Optional[UUID] = None
    """Edit session that replaced this state."""

    version_reason: str
    """``edited``, ``deleted`` (the event's last state), ``reset`` or ``restored``."""

    stage_tags: Optional[dict[str, list[SoundEventVersionTag]]] = None
    """Per stage, the tags this state shows in it; only in projects with stages."""


class SoundEventLiveState(BaseSchema):
    """When a task's live sound event got its current state."""

    id: int
    edit_id: Optional[UUID] = None
    """Edit session that produced the state; None for imports and older edits."""

    created_on: datetime.datetime
    created_by_username: Optional[str] = None

    stage_tags: Optional[dict[str, list[SoundEventVersionTag]]] = None
    """Per stage, the tags the event shows in it; only in projects with stages."""


class SoundEventTaskHistory(BaseSchema):
    """Versions of one annotation task's sound events, oldest replaced first."""

    annotation_task_id: int
    versions: list[SoundEventVersion]
    live: list[SoundEventLiveState]

    stages: list[str] = Field(default_factory=list)
    """Model stages of the project, first to last; empty for a project without stages."""

    stage: Optional[str] = None
    """The stage the task shows now."""


class PredictionHistoryStats(BaseSchema):
    """What reviewers did with the predictions in a project's completed and verified tasks.

    A prediction is an imported sound event with a detector confidence. Untouched ones count
    as confirmed; edited ones are compared with their oldest version.
    """

    reviewed_tasks: int
    """Tasks marked completed or verified."""

    predicted_events: int
    """Predicted sound events in the reviewed tasks, including deleted ones with a version."""

    edited_events: int
    """Predicted sound events that reviewers changed or deleted."""

    species: list[PredictionCorrectionCount]
    """Outcomes per predicted tag, most predicted first."""

    added: list[PredictionCorrectionTarget]
    """Tags of sound events reviewers drew themselves."""
