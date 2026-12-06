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
from app.lib.content_sync import determine_watch_dates, handle_content_id
from app.lib.metadata import parse_query_params

from ..services.db import get_valid_user
from .utils import log_error, respond_with

library_bp = Blueprint("library", __name__)

# Actions that write to MAL. Anything else (libraryRemove, unknown or missing
# actions) is acknowledged without touching MAL.
_SYNC_ACTIONS = frozenset({"libraryAdd", "watched", "unwatched"})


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

    libraryAdd: add anime to MAL as plan_to_watch (if not already listed).
    libraryRemove: no-op — MAL is left unchanged.
    watched: advance MAL progress / mark completed.
    unwatched: roll back MAL progress.
    """
    filters = parse_query_params(urllib.parse.unquote(extras))
    action = filters.get("action", "")
    video_id = filters.get("videoId", "")

    user, error = get_valid_user(user_id)
    if error:
        return await respond_with({"success": False})

    if action not in _SYNC_ACTIONS:
        return await respond_with({"success": True})

    mal_service = get_app().mal
    token = user.get("access_token", "")

    try:
        content_id = _target_content_id(action, urllib.parse.unquote(meta_id), video_id)
        mal_id, episode = await handle_content_id(content_id, get_app().cinemeta)
        if mal_id is None:
            return await respond_with({"success": False})

        if action == "libraryAdd":
            anime = await mal_service.get_anime_details(anime_id=mal_id, token=token)
            if not anime.my_list_status:
                await mal_service.update_watch_status(
                    token=token, anime_id=mal_id, episode=0, status="plan_to_watch"
                )

        elif action == "watched" and video_id:
            await mal_service.sync_anime_status(
                token=token, anime_id=mal_id, episode=episode, sync_unlisted=True
            )

        elif action == "watched":
            anime = await mal_service.get_anime_details(anime_id=mal_id, token=token)
            total_episodes = anime.num_episodes
            if not total_episodes:
                # Unknown length (e.g. still airing): can't honestly complete
                return await respond_with({"success": False})

            start_date, finish_date = determine_watch_dates(
                anime.my_list_status, total_episodes, total_episodes
            )
            await mal_service.update_watch_status(
                token=token,
                anime_id=mal_id,
                episode=total_episodes,
                status="completed",
                start_date=start_date,
                finish_date=finish_date,
            )

        else:  # unwatched
            rollback_episode = max(0, episode - 1) if video_id else 0
            await mal_service.update_watch_status(
                token=token,
                anime_id=mal_id,
                episode=rollback_episode,
                status="watching" if rollback_episode else "plan_to_watch",
            )

        return await respond_with({"success": True})

    except (BadRequestError, UnauthorizedError, ForbiddenError, NotFoundError):
        return await respond_with({"success": False})
    except HTTPError as e:
        log_error("HTTP_ERROR", str(e), e.message, e.code)
        return await respond_with({"success": False})


def _target_content_id(action: str, meta_id: str, video_id: str) -> str:
    """
    Pick the content ID to resolve for an action.

    Stremio sends episode batches as comma-separated video IDs in episode order.
    `watched` advances MAL to the last (highest) one; `unwatched` rolls back from
    the first (lowest) one. With no video ID, or for `libraryAdd`, the series
    itself (meta_id) is used.
    """
    if action == "libraryAdd" or not video_id:
        return meta_id

    video_ids = video_id.split(",")
    target = video_ids[-1] if action == "watched" else video_ids[0]
    return target.strip()
