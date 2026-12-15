"""Sound Event Annotation model.

Sound events are the heart of the app, as they are the primary objects
of annotation. A sound event is any distinguishable sound within a
recording that is of interest to users.

This model merges the previous SoundEvent and SoundEventAnnotation models
into a single entity, as they were always used in a 1:1 relationship.
"""

import datetime
from typing import TYPE_CHECKING, Optional
from uuid import UUID

import sqlalchemy
import sqlalchemy.orm as orm
from soundevent import Geometry
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint

from sonari.models.base import Base
from sonari.models.tag import Tag
from sonari.models.user import User

if TYPE_CHECKING:
    from sonari.models.annotation_task import AnnotationTask
    from sonari.models.recording import Recording

__all__ = [
    "SOURCE_CLASSES",
    "SoundEventAnnotation",
    "SoundEventAnnotationFeature",
    "SoundEventAnnotationTag",
]

#: Where a tag link comes from (docs/database-concept.md §8.2): a model stage, a human, or a
#: human's rejection of a model label. NULL on links written before the column existed
#: means ``detector`` for a model user and ``human`` for anyone else (§8.3).
SOURCE_CLASSES = ("detector", "species_list", "passes", "human", "rejected")

#: Live events with a box index: the ones model revisions find by index.
_LIVE_BOX = "superseded_on IS NULL AND detector_box_index IS NOT NULL"


class SoundEventAnnotation(Base):
    """Sound Event Annotation model.

    This model combines what were previously separate SoundEvent and
    SoundEventAnnotation models.

    Attributes
    ----------
    id
        The database id of the sound event annotation.
    annotation_task_id
        The ID of the annotation task this sound event belongs to.
    recording_id
        The ID of the recording this sound event is in.
    geometry_type
        The type of geometry used to mark the RoI of the sound event.
    geometry
        The geometry of the mark used to mark the RoI of the sound event.
    created_by
        The user who created the annotation.
    tags
        A list of tags associated with the annotation.
    features
        A list of features associated with the sound event.

    Parameters
    ----------
    annotation_task_id : int
        The id of the annotation task to which the sound event annotation belongs.
    recording_id : int
        The id of the recording to which the sound event belongs.
    geometry : Geometry
        The geometry of the mark used to mark the RoI of the sound event.
    created_by_id : UUID, optional
        The id of the user who created the annotation.

    Notes
    -----
    The geometry attribute is stored as a JSON string in the database.

    Versions
    --------
    Before a user edit changes or deletes an event, its state (row, tags and features) is
    copied into a new row of this table: a *version*. Versions have ``superseded_on`` set;
    the live event keeps its id and has ``superseded_on`` NULL. ORM queries only see live
    events unless they opt in (see :mod:`sonari.models.sound_event_versions`).

    ``edit_id`` is the edit session that produced a state (NULL for imports), so one copy
    per event and session is enough.

    Boxes
    -----
    Events a model wrote carry ``detector_user_id``, ``detector_run_id`` and
    ``detector_box_index``, so a later revision of the model labels finds the event of each
    box (docs/database-concept.md §8.2, §8.7). All three are NULL on events written before
    the columns existed and on events users drew.
    """

    __tablename__ = "sound_event_annotation"
    __table_args__ = (
        # Serves lookups by task and ecohub's re-import delete by task and creator.
        Index("ix_sound_event_annotation_task_id_created_by_id", "annotation_task_id", "created_by_id"),
        # Carries the id and holds only live events, so tag filters find a task's
        # event ids without reading the table.
        Index(
            "ix_sound_event_annotation_task_id_id",
            "annotation_task_id",
            postgresql_include=["id"],
            postgresql_where=sqlalchemy.text("superseded_on IS NULL"),
            sqlite_where=sqlalchemy.text("superseded_on IS NULL"),
        ),
        Index("ix_sound_event_annotation_version_of_id", "version_of_id"),
        # One live event per box of a model in a task. The run isn't part of it: a first
        # write clears the indexes of older boxes in the task.
        Index(
            "uq_sound_event_annotation_box",
            "annotation_task_id",
            "detector_user_id",
            "detector_box_index",
            unique=True,
            postgresql_where=sqlalchemy.text(_LIVE_BOX),
            sqlite_where=sqlalchemy.text(_LIVE_BOX),
        ),
        # Event ids are never reused (versions refer to them); SQLite needs this for it.
        {"sqlite_autoincrement": True},
    )

    id: orm.Mapped[int] = orm.mapped_column(primary_key=True, init=False)
    annotation_task_id: orm.Mapped[int] = orm.mapped_column(
        ForeignKey("annotation_task.id", ondelete="CASCADE"),
        nullable=False,
    )
    recording_id: orm.Mapped[int] = orm.mapped_column(
        ForeignKey("recording.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    geometry_type: orm.Mapped[str] = orm.mapped_column(nullable=False)
    geometry: orm.Mapped[Geometry] = orm.mapped_column(nullable=False)
    created_by_id: orm.Mapped[Optional[UUID]] = orm.mapped_column(
        ForeignKey("user.id"),
        index=True,
    )

    # Versions (see the class docstring). All NULL on live events written by imports.
    edit_id: orm.Mapped[Optional[UUID]] = orm.mapped_column(default=None, kw_only=True)
    """Edit session that produced this state; NULL for imports and older edits."""
    version_of_id: orm.Mapped[Optional[int]] = orm.mapped_column(default=None, kw_only=True)
    """On versions: the live event's id. No foreign key, so versions outlive the event.
    NULL on GUANO versions of predictions whose event no longer exists."""
    superseded_on: orm.Mapped[Optional[datetime.datetime]] = orm.mapped_column(
        DateTime(timezone=True), default=None, kw_only=True
    )
    """When this state was replaced; NULL for the live event."""
    superseded_by_id: orm.Mapped[Optional[UUID]] = orm.mapped_column(
        ForeignKey("user.id", ondelete="SET NULL"), default=None, kw_only=True
    )
    superseded_edit_id: orm.Mapped[Optional[UUID]] = orm.mapped_column(default=None, kw_only=True)
    """Edit session that replaced this state."""
    version_reason: orm.Mapped[Optional[str]] = orm.mapped_column(default=None, kw_only=True)
    """``edited``, ``deleted`` (the event's last state), or ``guano`` (detector prediction
    read from a GUANO file for an edit made before versions existed)."""

    # Boxes (see the class docstring).
    detector_user_id: orm.Mapped[Optional[UUID]] = orm.mapped_column(ForeignKey("user.id"), default=None, kw_only=True)
    """Model user that wrote the box. Never changes, unlike ``created_by_id``."""
    detector_run_id: orm.Mapped[Optional[int]] = orm.mapped_column(default=None, kw_only=True)
    """ecohub ``ProcessorRun.id`` of the first write that made the box. No foreign key:
    ecohub's tables live in another database."""
    detector_box_index: orm.Mapped[Optional[int]] = orm.mapped_column(default=None, kw_only=True)
    """Position of the box in the detector stage of its file, before any filtering. NULL
    once a user moves or resizes the box: revisions no longer find it."""

    # Relationships
    annotation_task: orm.Mapped["AnnotationTask"] = orm.relationship(
        init=False,
        repr=False,
    )
    recording: orm.Mapped["Recording"] = orm.relationship(
        init=False,
        repr=False,
    )
    created_by: orm.Mapped[Optional[User]] = orm.relationship(
        foreign_keys=[created_by_id],
        init=False,
        repr=False,
    )
    tags: orm.Mapped[list[Tag]] = orm.relationship(
        secondary="sound_event_annotation_tag",
        viewonly=True,
        default_factory=list,
        repr=False,
        init=False,
    )
    features: orm.Mapped[list["SoundEventAnnotationFeature"]] = orm.relationship(
        back_populates="sound_event_annotation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        init=False,
        repr=False,
        default_factory=list,
    )
    tag_links: orm.Mapped[list["SoundEventAnnotationTag"]] = orm.relationship(
        viewonly=True,
        init=False,
        repr=False,
        default_factory=list,
    )
    """The tag links themselves, with stage and confidence (read only)."""


class SoundEventAnnotationFeature(Base):
    """Sound Event Annotation Feature model.

    Attributes
    ----------
    name
        The name of the feature.
    value
        The value of the feature.

    Parameters
    ----------
    sound_event_annotation_id : int
        The id of the sound event annotation to which the feature belongs.
    name : str
        The name of the feature.
    value : float
        The value of the feature.
    """

    __tablename__ = "sound_event_annotation_feature"
    __table_args__ = (
        UniqueConstraint(
            "sound_event_annotation_id",
            "name",
        ),
    )

    sound_event_annotation_id: orm.Mapped[int] = orm.mapped_column(
        ForeignKey("sound_event_annotation.id", ondelete="CASCADE"),
        nullable=False,
        primary_key=True,
    )
    name: orm.Mapped[str] = orm.mapped_column(nullable=False, primary_key=True)
    value: orm.Mapped[float] = orm.mapped_column(nullable=False)

    # Relations
    sound_event_annotation: orm.Mapped[SoundEventAnnotation] = orm.relationship(
        back_populates="features",
        init=False,
        repr=False,
    )


class SoundEventAnnotationTag(Base):
    """Sound Event Annotation tag model.

    Tracks which user attached which tag to a sound event annotation.

    Attributes
    ----------
    sound_event_annotation
        The annotation to which the tag belongs.
    tag
        The tag attached to the annotation.
    created_by
        The user who attached the tag.

    Parameters
    ----------
    sound_event_annotation_id : int
        The id of the annotation to which the tag belongs.
    tag_id : int
        The id of the tag attached to the annotation.
    created_by_id : UUID, optional
        The id of the user who attached the tag.

    Notes
    -----
    A model writes up to one link per stage for the same tag, so the unique index includes
    ``source_class``. NULLs count as one value in it (COALESCE, which works on every
    PostgreSQL version, unlike NULLS NOT DISTINCT).
    """

    __tablename__ = "sound_event_annotation_tag"
    __table_args__ = (
        Index(
            "uq_sound_event_annotation_tag_stage",
            "sound_event_annotation_id",
            "tag_id",
            sqlalchemy.text("COALESCE(created_by_id, '00000000-0000-0000-0000-000000000000')"),
            sqlalchemy.text("COALESCE(source_class, '')"),
            unique=True,
        ),
        Index("ix_sound_event_annotation_tag_tag_id_sea_id", "tag_id", "sound_event_annotation_id"),
        CheckConstraint(f"source_class IN ({', '.join(repr(c) for c in SOURCE_CLASSES)})", name="source_class"),
    )

    id: orm.Mapped[int] = orm.mapped_column(primary_key=True, init=False)
    # Indexed by uq_sound_event_annotation_tag_stage, which starts with this column.
    sound_event_annotation_id: orm.Mapped[int] = orm.mapped_column(
        ForeignKey("sound_event_annotation.id", ondelete="CASCADE"),
    )
    # Indexed by ix_sound_event_annotation_tag_tag_id_sea_id, which starts with this column.
    tag_id: orm.Mapped[int] = orm.mapped_column(
        ForeignKey("tag.id", ondelete="CASCADE"),
    )
    created_by_id: orm.Mapped[Optional[UUID]] = orm.mapped_column(
        ForeignKey("user.id"),
        index=True,
    )
    source_class: orm.Mapped[Optional[str]] = orm.mapped_column(String(16), default=None, kw_only=True)
    """One of :data:`SOURCE_CLASSES`; NULL on older links (see the module constant)."""
    confidence: orm.Mapped[Optional[float]] = orm.mapped_column(default=None, kw_only=True)
    """Model confidence of this link; NULL for human links, ``pass:`` and ``pass_state:``
    links, and links written before the column existed (their confidence is a feature)."""
    postprocess_revision_id: orm.Mapped[Optional[int]] = orm.mapped_column(
        ForeignKey("postprocess_revision.id"), default=None, kw_only=True
    )
    """Revision that wrote this model link; NULL for human links and older links."""

    # Relationships
    sound_event_annotation: orm.Mapped[SoundEventAnnotation] = orm.relationship(
        init=False,
        repr=False,
    )
    tag: orm.Mapped[Tag] = orm.relationship(
        back_populates="sound_event_annotation_tags",
        init=False,
        repr=False,
    )
    created_by: orm.Mapped[Optional[User]] = orm.relationship(
        back_populates="sound_event_annotation_tags",
        init=False,
        repr=False,
    )
