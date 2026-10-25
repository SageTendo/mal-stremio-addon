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

_VALID_ACTIONS = frozenset({"libraryAdd", "libraryRemove", "watched", "unwatched"})


@library_bp.route(
    "/<user_id>/library/<string:meta_type>/<string:meta_id>.json",
    defaults={"extras": ""},
)
@library_bp.route(
    "/<user_id>/library/<string:_meta_type>/<string:meta_id>/<path:extras>.json"
)
async def addon_library(
    user_id: str, _meta_type: str, meta_id: str, extras: str
):  # noqa: ARG001
    """
    Handle library events from Stremio for MAL sync.

    libraryAdd: add anime to MAL as plan_to_watch (if not already listed).
    libraryRemove: no-op — MAL is left unchanged.
    watched: advance MAL progress / mark completed.
    unwatched: roll back MAL progress.
    """
    mal_service = get_app().mal
    cinemeta_service = get_app().cinemeta

    filters = parse_query_params(urllib.parse.unquote(extras))
    action = filters.get("action", "")

    if action not in _VALID_ACTIONS:
        return await respond_with({"success": True})

    if action == "libraryRemove":
        return await respond_with({"success": True})

    meta_id = urllib.parse.unquote(meta_id)
    video_id = filters.get("videoId", "")

    try:
        if action == "libraryAdd":
            mal_id, _ = await handle_content_id(meta_id, cinemeta_service)
            if mal_id is None:
                return await respond_with({"success": False})

            user, error = get_valid_user(user_id)
            if error:
                return await respond_with({"success": False})

            token = user.get("access_token", "")
            anime = await mal_service.get_anime_details(anime_id=mal_id, token=token)
            if anime.my_list_status:
                return await respond_with({"success": True})

            await mal_service.update_watch_status(
                token=token,
                anime_id=mal_id,
                episode=0,
                status="plan_to_watch",
            )

        elif action == "watched":
            if video_id:
                video_ids = video_id.split(",")
                target_id = video_ids[-1].strip()
                mal_id, episode = await handle_content_id(target_id, cinemeta_service)
            else:
                mal_id, episode = await handle_content_id(meta_id, cinemeta_service)

            if mal_id is None:
                return await respond_with({"success": False})

            user, error = get_valid_user(user_id)
            if error:
                return await respond_with({"success": False})

            token = user.get("access_token", "")
            sync_unlisted = user.get("track_unlisted_anime", False)

            if video_id:
                await mal_service.sync_anime_status(
                    token=token,
                    anime_id=mal_id,
                    episode=episode,
                    sync_unlisted=sync_unlisted,
                )
            else:
                anime = await mal_service.get_anime_details(anime_id=mal_id, token=token)
                total_episodes = anime.num_episodes or 0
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

        elif action == "unwatched":
            if video_id:
                video_ids = video_id.split(",")
                target_id = video_ids[0].strip()
                mal_id, episode = await handle_content_id(target_id, cinemeta_service)
            else:
                mal_id, episode = await handle_content_id(meta_id, cinemeta_service)

            if mal_id is None:
                return await respond_with({"success": False})

            user, error = get_valid_user(user_id)
            if error:
                return await respond_with({"success": False})

            token = user.get("access_token", "")

            if video_id:
                rollback_episode = max(0, episode - 1)
                status = "plan_to_watch" if rollback_episode == 0 else "watching"
                await mal_service.update_watch_status(
                    token=token,
                    anime_id=mal_id,
                    episode=rollback_episode,
                    status=status,
                )
            else:
                await mal_service.update_watch_status(
                    token=token,
                    anime_id=mal_id,
                    episode=0,
                    status="plan_to_watch",
                )

        return await respond_with({"success": True})

    except (BadRequestError, UnauthorizedError, ForbiddenError, NotFoundError):
        return await respond_with({"success": False})
    except HTTPError as e:
        log_error("HTTP_ERROR", str(e), e.message, e.code)
        return await respond_with({"success": False})
