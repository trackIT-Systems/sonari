"""Add the app_secret table (sonari#148).

Holds secrets the server generates once and shares between its workers, such as the key
that signs audio stream URLs. Only adds a table.

Revision ID: b5c8e1f4a2d7
Revises: a1d4e8c2f6b9
Create Date: 2026-12-16
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b5c8e1f4a2d7"
down_revision: Union[str, None] = "a1d4e8c2f6b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "app_secret",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("value", sa.String(), nullable=False),
        sa.Column("created_on", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("name", name="pk_app_secret"),
    )


def downgrade() -> None:
    op.drop_table("app_secret")
