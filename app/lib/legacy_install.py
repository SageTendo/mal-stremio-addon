"""
Track users whose Stremio install still uses the pre-player manifest.

Those installs sync through the legacy subtitles route. A user is flagged when that
route is hit and unflagged once a player event proves they have reinstalled. The
flag lives in the cache store, so it expires on its own once the legacy route stops
being used.
"""

import config
from app.services.db import get_cache, set_cache


def _key(user_id: str) -> str:
    return f"legacy_install:{user_id}"


def is_legacy_install(user_id: str) -> bool:
    entry = get_cache(_key(user_id))
    return bool(entry and entry.get("legacy"))


def mark_legacy_install(user_id: str) -> None:
    set_cache(_key(user_id), {"legacy": True}, config.LEGACY_INSTALL_FLAG_TTL)


def clear_legacy_install(user_id: str) -> None:
    if is_legacy_install(user_id):
        set_cache(_key(user_id), {"legacy": False}, config.LEGACY_INSTALL_FLAG_TTL)
