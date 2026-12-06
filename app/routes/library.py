import urllib.parse
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import cast

from mal import (
    USER_ANIME_STATUS,
    BadRequestError,
    ForbiddenError,
    HTTPError,
    NotFoundError,
    UnauthorizedError,
)
from quart import Blueprint

from app.app import get_app
from app.lib.content_sync import determine_watch_dates, handle_content_id
from app.lib.library_settings import resolve_library_settings
from app.lib.metadata import parse_query_params

from ..services.db import get_valid_user
from ..services.mal_service import MalService
from .utils import log_error, respond_with

library_bp = Blueprint("library", __name__)


@dataclass(frozen=True)
class LibraryEvent:
    """A resolved Stremio library event, ready for an action handler."""

    settings: dict[str, str]
    token: str
    mal_id: str
    episode: int
    video_id: str
    mal: MalService


# A handler writes the action to MAL and returns whether it succeeded
LibraryHandler = Callable[[LibraryEvent], Awaitable[bool]]


@library_bp.route(
    "/<user_id>/library/<string:_meta_type>/<string:meta_id>.json",
    defaults={"extras": ""},
)
@library_bp.route(
    "/<user_id>/library/<string:_meta_type>/<string:meta_id>/<path:extras>.json"
)
async def addon_library(user_id: str, _meta_type: str, meta_id: str, extras: str):
    """
    Handle library events from Stremio for MAL sync.

    Resolves the user and the content, then dispatches to the action's handler.
    Unknown or missing actions, and disabled ones, are acknowledged without
    touching MAL.
    """
    filters = parse_query_params(urllib.parse.unquote(extras))
    action = filters.get("action", "")
    video_id = filters.get("videoId", "")

    user, error = get_valid_user(user_id)
    if error:
        return await respond_with({"success": False})

    settings = resolve_library_settings(user)
    handler = _HANDLERS.get(action)
    if handler is None or not _is_enabled(action, settings):
        return await respond_with({"success": True})

    try:
        content_id = _target_content_id(action, urllib.parse.unquote(meta_id), video_id)
        mal_id, episode = await handle_content_id(content_id, get_app().cinemeta)
        if mal_id is None:
            return await respond_with({"success": False})

        event = LibraryEvent(
            settings=settings,
            token=user.get("access_token", ""),
            mal_id=mal_id,
            episode=episode,
            video_id=video_id,
            mal=get_app().mal,
        )
        return await respond_with({"success": await handler(event)})

    except (BadRequestError, UnauthorizedError, ForbiddenError, NotFoundError):
        return await respond_with({"success": False})
    except HTTPError as e:
        log_error("HTTP_ERROR", str(e), e.message, e.code)
        return await respond_with({"success": False})


# The user setting that controls each action. "none" turns the action off.
_ACTION_SETTINGS = {
    "libraryAdd": "library_on_add",
    "watched": "library_on_watched",
    "unwatched": "library_on_unwatched",
}


def _is_enabled(action: str, settings: dict[str, str]) -> bool:
    """Whether the action should write to MAL. Removal never does (yet)."""
    if action == "libraryRemove":
        return False
    setting = _ACTION_SETTINGS.get(action)
    return setting is None or settings[setting] != "none"


async def _on_library_add(event: LibraryEvent) -> bool:
    """
    Add the anime to MAL with the user's chosen status, unless it's already
    listed. Watching starts today; Plan to Watch sets no dates.
    """
    anime = await event.mal.get_anime_details(anime_id=event.mal_id, token=event.token)
    if anime.my_list_status:
        return True

    status = cast(USER_ANIME_STATUS, event.settings["library_on_add"])
    start_date = date.today().strftime("%Y-%m-%d") if status == "watching" else ""
    await event.mal.update_watch_status(
        token=event.token,
        anime_id=event.mal_id,
        episode=0,
        status=status,
        start_date=start_date,
    )
    return True


async def _on_library_remove(_event: LibraryEvent) -> bool:
    """Removing from the library leaves MAL unchanged."""
    return True


async def _on_watched(event: LibraryEvent) -> bool:
    """Advance MAL progress to the episode, or complete the whole series."""
    if event.video_id:
        await event.mal.sync_anime_status(
            token=event.token,
            anime_id=event.mal_id,
            episode=event.episode,
            sync_unlisted=True,
        )
        return True
    return await _mark_completed(event)


async def _on_unwatched(event: LibraryEvent) -> bool:
    """Roll MAL progress back to before the episode, or reset the series."""
    rollback_episode = max(0, event.episode - 1) if event.video_id else 0
    await event.mal.update_watch_status(
        token=event.token,
        anime_id=event.mal_id,
        episode=rollback_episode,
        status="watching" if rollback_episode else "plan_to_watch",
    )
    return True


async def _mark_completed(event: LibraryEvent) -> bool:
    """Mark every episode watched, with start/finish dates if not already set."""
    anime = await event.mal.get_anime_details(anime_id=event.mal_id, token=event.token)
    total_episodes = anime.num_episodes
    if not total_episodes:
        # Unknown length (e.g. still airing): can't honestly complete
        return False

    start_date, finish_date = determine_watch_dates(
        anime.my_list_status, total_episodes, total_episodes
    )
    await event.mal.update_watch_status(
        token=event.token,
        anime_id=event.mal_id,
        episode=total_episodes,
        status="completed",
        start_date=start_date,
        finish_date=finish_date,
    )
    return True


_HANDLERS: dict[str, LibraryHandler] = {
    "libraryAdd": _on_library_add,
    "libraryRemove": _on_library_remove,
    "watched": _on_watched,
    "unwatched": _on_unwatched,
}


def _target_content_id(action: str, meta_id: str, video_id: str) -> str:
    """
    Pick the content ID to resolve for an action.

    Stremio sends episode batches as comma-separated video IDs in episode order.
    `watched` advances MAL to the last (highest) one; `unwatched` rolls back from
    the first (lowest) one. With no video ID, or for library add/remove, the
    series itself (meta_id) is used.
    """
    if action in ("libraryAdd", "libraryRemove") or not video_id:
        return meta_id

    video_ids = video_id.split(",")
    target = video_ids[-1] if action == "watched" else video_ids[0]
    return target.strip()
