"""Model for sonari user.

Most interactions with the database are done through the User class.
When creating annotations, notes, etc. the user is automatically
associated with the object, to help track who did what. This allows for
a more collaborative environment, where users can see others
contributions and comment on them, and understand any potential
conflicts or biases in the annotations.

Sonari stores minimal information about users. The only required
information is a username, which is used to identify the user.
Additional information can be added, such as a full name, email, and
affiliation. This information is not required.

Authentication is handled via OIDC, so users are created
automatically when they first authenticate.
"""

from typing import TYPE_CHECKING, Optional
from uuid import UUID, uuid4

import sqlalchemy.orm as orm
from sqlalchemy import CheckConstraint, String

from sonari.models.base import Base

__all__ = [
    "User",
    "SPECIES_DISPLAYS",
]

#: How species tags are shown to a user (sonari#156): code, scientific, German or English name.
SPECIES_DISPLAYS = ("code", "scientific", "de", "en")


class User(Base):
    """Model for a user.

    Attributes
    ----------
    id
        The unique identifier for the user.
    email
        The email address of the user.
    hashed_password
        The hashed password of the user (unused with OIDC authentication).
    username
        The username of the user.
    name
        The full name of the user.
    is_active
        Whether the user is active. Inactive users cannot log in.
    is_superuser
        Whether the user is a superuser. Superusers have all permissions.
    is_verified
        Whether the user is verified.

    Notes
    -----
    Users are automatically created when they first authenticate via OIDC.
    The hashed_password field is maintained for database compatibility but is not used.

    """

    __tablename__ = "user"
    __table_args__ = (
        CheckConstraint(f"species_display IN ({', '.join(repr(d) for d in SPECIES_DISPLAYS)})", name="species_display"),
    )

    email: orm.Mapped[str] = orm.mapped_column(
        String(length=320),
        unique=True,
        index=True,
    )
    hashed_password: orm.Mapped[str] = orm.mapped_column(String(length=1024))
    username: orm.Mapped[str] = orm.mapped_column(unique=True)
    id: orm.Mapped[UUID] = orm.mapped_column(primary_key=True, default_factory=uuid4, kw_only=False)
    name: orm.Mapped[Optional[str]] = orm.mapped_column(default=None)
    is_active: orm.Mapped[bool] = orm.mapped_column(default=True)
    is_superuser: orm.Mapped[bool] = orm.mapped_column(default=False)
    is_verified: orm.Mapped[bool] = orm.mapped_column(default=False)
    species_display: orm.Mapped[str] = orm.mapped_column(String(16), default="scientific", server_default="scientific")
    """How species tags are shown to this user: one of :data:`SPECIES_DISPLAYS`."""

    # Back references

    if TYPE_CHECKING:
        from sonari.models.app_token import AppToken
        from sonari.models.note import Note
        from sonari.models.recording import Recording, RecordingOwner
        from sonari.models.sound_event_annotation import (
            SoundEventAnnotationTag,
        )

    notes: orm.Mapped[list["Note"]] = orm.relationship(
        back_populates="created_by",
        default_factory=list,
        repr=False,
        init=False,
    )
    sound_event_annotation_tags: orm.Mapped[list["SoundEventAnnotationTag"]] = orm.relationship(
        back_populates="created_by",
        default_factory=list,
        repr=False,
        init=False,
    )
    recordings: orm.Mapped[list["Recording"]] = orm.relationship(
        back_populates="owners",
        secondary="recording_owner",
        viewonly=True,
        default_factory=list,
        repr=False,
        init=False,
    )
    recording_owner: orm.Mapped[list["RecordingOwner"]] = orm.relationship(
        back_populates="user",
        default_factory=list,
        repr=False,
        init=False,
    )
    app_tokens: orm.Mapped[list["AppToken"]] = orm.relationship(
        "AppToken",
        back_populates="user",
        default_factory=list,
        repr=False,
        init=False,
    )
