"""Signed tokens for the audio stream (sonari#148).

The browser loads audio as an ``<audio src>`` URL, which can't carry an Authorization
header. Recording responses therefore carry a ``stream_token``: a short-lived JWT bound to
the recording, signed with a server secret. ``/audio/stream/`` accepts that token in the
``token`` query parameter, or a Bearer token as before (scripts, app tokens).

The secret is ``SONARI_AUDIO_URL_SECRET`` if set. Otherwise it is generated once and kept
in the ``app_secret`` table, so all workers and restarts share it.
"""

from __future__ import annotations

import datetime
import logging
import secrets

import jwt

__all__ = [
    "TOKEN_TTL",
    "TOKEN_WINDOW",
    "load_secret",
    "set_secret",
    "sign",
    "verify",
]

logger = logging.getLogger(__name__)

SECRET_NAME = "audio_stream"
#: Long enough to play and seek a recording through a working session.
TOKEN_TTL = datetime.timedelta(hours=8)
#: Tokens are issued per window, so a refetched recording keeps the same stream URL
#: (a new URL makes the browser reload the audio). Each token is valid for at least
#: TOKEN_TTL - TOKEN_WINDOW.
TOKEN_WINDOW = datetime.timedelta(hours=1)
_ALGORITHM = "HS256"
_PURPOSE = "audio_stream"

_secret: str | None = None


def set_secret(value: str | None) -> None:
    """Use ``value`` to sign and check tokens in this process."""
    global _secret
    _secret = value


async def load_secret(session, configured: str | None = None) -> str:
    """Load the signing secret: ``configured``, else the stored one, created if missing."""
    if configured:
        set_secret(configured)
        return configured

    from sqlalchemy import select

    from sonari.models import AppSecret

    stored = await session.scalar(select(AppSecret.value).where(AppSecret.name == SECRET_NAME))
    if stored is None:
        # Several workers start at once: the first insert wins, the others read it.
        if session.bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        await session.execute(
            insert(AppSecret.__table__)
            .values(name=SECRET_NAME, value=secrets.token_urlsafe(48), created_on=_now())
            .on_conflict_do_nothing(index_elements=["name"])
        )
        await session.commit()
        stored = await session.scalar(select(AppSecret.value).where(AppSecret.name == SECRET_NAME))
    set_secret(stored)
    return stored


_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def sign(recording_id: int, now: datetime.datetime | None = None) -> str | None:
    """Return a token for streaming ``recording_id``; None while no secret is loaded."""
    if _secret is None:
        return None
    now = now or _now()
    issued = now - (now - _EPOCH) % TOKEN_WINDOW
    payload = {"sub": _PURPOSE, "rid": recording_id, "iat": issued, "exp": issued + TOKEN_TTL}
    return jwt.encode(payload, _secret, algorithm=_ALGORITHM)


def verify(token: str, recording_id: int) -> bool:
    """Whether ``token`` is a valid, unexpired stream token for ``recording_id``."""
    if _secret is None:
        return False
    try:
        payload = jwt.decode(token, _secret, algorithms=[_ALGORITHM], options={"require": ["exp", "sub", "rid"]})
    except jwt.PyJWTError:
        return False
    return payload.get("sub") == _PURPOSE and payload.get("rid") == recording_id
