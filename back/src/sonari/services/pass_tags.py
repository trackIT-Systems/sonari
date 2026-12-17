"""Pass bookkeeping tags: written by ecohub's pass analysis, never shown to users (sonari#164)."""

from sqlalchemy import and_, not_, or_

from sonari import models

__all__ = ["is_internal_tag", "shown_tag_condition"]


def is_internal_tag(key: str, value: str) -> bool:
    """Tell whether a tag is pass bookkeeping only ecohub writes (sonari#164).

    The pass id and the state of a tracked call group boxes into passes; users neither
    see nor change them. Feeding buzz and social call states are ordinary labels.
    """
    return key == "pass" or (key == "pass_state" and value == "tracked")


def shown_tag_condition():
    """Return the SQL condition on ``tag`` that leaves out pass bookkeeping (sonari#164)."""
    return not_(or_(models.Tag.key == "pass", and_(models.Tag.key == "pass_state", models.Tag.value == "tracked")))
