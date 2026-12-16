"""Remove the GUANO backfill: its versions and its status table (sonari#158).

The GUANO backfill stored detector predictions from the GUANO files as versions with
``version_reason = 'guano'``. The history panel and the correction stats now read real
edits only, and the corrections export reads GUANO files directly when asked to.

- Deletes the ``guano`` versions with their tag links and features, in batches by id.
- Drops the ``prediction_backfill`` table.

Forward only: the downgrade recreates an empty ``prediction_backfill`` table but not the
deleted versions. They can be rebuilt from the GUANO files at any time.

On PostgreSQL each batch commits on its own, so no long transaction holds locks; an
interrupted run can start again.

Revision ID: a1d4e8c2f6b9
Revises: f3c9a2d7e1b4
Create Date: 2026-12-16
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1d4e8c2f6b9"
down_revision: Union[str, None] = "f3c9a2d7e1b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_BATCH = 5000

_SELECT_BATCH = sa.text(
    "SELECT id FROM sound_event_annotation WHERE version_reason = 'guano' AND superseded_on IS NOT NULL ORDER BY id LIMIT :limit"
)
_DELETES = (
    "DELETE FROM sound_event_annotation_tag WHERE sound_event_annotation_id IN ({ids})",
    "DELETE FROM sound_event_annotation_feature WHERE sound_event_annotation_id IN ({ids})",
    "DELETE FROM sound_event_annotation WHERE id IN ({ids}) AND superseded_on IS NOT NULL",
)


def _delete_guano_versions(bind) -> int:
    deleted = 0
    while True:
        ids = [row[0] for row in bind.execute(_SELECT_BATCH, {"limit": _BATCH})]
        if not ids:
            return deleted
        params = {f"id{i}": value for i, value in enumerate(ids)}
        placeholders = ", ".join(f":id{i}" for i in range(len(ids)))
        for statement in _DELETES:
            bind.execute(sa.text(statement.format(ids=placeholders)), params)
        deleted += len(ids)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Each statement commits on its own. A batch cut off halfway is picked up again by
        # the next run: its version rows are still there.
        with op.get_context().autocommit_block():
            _delete_guano_versions(bind)
    else:
        _delete_guano_versions(bind)
    op.drop_table("prediction_backfill")


def downgrade() -> None:
    op.create_table(
        "prediction_backfill",
        sa.Column("annotation_project_id", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("started_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_on", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_tasks", sa.Integer(), nullable=False),
        sa.Column("recordings", sa.Integer(), nullable=False),
        sa.Column("recordings_with_source", sa.Integer(), nullable=False),
        sa.Column("match_rate", sa.Float(), nullable=True),
        sa.Column("originals_created", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(), nullable=True),
        sa.Column("created_on", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["annotation_project_id"],
            ["annotation_project.id"],
            name="fk_prediction_backfill_annotation_project_id_annotation_project",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("annotation_project_id", name="pk_prediction_backfill"),
    )
