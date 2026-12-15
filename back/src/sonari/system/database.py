"""Function to initialize the database."""

import asyncio
import datetime
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from enum import Enum
from typing import AsyncGenerator

from alembic import script
from alembic.command import upgrade
from alembic.config import Config
from alembic.runtime import migration
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from sonari import models
from sonari.system.settings import Settings

logger = logging.getLogger("sonari.database")

_sqlite3_datetime_adapters_registered = False


def _register_sqlite3_datetime_adapters() -> None:
    """Register ISO datetime adapters for sqlite3 (Python 3.12+ deprecates the defaults).

    SQLAlchemy passes Python datetime values into sqlite3; without explicit adapters, each
    execute emits DeprecationWarning. See: https://docs.python.org/3/library/sqlite3.html#sqlite3.register_adapter
    """
    global _sqlite3_datetime_adapters_registered
    if _sqlite3_datetime_adapters_registered:
        return
    sqlite3.register_adapter(datetime.date, datetime.date.isoformat)  # type: ignore[arg-type]
    sqlite3.register_adapter(datetime.datetime, datetime.datetime.isoformat)  # type: ignore[arg-type]
    _sqlite3_datetime_adapters_registered = True


# Global engine and sessionmaker instances (singleton pattern)
_async_engine: AsyncEngine | None = None
_async_sessionmaker: async_sessionmaker[AsyncSession] | None = None
_engine_url: str | None = None  # Track URL to detect mismatches

__all__ = [
    "create_async_db_engine",
    "create_or_update_db",
    "create_async_db_engine",
    "create_sync_db_engine",
    "get_database_url",
    "get_db_state",
    "init_database",
    "get_async_session",
    "get_or_create_async_engine",
    "dispose_async_engine",
    "models",
    "run_migrations",
    "validate_database_url",
]


class DatabaseState(int, Enum):
    """The state of the database."""

    OK = 0
    NEEDS_MIGRATION = 1
    NEEDS_CREATION = 2
    CANNOT_CONNECT = 3
    UNKNOWN = 4


def validate_database_url(database_url: URL, is_async: bool = False) -> URL:
    """Validate the database url.

    Parameters
    ----------
    database_url : str
        The url to the database. Defaults to `sqlite://`. See
        https://docs.sqlalchemy.org/en/14/core/engines.html#database-urls for
        more information on the format.
    async : bool
        Whether the database should be accessed asynchronously. Defaults to
        `False`.

    Returns
    -------
    str
        The validated database url.
    """
    backend = database_url.get_backend_name()
    if backend == "sqlite":
        if is_async:
            return database_url.set(drivername="sqlite+aiosqlite")
        return database_url.set(drivername="sqlite")

    if backend == "postgresql":
        if is_async:
            return database_url.set(drivername="postgresql+asyncpg")
        return database_url.set(drivername="postgresql+psycopg2")

    return database_url


def get_database_url(
    settings: Settings,
    is_async: bool = True,
) -> URL:
    """Get the database url.

    Parameters
    ----------
    settings : Settings
        The settings for the application.
    async : bool
        Whether the database should be accessed asynchronously. Defaults to
        `False`.

    Returns
    -------
    URL
        The database url.
    """
    if settings.dev:
        return make_url("sqlite+aiosqlite:///sonari.db" if is_async else "sqlite:///sonari.db")

    if settings.db_url:
        return make_url(settings.db_url)

    url = URL.create(
        drivername=settings.db_dialect,
        username=settings.db_username,
        password=settings.db_password,
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )

    return validate_database_url(url, is_async=is_async)


def _postgres_time_limits() -> dict[str, str]:
    """Time limits Postgres enforces on sonari's own connections (0 turns one off).

    A query nobody waits for any more (the user changed the filter or closed the
    page) otherwise runs to its end, and such queries pile up until the workers
    and the database are saturated. Migrations and ecohub use engines of their own.
    """
    statement = int(os.environ.get("SONARI_DB_STATEMENT_TIMEOUT", "120"))
    idle_in_transaction = int(os.environ.get("SONARI_DB_IDLE_IN_TRANSACTION_TIMEOUT", "300"))
    return {
        "statement_timeout": f"{statement}s",
        "idle_in_transaction_session_timeout": f"{idle_in_transaction}s",
    }


#: Planner settings for sonari's own connections. JIT compiles a query when its estimated
#: cost is high, which the per-task and per-link subqueries of the tag filters and of label
#: resolution (sonari#151) make it even for small projects: compiling took 250 ms of a
#: 300 ms tag filter that ran 45 ms without it. Sonari's queries are short; none gains
#: from JIT.
_POSTGRES_PLANNER = {"jit": "off"}


def create_async_db_engine(database_url: str | URL) -> AsyncEngine:
    """Create the database engine.

    Parameters
    ----------
    database_url : str
        The url to the database. Defaults to `sqlite+aiosqlite://`. See
        https://docs.sqlalchemy.org/en/14/core/engines.html#database-urls for
        more information on the format.

    Notes
    -----
    If using sqlite, you need to install the `aiosqlite` package and
    include `+aiosqlite` in the url to support asynchronous operations.

    Returns
    -------
    AsyncEngine
        The database engine.
    """
    if not isinstance(database_url, URL):
        database_url = make_url(database_url)
    database_url = validate_database_url(database_url, is_async=True)

    backend = database_url.get_backend_name()
    if backend == "sqlite":
        _register_sqlite3_datetime_adapters()
        return create_async_engine(
            database_url,
            poolclass=NullPool,  # aiosqlite doesn't support connection pooling
            connect_args={
                "check_same_thread": False,
                "timeout": 30,
            },
        )

    if backend == "postgresql":
        # Per process: every uvicorn worker (and every ecohub process writing to Sonari)
        # has its own pool, and their sum must stay below the server's max_connections.
        # Read from the environment because settings.json would pin the first value.
        return create_async_engine(
            database_url,
            pool_size=int(os.environ.get("SONARI_DB_POOL_SIZE", "5")),
            max_overflow=int(os.environ.get("SONARI_DB_MAX_OVERFLOW", "10")),
            pool_timeout=5,
            pool_recycle=1800,
            pool_pre_ping=True,
            connect_args={"server_settings": {**_postgres_time_limits(), **_POSTGRES_PLANNER}},
        )

    raise ValueError(f"Unsupported database backend: {backend}. Supported backends are: sqlite, postgresql")


def create_sync_db_engine(database_url: str | URL) -> Engine:
    """Create the database engine.

    Parameters
    ----------
    database_url : str
        The url to the database. Defaults to `sqlite://`. See
        https://docs.sqlalchemy.org/en/14/core/engines.html#database-urls for
        more information on the format.

    Returns
    -------
    Engine
        The database engine.
    """
    if not isinstance(database_url, URL):
        database_url = make_url(database_url)
    database_url = validate_database_url(database_url, is_async=False)
    if database_url.get_backend_name() == "sqlite":
        _register_sqlite3_datetime_adapters()
    return create_engine(database_url)


def get_or_create_async_engine(database_url: str | URL) -> AsyncEngine:
    """Get or create a singleton async database engine.

    This function ensures only one engine instance exists per database URL,
    preventing connection leaks and file descriptor exhaustion.
    """
    global _async_engine, _async_sessionmaker, _engine_url

    if not isinstance(database_url, URL):
        database_url = make_url(database_url)
    url_str = database_url.render_as_string(hide_password=True)

    if _async_engine is not None:
        if _engine_url != url_str:
            logger.warning(f"Engine already exists for {_engine_url}, ignoring request for {url_str}")
        return _async_engine

    _async_engine = create_async_db_engine(database_url)
    _async_sessionmaker = async_sessionmaker(_async_engine, expire_on_commit=False)
    _engine_url = url_str
    return _async_engine


async def dispose_async_engine() -> None:
    """Dispose of the global async engine and reset it."""
    global _async_engine, _async_sessionmaker, _engine_url

    if _async_engine is not None:
        logger.info("Disposing async database engine")
        await _async_engine.dispose()
        _async_engine = None
        _async_sessionmaker = None
        _engine_url = None


def create_alembic_config(db_url: str | URL, is_async: bool = True) -> Config:
    """Create the Alembic configurations."""
    if not isinstance(db_url, URL):
        db_url = make_url(db_url)
    db_url = validate_database_url(db_url, is_async=is_async)

    cfg = Config()
    cfg.set_main_option("script_location", "sonari:migrations")
    cfg.set_main_option("sqlalchemy.url", db_url.render_as_string())

    # NOTE: Pass the database url to the config so that we can use it in the
    # migrations scripts.
    cfg.attributes["db_url"] = db_url
    cfg.attributes["should_run_async"] = is_async
    return cfg


def get_current_revisions(conn: Connection) -> set:
    """Check the database state."""
    context = migration.MigrationContext.configure(conn)
    return set(context.get_current_heads())


def get_db_state(conn: Connection, cfg: Config) -> DatabaseState:
    """Get the state of the database.

    Parameters
    ----------
    cfg
        The Alembic configuration.
    conn
        The database connection.

    Returns
    -------
    DatabaseState
        The state of the database.
    """
    directory = script.ScriptDirectory.from_config(cfg)
    head_rev = set(directory.get_heads())
    current_rev = get_current_revisions(conn)

    if not current_rev:
        return DatabaseState.NEEDS_CREATION

    if current_rev != head_rev:
        return DatabaseState.NEEDS_MIGRATION

    return DatabaseState.OK


def run_migrations(cfg: Config) -> None:
    """Run the database migrations."""
    upgrade(cfg, "head")


def create_or_update_db(conn: Connection, cfg: Config) -> None:
    """Run Alembic upgrades until head (empty DB runs the full chain)."""
    state = get_db_state(conn, cfg)

    if state == DatabaseState.OK:
        return

    if state == DatabaseState.UNKNOWN:
        raise RuntimeError("Unknown database state.")

    run_migrations(cfg)


@asynccontextmanager
async def get_async_session(
    engine: AsyncEngine | None = None,
) -> AsyncGenerator[AsyncSession, None]:
    """Get a session to the database asynchronously."""
    global _async_sessionmaker

    if engine is None and _async_sessionmaker is not None:
        # Use the singleton sessionmaker
        async with _async_sessionmaker() as session:
            yield session
    else:
        # Fallback for explicit engine (e.g., init_database)
        session_maker = async_sessionmaker(engine, expire_on_commit=False)
        async with session_maker() as session:
            yield session


#: Postgres advisory lock held by the one worker that migrates (any constant works).
MIGRATION_LOCK_ID = 7_310_524


async def _acquire_migration_lock(conn: AsyncConnection) -> None:
    """Wait until this connection holds the migration lock, ending each transaction.

    Polls with short statements instead of blocking in pg_advisory_lock: a
    CREATE INDEX CONCURRENTLY run by the migrating worker waits for every
    older statement, so a blocked one would never let it finish.
    """
    lock = text("select pg_try_advisory_lock(:id)")
    while True:
        acquired = (await conn.execute(lock, {"id": MIGRATION_LOCK_ID})).scalar()
        await conn.commit()
        if acquired:
            return
        await asyncio.sleep(1)


async def init_database(settings: Settings) -> None:
    """Create the database and tables on startup.

    Each worker runs this; on Postgres an advisory lock lets one migrate while
    the others wait, then they find the database up to date. No transaction
    stays open while migrating: CREATE INDEX CONCURRENTLY waits for every open
    transaction, including one held by the worker that runs it.
    """
    db_url = get_database_url(settings)
    engine = create_async_db_engine(db_url)
    cfg = create_alembic_config(db_url, is_async=False)

    try:
        async with engine.connect() as conn:
            locked = conn.dialect.name == "postgresql"
            if locked:
                await _acquire_migration_lock(conn)
            try:
                state = await conn.run_sync(get_db_state, cfg)
                await conn.commit()
                if state == DatabaseState.UNKNOWN:
                    raise RuntimeError("Unknown database state.")
                if state != DatabaseState.OK:
                    # Alembic connects on its own; this connection is idle meanwhile.
                    await asyncio.to_thread(run_migrations, cfg)
            finally:
                if locked:
                    await conn.execute(
                        text("select pg_advisory_unlock(:id)"), {"id": MIGRATION_LOCK_ID}
                    )
                    await conn.commit()
    finally:
        await engine.dispose()
