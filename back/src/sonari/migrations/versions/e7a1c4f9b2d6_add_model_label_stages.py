"""Add model label stages, revisions and box indexes (sonari#150).

Schema of docs/database-concept.md §8.2. Only adds: every new column is nullable or has a
constant default, nothing is backfilled, and today's ecohub writer (sonari 2026.11.3)
writes and re-imports as before.

- ``postprocess_revision``: one row per write of model labels by ecohub into a run.
- ``sound_event_annotation``: ``detector_user_id``, ``detector_run_id`` and
  ``detector_box_index``, and a partial unique index over the live events with a box index.
- ``sound_event_annotation_tag``: ``source_class``, ``confidence`` and
  ``postprocess_revision_id``. The unique constraint ``(sound_event_annotation_id, tag_id,
  created_by_id)`` becomes a unique index that adds ``source_class``, so a model can attach
  the same tag once per stage.
- ``annotation_project.default_stage`` (default ``passes``) and ``user.species_display``
  (default ``scientific``).

NULLs count as one value in both new unique indexes (COALESCE). NULLS NOT DISTINCT would
need PostgreSQL 15. Under the old constraint, links without an author (``created_by_id``
NULL) could repeat; those duplicates are deleted first, keeping the oldest.

On PostgreSQL nothing holds a long lock:
- Every statement runs in its own transaction, and every one is idempotent, so a migration
  interrupted halfway can run again.
- Columns are nullable or have a constant default, so no table is rewritten.
- Foreign keys and CHECK constraints are added NOT VALID and validated in a separate
  statement, which doesn't block writes.
- Indexes on existing tables are built CONCURRENTLY. An invalid index left by an
  interrupted build is dropped first.
- The old constraint is dropped last, after the new index exists.

On SQLite the tag link table is rebuilt once to drop the old constraint. Its new columns
get no foreign key or CHECK there, nor do the other tables' new columns: SQLite can't add
them without rebuilding the table, and doesn't enforce foreign keys by default.

Revision ID: e7a1c4f9b2d6
Revises: b3c4d5e6f7a8
Create Date: 2026-12-14

"""

from typing import Sequence, Union

import fastapi_users_db_sqlalchemy.generics
import sqlalchemy as sa
from alembic import op

revision: str = "e7a1c4f9b2d6"
down_revision: Union[str, None] = "b3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Value lists as of this migration; the models keep the current ones.
_TRIGGERS = ("analyze", "user", "import", "bundle")
_SOURCE_CLASSES = ("detector", "species_list", "passes", "human", "rejected")
_STAGES = ("detector", "species_list", "passes")
_SPECIES_DISPLAYS = ("code", "scientific", "de", "en")

_OLD_UNIQUE = "uq_sound_event_annotation_tag_sound_event_annotation_id"
_TAG_INDEX = "uq_sound_event_annotation_tag_stage"
_TAG_INDEX_COLUMNS = (
    "sound_event_annotation_id, tag_id, "
    "COALESCE(created_by_id, '00000000-0000-0000-0000-000000000000'), COALESCE(source_class, '')"
)
_BOX_INDEX = "uq_sound_event_annotation_box"
_BOX_INDEX_COLUMNS = "annotation_task_id, detector_user_id, detector_box_index"
_LIVE_BOX = "superseded_on IS NULL AND detector_box_index IS NOT NULL"
_REVISION_INDEX = "uq_postprocess_revision"
_REVISION_INDEX_COLUMNS = "ecohub_run_id, COALESCE(ecohub_revision_id, -1)"

# Links without an author that the new unique index would reject: all but the oldest of
# each (event, tag). source_class is NULL on every link when this runs.
_DELETE_DUPLICATE_LINKS = """
DELETE FROM sound_event_annotation_tag
WHERE created_by_id IS NULL
  AND id NOT IN (
    SELECT MIN(id) FROM sound_event_annotation_tag
    WHERE created_by_id IS NULL
    GROUP BY sound_event_annotation_id, tag_id
  )
"""


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _checks() -> list[tuple[str, str, str]]:
    """(table, constraint name, condition) of the CHECK constraints."""
    return [
        ("postprocess_revision", "ck_postprocess_revision_trigger", f"trigger IN ({_in(_TRIGGERS)})"),
        (
            "sound_event_annotation_tag",
            "ck_sound_event_annotation_tag_source_class",
            f"source_class IN ({_in(_SOURCE_CLASSES)})",
        ),
        ("annotation_project", "ck_annotation_project_default_stage", f"default_stage IN ({_in(_STAGES)})"),
        ("user", "ck_user_species_display", f"species_display IN ({_in(_SPECIES_DISPLAYS)})"),
    ]


def _foreign_keys() -> list[tuple[str, str, str, str]]:
    """(table, constraint name, column, referenced table) of the new foreign keys."""
    return [
        ("sound_event_annotation", "fk_sound_event_annotation_detector_user_id_user", "detector_user_id", "user"),
        (
            "sound_event_annotation_tag",
            "fk_sound_event_annotation_tag_postprocess_revision_id_postprocess_revision",
            "postprocess_revision_id",
            "postprocess_revision",
        ),
    ]


def _is_postgresql() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    if _is_postgresql():
        _upgrade_postgresql()
    else:
        _upgrade_sqlite()


def _add_constraint_once(name: str, statement: str) -> str:
    return (
        "DO $$ BEGIN "
        f"IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{name}') THEN {statement}; "
        "END IF; END $$"
    )


def _drop_unusable_index(name: str) -> str:
    """Drop an index that IF NOT EXISTS would keep although an interrupted build left it invalid."""
    return (
        "DO $$ BEGIN "
        "IF EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
        f"WHERE c.relname = '{name}' AND NOT i.indisvalid) "
        f"THEN DROP INDEX {name}; END IF; END $$"
    )


def _upgrade_postgresql() -> None:
    statements = [
        """
        CREATE TABLE IF NOT EXISTS postprocess_revision (
          id                 serial PRIMARY KEY,
          ecohub_run_id      integer NOT NULL,
          ecohub_revision_id integer,
          trigger            varchar(16) NOT NULL,
          detail             varchar,
          created_on         timestamptz NOT NULL
        )
        """,
        f"CREATE UNIQUE INDEX IF NOT EXISTS {_REVISION_INDEX} ON postprocess_revision ({_REVISION_INDEX_COLUMNS})",
        "ALTER TABLE sound_event_annotation "
        "ADD COLUMN IF NOT EXISTS detector_user_id uuid, "
        "ADD COLUMN IF NOT EXISTS detector_run_id integer, "
        "ADD COLUMN IF NOT EXISTS detector_box_index integer",
        "ALTER TABLE sound_event_annotation_tag "
        "ADD COLUMN IF NOT EXISTS source_class varchar(16), "
        "ADD COLUMN IF NOT EXISTS confidence double precision, "
        "ADD COLUMN IF NOT EXISTS postprocess_revision_id integer",
        "ALTER TABLE annotation_project ADD COLUMN IF NOT EXISTS default_stage varchar(16) NOT NULL DEFAULT 'passes'",
        "ALTER TABLE \"user\" ADD COLUMN IF NOT EXISTS species_display varchar(16) NOT NULL DEFAULT 'scientific'",
    ]
    for table, name, condition in _checks():
        statements.append(
            _add_constraint_once(name, f'ALTER TABLE "{table}" ADD CONSTRAINT {name} CHECK ({condition}) NOT VALID')
        )
    for table, name, column, referenced in _foreign_keys():
        statements.append(
            _add_constraint_once(
                name,
                f'ALTER TABLE "{table}" ADD CONSTRAINT {name} FOREIGN KEY ({column}) '
                f'REFERENCES "{referenced}" (id) NOT VALID',
            )
        )
    # VALIDATE takes a lock that doesn't block reads or writes.
    for table, name, *_ in _checks() + _foreign_keys():
        statements.append(f'ALTER TABLE "{table}" VALIDATE CONSTRAINT {name}')
    statements += [
        _drop_unusable_index(_BOX_INDEX),
        f"CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS {_BOX_INDEX} "
        f"ON sound_event_annotation ({_BOX_INDEX_COLUMNS}) WHERE {_LIVE_BOX}",
        _DELETE_DUPLICATE_LINKS,
        _drop_unusable_index(_TAG_INDEX),
        f"CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS {_TAG_INDEX} "
        f"ON sound_event_annotation_tag ({_TAG_INDEX_COLUMNS})",
        f"ALTER TABLE sound_event_annotation_tag DROP CONSTRAINT IF EXISTS {_OLD_UNIQUE}",
    ]
    # CREATE INDEX CONCURRENTLY can't run inside a transaction; the other statements then
    # each take their lock only briefly.
    with op.get_context().autocommit_block():
        for statement in statements:
            op.execute(statement)


def _upgrade_sqlite() -> None:
    guid = fastapi_users_db_sqlalchemy.generics.GUID
    op.create_table(
        "postprocess_revision",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ecohub_run_id", sa.Integer(), nullable=False),
        sa.Column("ecohub_revision_id", sa.Integer(), nullable=True),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column("detail", sa.String(), nullable=True),
        sa.Column("created_on", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_postprocess_revision"),
        sa.CheckConstraint(_checks()[0][2], name="ck_postprocess_revision_trigger"),
    )
    op.execute(f"CREATE UNIQUE INDEX {_REVISION_INDEX} ON postprocess_revision ({_REVISION_INDEX_COLUMNS})")

    op.add_column("sound_event_annotation", sa.Column("detector_user_id", guid(), nullable=True))
    op.add_column("sound_event_annotation", sa.Column("detector_run_id", sa.Integer(), nullable=True))
    op.add_column("sound_event_annotation", sa.Column("detector_box_index", sa.Integer(), nullable=True))
    op.execute(f"CREATE UNIQUE INDEX {_BOX_INDEX} ON sound_event_annotation ({_BOX_INDEX_COLUMNS}) WHERE {_LIVE_BOX}")

    op.add_column(
        "annotation_project",
        sa.Column("default_stage", sa.String(length=16), nullable=False, server_default="passes"),
    )
    op.add_column(
        "user",
        sa.Column("species_display", sa.String(length=16), nullable=False, server_default="scientific"),
    )

    op.execute(_DELETE_DUPLICATE_LINKS)
    with op.batch_alter_table("sound_event_annotation_tag", recreate="always") as batch:
        batch.add_column(sa.Column("source_class", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        batch.add_column(sa.Column("postprocess_revision_id", sa.Integer(), nullable=True))
        batch.drop_constraint(_OLD_UNIQUE, type_="unique")
    op.execute(f"CREATE UNIQUE INDEX {_TAG_INDEX} ON sound_event_annotation_tag ({_TAG_INDEX_COLUMNS})")


def downgrade() -> None:
    """Restore the old unique constraint and drop the new columns and table.

    Model links that differ only in source_class collide under the old constraint; all but
    the oldest of each are deleted first.
    """
    op.execute(
        "DELETE FROM sound_event_annotation_tag WHERE id NOT IN ("
        "SELECT MIN(id) FROM sound_event_annotation_tag "
        "GROUP BY sound_event_annotation_id, tag_id, created_by_id)"
    )
    if _is_postgresql():
        op.execute(f"DROP INDEX IF EXISTS {_TAG_INDEX}")
        op.create_unique_constraint(
            _OLD_UNIQUE, "sound_event_annotation_tag", ["sound_event_annotation_id", "tag_id", "created_by_id"]
        )
        op.execute(f"DROP INDEX IF EXISTS {_BOX_INDEX}")
        for table, name, *_ in _checks()[1:] + _foreign_keys():
            op.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT IF EXISTS {name}')
        op.drop_column("sound_event_annotation_tag", "postprocess_revision_id")
        op.drop_column("sound_event_annotation_tag", "confidence")
        op.drop_column("sound_event_annotation_tag", "source_class")
    else:
        op.execute(f"DROP INDEX IF EXISTS {_TAG_INDEX}")
        op.execute(f"DROP INDEX IF EXISTS {_BOX_INDEX}")
        with op.batch_alter_table("sound_event_annotation_tag", recreate="always") as batch:
            batch.drop_column("postprocess_revision_id")
            batch.drop_column("confidence")
            batch.drop_column("source_class")
            batch.create_unique_constraint(_OLD_UNIQUE, ["sound_event_annotation_id", "tag_id", "created_by_id"])
    with op.batch_alter_table("user") as batch:
        batch.drop_column("species_display")
    with op.batch_alter_table("annotation_project") as batch:
        batch.drop_column("default_stage")
    with op.batch_alter_table("sound_event_annotation", table_kwargs={"sqlite_autoincrement": True}) as batch:
        batch.drop_column("detector_box_index")
        batch.drop_column("detector_run_id")
        batch.drop_column("detector_user_id")
    op.drop_table("postprocess_revision")
