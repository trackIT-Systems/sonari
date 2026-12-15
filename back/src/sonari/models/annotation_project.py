"""Annotation Project model.

An annotation project is a focused effort to label specific sound events
in a set of recordings. Each project
has a unique name and is divided into individual tasks, each
consisting of a part of audio from the recordings.
"""

from typing import TYPE_CHECKING, Optional
from uuid import UUID

import sqlalchemy.orm as orm
from sqlalchemy import CheckConstraint, ForeignKey, String

from sonari.models.annotation_task import AnnotationTask
from sonari.models.base import Base

if TYPE_CHECKING:
    from sonari.models.user import User

__all__ = [
    "AnnotationProject",
    "STAGES",
]

#: Stages of model labels (docs/database-concept.md §8.1), in pipeline order.
STAGES = ("detector", "species_list", "passes")


class AnnotationProject(Base):
    """Annotation Project model.

    Attributes
    ----------
    id
        The database id of the annotation project.
    name
        The name of the annotation project.
    description
        The description of the annotation project.
    annotation_instructions
        The instructions for annotators.
    annotation_tasks
        The list of annotation tasks associated with the annotation project.
    created_on
        The date and time the annotation project was created.

    Parameters
    ----------
    name : str
        The name of the annotation project.
    description : str
        The description of the annotation project.
    annotation_instructions : str, optional
        The instructions for annotators.
    """

    __tablename__ = "annotation_project"
    __table_args__ = (
        CheckConstraint(f"default_stage IN ({', '.join(repr(s) for s in STAGES)})", name="default_stage"),
    )

    id: orm.Mapped[int] = orm.mapped_column(primary_key=True, init=False)
    name: orm.Mapped[str] = orm.mapped_column(unique=True)
    description: orm.Mapped[str]
    annotation_instructions: orm.Mapped[str | None] = orm.mapped_column(default=None)
    is_guided_tour: orm.Mapped[bool] = orm.mapped_column(default=False)
    guided_tour_variant: orm.Mapped[str | None] = orm.mapped_column(
        default=None,
        nullable=True,
    )
    guided_tour_owner_user_id: orm.Mapped[Optional[UUID]] = orm.mapped_column(
        ForeignKey("user.id", ondelete="SET NULL"),
        default=None,
        nullable=True,
        index=True,
    )

    tag_scope: orm.Mapped[str] = orm.mapped_column(default="auto")
    """Which tags the project shows: "auto" (group detected from the
    project name), "group", "preset" or "all"."""
    tag_group_id: orm.Mapped[Optional[int]] = orm.mapped_column(
        ForeignKey("tag_group.id", ondelete="SET NULL"),
        default=None,
        nullable=True,
        index=True,
    )
    tag_preset_id: orm.Mapped[Optional[int]] = orm.mapped_column(
        ForeignKey("tag_preset.id", ondelete="SET NULL"),
        default=None,
        nullable=True,
        index=True,
    )
    default_stage: orm.Mapped[str] = orm.mapped_column(String(16), default="passes", server_default="passes")
    """Stage whose model labels the project shows where no human label exists: one of
    :data:`STAGES`. The server default fills it for writers that don't know the column."""

    guided_tour_owner: orm.Mapped[Optional["User"]] = orm.relationship(
        init=False,
        repr=False,
    )

    annotation_tasks: orm.Mapped[list["AnnotationTask"]] = orm.relationship(
        back_populates="annotation_project",
        default_factory=list,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
