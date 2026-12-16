import logging
import webbrowser

from colorama import Fore, Style, just_fix_windows_console
from fastapi import FastAPI

from sonari.system.database import (
    create_async_db_engine,
    get_async_session,
    get_database_url,
    init_database,
)
from sonari.system.env_app_users import sync_env_app_users
from sonari.system.settings import Settings

just_fix_windows_console()

logger = logging.getLogger(__name__)


def print_ready_message(settings: Settings):
    host = settings.host
    port = settings.port

    print(
        f"""
    {Fore.GREEN}{Style.DIM}Sonari is ready to go!{Style.RESET_ALL}

    {Fore.GREEN}{Style.BRIGHT} * Listening on http://{host}:{port}/{Style.RESET_ALL}
    {Fore.CYAN}{Style.BRIGHT} * Authentication via OIDC: {settings.oidc_server_url}{Style.RESET_ALL}

    {Fore.YELLOW}Press Ctrl+C to exit.{Style.RESET_ALL}
    """
    )


async def is_first_run(settings: Settings) -> bool:
    """Check if this is the first time the application is run."""
    db_url = get_database_url(settings)
    engine = create_async_db_engine(db_url)
    try:
        async with get_async_session(engine) as session:
            return await is_first_user(session)
    finally:
        await engine.dispose()


async def load_stream_secret(settings: Settings) -> None:
    """Load the secret that signs audio stream URLs (sonari#148)."""
    from sonari.system import stream_tokens

    engine = create_async_db_engine(get_database_url(settings))
    try:
        async with get_async_session(engine) as session:
            await stream_tokens.load_secret(session, settings.audio_url_secret)
    finally:
        await engine.dispose()


async def sync_species(settings: Settings) -> None:
    """Load the species catalog and link tags to species and tag groups."""
    from sonari.api.species_catalog import sync_species_catalog

    engine = create_async_db_engine(get_database_url(settings))
    try:
        async with get_async_session(engine) as session:
            tags_linked, tags_grouped = await sync_species_catalog(session)
            await session.commit()
        if tags_linked:
            print(
                f"Species catalog: linked {tags_linked} tags to species "
                f"({tags_grouped} assigned to a tag group)."
            )
    except Exception as error:  # noqa: BLE001 - must not prevent startup
        logger.exception("Species catalog sync failed: %s", error)
    finally:
        await engine.dispose()


def print_dev_message(settings: Settings):
    database_url = get_database_url(settings)
    settings_str = settings.model_dump_json(
        indent=4,
        exclude={"db_username", "db_password", "db_url"},
    )
    print(
        f"""
{Fore.RED}{Style.BRIGHT}Sonari is running in development mode!{Style.RESET_ALL}

{Fore.GREEN}{Style.BRIGHT}Database URL:{Style.RESET_ALL} {database_url}

{Fore.GREEN}{Style.BRIGHT}Settings:{Style.RESET_ALL} {settings_str}
    """
    )


async def sonari_init(settings: Settings, _: FastAPI):
    """Run at initialization."""
    if settings.dev:
        print_dev_message(settings)

    print("Please wait while the database is initialized...")

    await init_database(settings)

    await sync_env_app_users(settings)

    await load_stream_secret(settings)

    await sync_species(settings)

    print_ready_message(settings)

    if settings.open_on_startup and not settings.dev:
        webbrowser.open(f"http://{settings.host}:{settings.port}/")
