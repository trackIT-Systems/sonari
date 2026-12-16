"""Secrets the server generates once and shares between its workers."""

import sqlalchemy.orm as orm

from sonari.models.base import Base

__all__ = ["AppSecret"]


class AppSecret(Base):
    """A named secret, e.g. the key that signs audio stream URLs (sonari#148)."""

    __tablename__ = "app_secret"

    name: orm.Mapped[str] = orm.mapped_column(primary_key=True)
    value: orm.Mapped[str] = orm.mapped_column(nullable=False)
