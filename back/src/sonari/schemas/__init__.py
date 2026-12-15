"""Schemas for Sonari data models.

The Sonari Python API returns these schemas to the user, and they are
the main way that the user interacts with the data.

Schemas are defined using Pydantic, and are used to validate data before
it is inserted into the database, and also to validate data before it is
returned to the user.

Most database models have multiple schemas, a main schema that is used
to return data to the user, and a create and update schema that is used
to validate data before it is inserted into the database.
"""

from sonari.schemas.annotation_projects import (
    AnnotationProject,
    AnnotationProjectCreate,
    AnnotationProjectProgress,
    AnnotationProjectUpdate,
    GuidedTourAvailableResponse,
    GuidedTourEnsureRequest,
    GuidedTourEnsureResponse,
    GuidedTourProgress,
    GuidedTourVariant,
    PredictionCorrectionCount,
    PredictionCorrectionStats,
    PredictionCorrectionTarget,
    SpeciesTagCount,
    Stage,
)
from sonari.schemas.annotation_tasks import (
    SoundEventMainFrequency,
    AnnotationStatusBadge,
    AnnotationStatusBadgeUpdate,
    AnnotationTask,
    AnnotationTaskBulkAddBadge,
    AnnotationTaskBulkRemoveBadge,
    AnnotationTaskBulkResolve,
    AnnotationTaskBulkAddTag,
    AnnotationTaskBulkDeleteSoundEvents,
    AnnotationTaskBulkFailure,
    AnnotationTaskBulkReplaceSoundEventTags,
    AnnotationTaskBulkResult,
    AnnotationTaskBulkTagSummary,
    SoundEventTagBulkCount,
    SoundEventTagStats,
    AnnotationTaskCreate,
    AnnotationTaskIndex,
    AnnotationTaskTimeNeighbours,
    AnnotationTaskStats,
    AnnotationTaskNight,
    AnnotationTaskNightTotal,
    AnnotationTaskTag,
    AnnotationTaskUpdate,
)
from sonari.schemas.audio import AudioParameters
from sonari.schemas.base import Page
from sonari.schemas.datasets import (
    Dataset,
    DatasetCreate,
    DatasetRecording,
    DatasetRecordingCreate,
    DatasetUpdate,
)
from sonari.schemas.features import Feature
from sonari.schemas.notes import Note, NoteCreate, NoteUpdate
from sonari.schemas.recordings import (
    Recording,
    RecordingCreate,
    RecordingUpdate,
)
from sonari.schemas.sound_event_annotations import (
    SoundEventAnnotation,
    SoundEventAnnotationCreate,
    SoundEventAnnotationTag,
    SoundEventAnnotationUpdate,
    TagConfidence,
    TagSource,
)
from sonari.schemas.call_levels import CallLevelJobStatus, ReferenceCall, ReferenceCalls
from sonari.schemas.sound_event_history import (
    PredictionBackfillStatus,
    PredictionHistoryStats,
    SoundEventLiveState,
    SoundEventTaskHistory,
    SoundEventVersion,
    SoundEventVersionTag,
)
from sonari.schemas.spectrograms import (
    AmplitudeParameters,
    Scale,
    SpectrogramParameters,
    STFTParameters,
    Window,
)
from sonari.schemas.tags import (
    ProjectTagScope,
    BatSpeciesName,
    SpeciesInfo,
    SpeciesTags,
    Tag,
    TagAssignGroup,
    TagCreate,
    TagDetail,
    TagGroup,
    TagGroupCreate,
    TagGroupUpdate,
    TagMerge,
    TagMergeResult,
    TagPreset,
    TagPresetCreate,
    TagPresetUpdate,
    TagScope,
    TagShortcutSet,
    TagUpdate,
)
from sonari.schemas.users import SimpleUser, SpeciesDisplay, UserCreate, UserPreferencesUpdate, UserUpdate

__all__ = [
    "SoundEventMainFrequency",
    "AmplitudeParameters",
    "AnnotationProject",
    "AnnotationProjectCreate",
    "AnnotationProjectProgress",
    "AnnotationProjectUpdate",
    "GuidedTourAvailableResponse",
    "GuidedTourEnsureRequest",
    "GuidedTourEnsureResponse",
    "GuidedTourProgress",
    "GuidedTourVariant",
    "PredictionCorrectionCount",
    "PredictionCorrectionStats",
    "PredictionCorrectionTarget",
    "SpeciesTagCount",
    "Stage",
    "AnnotationStatusBadge",
    "AnnotationStatusBadgeUpdate",
    "AnnotationTask",
    "AnnotationTaskBulkAddBadge",
    "AnnotationTaskBulkRemoveBadge",
    "AnnotationTaskBulkResolve",
    "AnnotationTaskBulkAddTag",
    "AnnotationTaskBulkDeleteSoundEvents",
    "AnnotationTaskBulkFailure",
    "AnnotationTaskBulkReplaceSoundEventTags",
    "AnnotationTaskBulkResult",
    "AnnotationTaskBulkTagSummary",
    "SoundEventTagBulkCount",
    "SoundEventTagStats",
    "AnnotationTaskCreate",
    "AnnotationTaskTag",
    "AnnotationTaskUpdate",
    "AnnotationTaskIndex",
    "AnnotationTaskTimeNeighbours",
    "AnnotationTaskStats",
    "AnnotationTaskNight",
    "AnnotationTaskNightTotal",
    "AudioParameters",
    "Dataset",
    "DatasetCreate",
    "DatasetRecording",
    "DatasetRecordingCreate",
    "DatasetUpdate",
    "Feature",
    "Note",
    "NoteCreate",
    "NoteUpdate",
    "Page",
    "Recording",
    "RecordingCreate",
    "RecordingUpdate",
    "STFTParameters",
    "Scale",
    "SimpleUser",
    "SoundEventAnnotation",
    "TagConfidence",
    "TagSource",
    "SoundEventAnnotationCreate",
    "SoundEventAnnotationTag",
    "SoundEventAnnotationUpdate",
    "PredictionBackfillStatus",
    "CallLevelJobStatus",
    "ReferenceCall",
    "ReferenceCalls",
    "PredictionHistoryStats",
    "SoundEventLiveState",
    "SoundEventTaskHistory",
    "SoundEventVersion",
    "SoundEventVersionTag",
    "SpectrogramParameters",
    "ProjectTagScope",
    "BatSpeciesName",
    "SpeciesInfo",
    "SpeciesTags",
    "Tag",
    "TagAssignGroup",
    "TagCreate",
    "TagDetail",
    "TagGroup",
    "TagGroupCreate",
    "TagGroupUpdate",
    "TagMerge",
    "TagMergeResult",
    "TagPreset",
    "TagPresetCreate",
    "TagPresetUpdate",
    "TagScope",
    "TagShortcutSet",
    "TagUpdate",
    "UserCreate",
    "UserPreferencesUpdate",
    "UserUpdate",
    "SpeciesDisplay",
    "Window",
]


AnnotationTask.model_rebuild()
AnnotationProject.model_rebuild()
Recording.model_rebuild()
SoundEventAnnotation.model_rebuild()
Note.model_rebuild()
