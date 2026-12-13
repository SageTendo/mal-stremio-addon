import math
import urllib.parse
from collections.abc import Awaitable, Callable
from contextlib import suppress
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
    track_unlisted: bool
    token: str
    mal_id: str
    episode: int
    video_id: str
    mal: MalService


# A handler writes the action to MAL and returns whether it succeeded
LibraryHandler = Callable[[LibraryEvent], Awaitable[bool]]

# MAL statuses a library removal can set
_REMOVE_STATUSES = frozenset({"dropped", "on_hold"})

# MAL statuses a rollback leaves alone, changing only the episode count
_KEEP_STATUS_ON_ROLLBACK = frozenset({"dropped", "on_hold"})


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

    if action not in _ACTIONS:
        return await respond_with({"success": True})

    settings = resolve_library_settings(user)
    setting, handler = _ACTIONS[action]
    if settings[setting] == "none":
        return await respond_with({"success": True})

    try:
        content_id = _target_content_id(action, urllib.parse.unquote(meta_id), video_id)
        mal_id, episode = await handle_content_id(content_id, get_app().cinemeta)
        if mal_id is None:
            return await respond_with({"success": False})

        event = LibraryEvent(
            settings=settings,
            track_unlisted=bool(user.get("track_unlisted_anime", False)),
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


async def _on_library_remove(event: LibraryEvent) -> bool:
    """
    Apply the user's remove option to the anime's MAL entry. Dropped and On
    Hold change only the status, keeping episodes watched, score and dates;
    delete removes the entry. Anime not on the list and completed entries are
    never touched.
    """
    anime = await event.mal.get_anime_details(anime_id=event.mal_id, token=event.token)
    list_status = anime.my_list_status
    if not list_status or list_status.status == "completed":
        # Never create an entry, and never touch a completed one
        return True

    option = event.settings["library_on_remove"]
    if option == "delete":
        return await _delete_from_list(event)
    if option in _REMOVE_STATUSES:
        await event.mal.update_watch_status(
            token=event.token,
            anime_id=event.mal_id,
            episode=list_status.num_episodes_watched,
            status=cast(USER_ANIME_STATUS, option),
        )
    return True


async def _delete_from_list(event: LibraryEvent) -> bool:
    """Delete the anime's MAL entry. An entry that's already gone is a success."""
    with suppress(NotFoundError):
        await event.mal.delete_watch_status(token=event.token, anime_id=event.mal_id)
    return True


async def _on_watched(event: LibraryEvent) -> bool:
    """
    Advance MAL progress to the episode, or complete the whole series. Like
    playback sync, anime not on the list are only added when the user tracks
    unlisted anime.
    """
    if event.video_id:
        await event.mal.sync_anime_status(
            token=event.token,
            anime_id=event.mal_id,
            episode=event.episode,
            sync_unlisted=event.track_unlisted,
        )
        return True
    return await _mark_completed(event)


async def _on_unwatched(event: LibraryEvent) -> bool:
    """
    Roll MAL progress back to before the episode, or reset the whole series.

    MAL stores how many episodes were watched, not which, so episodes are only
    rolled back when they take back the latest one watched on MAL. Anime not on
    the list and completed entries are never touched, and Dropped and On Hold
    keep their status.
    """
    anime = await event.mal.get_anime_details(anime_id=event.mal_id, token=event.token)
    list_status = anime.my_list_status
    if not list_status or list_status.status == "completed":
        return True

    rollback_episode = 0
    if event.video_id:
        first, last = await _unwatched_span(event)
        if not first <= list_status.num_episodes_watched <= last:
            return True
        rollback_episode = max(0, first - 1)

    status = list_status.status
    if status not in _KEEP_STATUS_ON_ROLLBACK:
        status = "watching" if rollback_episode else "plan_to_watch"
    await event.mal.update_watch_status(
        token=event.token,
        anime_id=event.mal_id,
        episode=rollback_episode,
        status=cast(USER_ANIME_STATUS, status),
    )
    return True


async def _unwatched_span(event: LibraryEvent) -> tuple[int, float]:
    """
    The first and last episode of this anime in an unwatched batch. A batch that
    runs into another MAL entry (e.g. a sequel) covers the rest of this one.
    """
    video_ids = event.video_id.split(",")
    if len(video_ids) == 1:
        return event.episode, event.episode

    mal_id, last = await handle_content_id(video_ids[-1].strip(), get_app().cinemeta)
    if mal_id is None:
        return event.episode, event.episode
    if mal_id != event.mal_id:
        return event.episode, math.inf
    return event.episode, last


async def _mark_completed(event: LibraryEvent) -> bool:
    """Mark every episode watched, with start/finish dates if not already set."""
    anime = await event.mal.get_anime_details(anime_id=event.mal_id, token=event.token)
    if not anime.my_list_status and not event.track_unlisted:
        return True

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


# Each action's controlling user setting ("none" turns it off) and handler
_ACTIONS: dict[str, tuple[str, LibraryHandler]] = {
    "libraryAdd": ("library_on_add", _on_library_add),
    "libraryRemove": ("library_on_remove", _on_library_remove),
    "watched": ("library_on_watched", _on_watched),
    "unwatched": ("library_on_unwatched", _on_unwatched),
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
