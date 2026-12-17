"""Add annotation_task.stage: the model stage a task shows.

A task shows the labels of its own stage once someone resets it to the Detector or the
Species list step of its history; NULL shows the project's default stage. Adds a
nullable column, so it is instant on PostgreSQL; the check constraint is added
NOT VALID (no existing row has a value).

Revision ID: c3f7a9e2b6d1
Revises: b5c8e1f4a2d7
Create Date: 2026-12-17
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3f7a9e2b6d1"
down_revision: Union[str, None] = "b5c8e1f4a2d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CHECK = "ck_annotation_task_stage"
_CONDITION = "stage IN ('detector', 'species_list', 'passes')"


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE annotation_task ADD COLUMN IF NOT EXISTS stage varchar(16)")
        op.execute(f"ALTER TABLE annotation_task ADD CONSTRAINT {_CHECK} CHECK ({_CONDITION}) NOT VALID")
        return
    op.add_column("annotation_task", sa.Column("stage", sa.String(length=16), nullable=True))


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"ALTER TABLE annotation_task DROP CONSTRAINT IF EXISTS {_CHECK}")
        op.execute("ALTER TABLE annotation_task DROP COLUMN IF EXISTS stage")
        return
    with op.batch_alter_table("annotation_task") as batch:
        batch.drop_column("stage")
