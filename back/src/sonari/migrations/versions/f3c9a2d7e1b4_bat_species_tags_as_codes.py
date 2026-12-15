"""Store bat species tags as taxonomy codes.

Revision ID: f3c9a2d7e1b4
Revises: e7a1c4f9b2d6
Create Date: 2026-12-15

sonari#156. Adds ``species.code`` and ``species.name_en`` (filled by the catalog
sync on startup), then converts every bat ``species:`` tag to its code with
:func:`sonari.services.species_codes.convert_species_tags` and logs the report.
Values that name no bat stay as they are and are listed in the report.

Run ``sonari-species-codes`` after every ecohub host writes codes: it repeats the
conversion for names an older host wrote in between.

The downgrade drops the columns but keeps the codes: a code is still a valid tag
value, and the names it replaced are aliases of the catalog.
"""

import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from sonari.services.species_codes import convert_species_tags

revision: str = "f3c9a2d7e1b4"
down_revision: Union[str, None] = "e7a1c4f9b2d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

logger = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    op.add_column("species", sa.Column("code", sa.String(), nullable=True))
    op.add_column("species", sa.Column("name_en", sa.String(), nullable=False, server_default=""))
    op.create_index(op.f("ix_species_code"), "species", ["code"], unique=True)

    report = convert_species_tags(op.get_bind())
    for line in report.format().splitlines():
        logger.info(line)
    if report.unmatched:
        logger.warning(
            "%d species tag values name no bat of the catalog and were kept: %s",
            len(report.unmatched),
            ", ".join(use.value for use in report.unmatched),
        )


def downgrade() -> None:
    op.drop_index(op.f("ix_species_code"), table_name="species")
    with op.batch_alter_table("species") as batch:
        batch.drop_column("name_en")
        batch.drop_column("code")
