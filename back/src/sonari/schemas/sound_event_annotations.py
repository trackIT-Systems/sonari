"""Schemas for Sound Event Annotation related objects."""

from typing import TYPE_CHECKING, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator
from soundevent import Geometry

from sonari.schemas.base import BaseSchema
from sonari.schemas.features import Feature
from sonari.schemas.recordings import Recording
from sonari.schemas.tags import Tag, TagCreate
from sonari.schemas.users import SimpleUser

if TYPE_CHECKING:
    from sonari.schemas.annotation_tasks import AnnotationTask

__all__ = [
    "SourceClass",
    "SoundEventAnnotation",
    "SoundEventAnnotationCreate",
    "SoundEventAnnotationTag",
    "SoundEventAnnotationUpdate",
    "TagConfidence",
    "TagSource",
]


#: Where a tag link comes from (sonari.models.SOURCE_CLASSES).
SourceClass = Literal["detector", "species_list", "passes", "human", "rejected"]


class TagConfidence(BaseModel):
    """The model's confidence in a tag that shows on a sound event."""

    key: str
    value: str
    confidence: float


class TagSource(BaseModel):
    """Where a tag that shows on a sound event comes from (sonari#152)."""

    key: str
    value: str
    source_class: SourceClass
    """Stage of the model label, or ``human``."""
    differs_from_detector: bool = False
    """A species-list or pass label that differs from the detector label of its key."""
    overrides_model: bool = False
    """A human label that hides a model label of its key."""
    revision_id: int | None = None
    """The postprocess revision that wrote the model label; passes group by it (§8.5)."""


class SoundEventAnnotationTag(BaseModel):
    """Schema for a SoundEventAnnotationTag."""

    tag: Tag
    """Tag attached to this annotation."""

    created_by: SimpleUser | None
    """User who created this annotation."""

    source_class: SourceClass | None = None
    """Stage or human source of the link; None on links written before stages existed."""

    confidence: float | None = None
    """Model confidence of the link; None for human links and older links."""

    postprocess_revision_id: int | None = None
    """Revision of model labels that wrote the link."""


def _validate_geometry_non_negative_time(geometry: Geometry) -> None:
    """Raise ValueError if geometry has negative time coordinates."""
    if not hasattr(geometry, "coordinates"):
        return
    coords = geometry.coordinates
    # TimeInterval: [start_time, end_time]
    if geometry.type == "TimeInterval" and isinstance(coords, (list, tuple)) and len(coords) >= 2:
        if coords[0] < 0 or coords[1] < 0:
            raise ValueError("Time coordinates must be non-negative")
    # TimeStamp: single time value
    elif geometry.type == "TimeStamp":
        val = coords if isinstance(coords, (int, float)) else (coords[0] if coords else None)
        if val is not None and val < 0:
            raise ValueError("Time coordinates must be non-negative")
    # Point: [time, frequency]
    elif geometry.type == "Point" and isinstance(coords, (list, tuple)) and len(coords) >= 1:
        if coords[0] < 0:
            raise ValueError("Time coordinates must be non-negative")
    # BoundingBox: [start_time, lower_freq, end_time, higher_freq]
    elif geometry.type == "BoundingBox" and isinstance(coords, (list, tuple)) and len(coords) >= 4:
        if coords[0] < 0 or coords[2] < 0:
            raise ValueError("Time coordinates must be non-negative")


class SoundEventAnnotationCreate(BaseModel):
    """Schema for data required to create a SoundEventAnnotation."""

    geometry: Geometry = Field(..., discriminator="type")
    """Geometry of this annotation."""

    tags: list[TagCreate] = Field(default_factory=list)
    """Tags attached to this annotation."""

    @model_validator(mode="after")
    def validate_geometry_times(self):
        """Validate that geometry time coordinates are non-negative."""
        _validate_geometry_non_negative_time(self.geometry)
        return self


class SoundEventAnnotation(BaseSchema):
    """Schema for a SoundEventAnnotation.

    This schema combines what were previously separate SoundEvent and
    SoundEventAnnotation models.
    """

    id: int
    """Database ID of this annotation."""

    annotation_task_id: int
    """The ID of the annotation task to which this annotation belongs."""

    recording_id: int
    """Recording this sound event is in."""

    geometry_type: str
    """The type of geometry used to mark the RoI of the sound event."""

    geometry: Geometry = Field(..., discriminator="type")
    """The geometry of the mark used to mark the RoI of the sound event."""

    created_by_id: UUID
    """UUID of the user that created the sound event annotation"""

    tags: Optional[list[Tag]] = None
    """Tags attached to this annotation. Read endpoints return the tags that show in the
    requested stage (sonari.services.label_resolution)."""

    no_pass: bool = False
    """Stage ``passes``, and the event's species label comes from the species list: the
    event is in no pass."""

    tag_sources: list[TagSource] = Field(default_factory=list)
    """Stage and markers of each shown tag, in the order of ``tags`` (read endpoints)."""

    tag_confidences: list[TagConfidence] = Field(default_factory=list)
    """Confidence of the shown tags whose link carries one (written since sonari#150).
    Older events carry it in ``features`` instead."""

    features: Optional[list[Feature]] = None
    """Features associated with this sound event."""

    annotation_task: Optional["AnnotationTask"] = None
    """The annotation task this sound event annotation belongs to"""

    recording: Optional[Recording] = None
    """The recordging this sound event annotation belongs to"""

    created_by: SimpleUser | None
    """User who created this annotation."""

    detector_user_id: UUID | None = None
    """Model user that wrote the box; None for events users drew and older events."""

    detector_run_id: int | None = None
    """ecohub run of the first write that made the box."""

    detector_box_index: int | None = None
    """Position of the box in the detector stage; None once a user moved the box."""

    @model_validator(mode="after")
    def clip_geometry_to_task_bounds(self):
        """Clip geometry to annotation task bounds on read."""
        task = self.annotation_task
        recording = self.recording or (task.recording if task else None)
        if task is None or recording is None:
            return self

        from sonari.geometry.bounds import clip_geometry

        clipped_geometry = clip_geometry(
            self.geometry,
            time_min=task.start_time,
            time_max=task.end_time,
            freq_max=recording.samplerate / 2,
        )
        if clipped_geometry is None:
            return self

        update = {"geometry": clipped_geometry}
        if clipped_geometry.type != self.geometry_type:
            update["geometry_type"] = clipped_geometry.type
        return self.model_copy(update=update)


class SoundEventAnnotationUpdate(BaseSchema):
    """Schema for data required to update a SoundEventAnnotation."""

    geometry: Geometry = Field(..., discriminator="type")
    """Geometry of this annotation."""

    @model_validator(mode="after")
    def validate_geometry_times(self):
        """Validate that geometry time coordinates are non-negative."""
        _validate_geometry_non_negative_time(self.geometry)
        return self
