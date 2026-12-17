"""Pass bookkeeping tags: written by ecohub's pass analysis, never shown to users (sonari#164)."""

from sqlalchemy import not_

from sonari import models

__all__ = ["INTERNAL_KEYS", "is_internal_tag", "shown_tag_condition"]

#: Tag keys of pass bookkeeping.
INTERNAL_KEYS = ("pass", "pass_state")


def is_internal_tag(key: str, value: str) -> bool:
    """Tell whether a tag is pass bookkeeping only ecohub writes (sonari#164).

    The pass id and the pass state (``tracked``, ``buzz_unassigned``, ...) group boxes
    into passes; users neither see nor change them. Feeding buzz and social call show as
    ``type`` labels.
    """
    return key in INTERNAL_KEYS


def shown_tag_condition():
    """Return the SQL condition on ``tag`` that leaves out pass bookkeeping (sonari#164)."""
    return not_(models.Tag.key.in_(INTERNAL_KEYS))
