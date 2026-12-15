"""Module defining the main database models of sonari.

We are using SQLAlchemy to define our database models. The models are
defined in separate files, and then imported into this module. This
allows us to keep the models organized, and also allows us to import the
models into other modules without having to import the entire database
module.
"""

from sonari.models.annotation_project import STAGES, AnnotationProject
from sonari.models.annotation_task import (
    AnnotationStatusBadge,
    AnnotationTask,
    AnnotationTaskTag,
)
from sonari.models.app_token import AppToken
from sonari.models.base import Base
from sonari.models.dataset import Dataset, DatasetRecording
from sonari.models.note import Note
from sonari.models.postprocess_revision import REVISION_TRIGGERS, PostprocessRevision
from sonari.models.recording import (
    Recording,
    RecordingFeature,
    RecordingOwner,
)
from sonari.models.sound_event_annotation import (
    SOURCE_CLASSES,
    SoundEventAnnotation,
    SoundEventAnnotationFeature,
    SoundEventAnnotationTag,
)
from sonari.models.prediction_backfill import PredictionBackfill
from sonari.models.call_level_job import CallLevelJob
from sonari.models.sound_event_versions import INCLUDE_VERSIONS, live
from sonari.models.tag import Tag
from sonari.models.tag_group import Species, SpeciesName, TagGroup, TagPreset, TagPresetTag
from sonari.models.user import SPECIES_DISPLAYS, User

__all__ = [
    "AppToken",
    "AnnotationProject",
    "STAGES",
    "AnnotationStatusBadge",
    "AnnotationTask",
    "AnnotationTaskTag",
    "Base",
    "Dataset",
    "DatasetRecording",
    "Note",
    "PostprocessRevision",
    "REVISION_TRIGGERS",
    "Recording",
    "RecordingFeature",
    "RecordingOwner",
    "SoundEventAnnotation",
    "SoundEventAnnotationFeature",
    "SoundEventAnnotationTag",
    "SOURCE_CLASSES",
    "INCLUDE_VERSIONS",
    "PredictionBackfill",
    "CallLevelJob",
    "live",
    "Species",
    "SpeciesName",
    "Tag",
    "TagGroup",
    "TagPreset",
    "TagPresetTag",
    "User",
    "SPECIES_DISPLAYS",
]
