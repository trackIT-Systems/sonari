"""Revisions of model labels written by ecohub (docs/database-concept.md §8.2)."""

from typing import Optional

import sqlalchemy
import sqlalchemy.orm as orm
from sqlalchemy import CheckConstraint, Index, String

from sonari.models.base import Base

__all__ = [
    "PostprocessRevision",
    "REVISION_TRIGGERS",
]

#: What made ecohub write a revision. ``analyze`` is the run's first write, only with
#: ``ecohub_revision_id`` NULL; the others are the trigger of ecohub's revision.
REVISION_TRIGGERS = ("analyze", "user", "import", "bundle")


class PostprocessRevision(Base):
    """One write of model labels by ecohub into a run.

    A first write (``analyze``) uses the run's species list before any revision; a re-apply
    after a species list change or a patch bundle uses an ecohub revision. Tag links name
    the revision that wrote them (``SoundEventAnnotationTag.postprocess_revision_id``).

    ``ecohub_run_id`` and ``ecohub_revision_id`` are ids in ecohub's database, so they have
    no foreign key. This assumes one ecohub host writes into each Sonari database.
    """

    __tablename__ = "postprocess_revision"
    __table_args__ = (
        # One row per run and revision; a NULL revision counts as one value. COALESCE
        # instead of NULLS NOT DISTINCT, which needs PostgreSQL 15.
        Index(
            "uq_postprocess_revision",
            "ecohub_run_id",
            sqlalchemy.text("COALESCE(ecohub_revision_id, -1)"),
            unique=True,
        ),
        CheckConstraint(f"trigger IN ({', '.join(repr(t) for t in REVISION_TRIGGERS)})", name="trigger"),
    )

    id: orm.Mapped[int] = orm.mapped_column(primary_key=True, init=False)
    ecohub_run_id: orm.Mapped[int] = orm.mapped_column(nullable=False)
    """ecohub ``ProcessorRun.id``."""
    ecohub_revision_id: orm.Mapped[Optional[int]] = orm.mapped_column()
    """ecohub ``PostprocessRevision.id`` whose species list the write used; NULL: the run's
    list before any revision."""
    trigger: orm.Mapped[str] = orm.mapped_column(String(16), nullable=False)
    """One of :data:`REVISION_TRIGGERS`: the revision's trigger, ``analyze`` only with
    ``ecohub_revision_id`` NULL."""
    detail: orm.Mapped[Optional[str]] = orm.mapped_column(default=None)
    """E.g. the bundle version, or who changed the species list."""
