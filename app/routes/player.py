import urllib.parse

from mal import (
    BadRequestError,
    ForbiddenError,
    HTTPError,
    NotFoundError,
    UnauthorizedError,
)
from quart import Blueprint

from app.app import get_app
from app.lib.content_sync import handle_content_id

from ..services.db import get_valid_user
from .utils import log_error, respond_with

player_bp = Blueprint("player", __name__)

_IGNORED_STATUSES = frozenset({"on_hold", "dropped"})


@player_bp.route(
    "/<user_id>/player/<string:meta_type>/<string:meta_id>/<path:extras>.json"
)
async def addon_player(user_id: str, meta_type: str, meta_id: str, extras: str):  # noqa: ARG001
    """
    Handle player events from Stremio for playback-based MAL sync.

    On `start`: promote plan_to_watch/untracked anime to watching (skips on_hold/dropped).
    On `stop` at >=80% completion: mark episode/movie as watched.
    """
    mal_service = get_app().mal
    cinemeta_service = get_app().cinemeta

    filters = _parse_stremio_filters(urllib.parse.unquote(extras))
    action = filters.get("action", "")

    if action not in ("start", "stop"):
        return await respond_with({"success": True})

    meta_id = urllib.parse.unquote(meta_id)
    mal_id, current_episode = await handle_content_id(meta_id, cinemeta_service)
    if mal_id is None:
        return await respond_with({"success": False})

    user, error = get_valid_user(user_id)
    if error:
        return await respond_with({"success": False})

    token = user.get("access_token", "")
    sync_unlisted = user.get("track_unlisted_anime", False)

    try:
        if action == "start":
            anime = await mal_service.get_anime_details(anime_id=mal_id, token=token)
            current_status = str(
                anime.my_list_status.status if anime.my_list_status else ""
            )
            if current_status in _IGNORED_STATUSES:
                return await respond_with({"success": True})

            # Promote plan_to_watch (or unlisted) to watching without touching
            # the episode counter — the counter advances only on stop at >=80%.
            needs_status_change = current_status == "plan_to_watch" or (
                not current_status and sync_unlisted
            )
            if needs_status_change:
                num_watched = (
                    anime.my_list_status.num_episodes_watched
                    if anime.my_list_status
                    else 0
                )
                await mal_service.update_watch_status(
                    token=token,
                    anime_id=mal_id,
                    episode=num_watched,
                    status="watching",
                )

        elif action == "stop":
            try:
                current_time = float(filters.get("currentTime", "0"))
                duration = float(filters.get("duration", "0"))
            except (ValueError, TypeError):
                return await respond_with({"success": True})

            if duration > 0 and current_time / duration >= 0.8:
                await mal_service.sync_anime_status(
                    token=token,
                    anime_id=mal_id,
                    episode=current_episode,
                    sync_unlisted=sync_unlisted,
                )

        return await respond_with({"success": True})
    except (BadRequestError, UnauthorizedError, ForbiddenError, NotFoundError):
        return await respond_with({"success": False})
    except HTTPError as e:
        log_error("HTTP_ERROR", str(e), e.message, e.code)
        return await respond_with({"success": False})


def _parse_stremio_filters(extra: str | None) -> dict:
    """
    Converts:
        "genre=Action&search=batman&skip=20"
    into:
        {"genre": "Action", "search": "batman", "skip": "20"}
    """
    if not extra:
        return {}

    filters = {}
    for part in extra.split("&"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        filters[key] = value
    return filters
