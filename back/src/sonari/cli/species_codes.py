r"""List bat species tags, or convert them to taxonomy codes (sonari#156).

    sonari-species-codes            # inventory only: what would change, what is unmatched
    sonari-species-codes --apply    # convert, then print the same report

Migration ``f3c9a2d7e1b4`` converts once on upgrade. Run ``--apply`` again after
every ecohub host writes codes: an older host may have written names in between.
Running it twice changes nothing. Running servers cache tags for up to five
minutes, so restart them after a run that merged tags.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sonari.services.species_codes import convert_species_tags
from sonari.system.database import create_async_db_engine, get_database_url
from sonari.system.settings import Settings, get_settings

__all__ = ["main", "parse_args", "run"]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="sonari-species-codes",
        description="List bat species tags, or convert them to taxonomy codes.",
    )
    p.add_argument(
        "--apply",
        action="store_true",
        help="Convert the tags. Without it, nothing is written.",
    )
    return p.parse_args(argv)


async def run(settings: Settings, args: argparse.Namespace) -> int:
    engine = create_async_db_engine(get_database_url(settings))
    try:
        async with engine.connect() as conn:
            report = await conn.run_sync(lambda sync_conn: convert_species_tags(sync_conn, dry_run=not args.apply))
            if args.apply:
                await conn.commit()
            else:
                await conn.rollback()
    finally:
        await engine.dispose()
    sys.stdout.write(report.format() + "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run(get_settings(), parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
