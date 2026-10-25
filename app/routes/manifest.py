from typing import Any

from quart import Blueprint

import config

from ..services.db import get_user
from .utils import respond_with

manifest_blueprint = Blueprint("manifest", __name__)

genres = [
    "Action",
    "Adventure",
    "Anthropomorphic",
    "Avant Garde",
    "Award Winning",
    "Comedy",
    "Drama",
    "Ecchi",
    "Educational",
    "Erotica",
    "Fantasy",
    "Hentai",
    "Historical",
    "Horror",
    "Josei",
    "Kids",
    "Mystery",
    "Military",
    "Music",
    "Mythology",
    "Psychological",
    "Romance",
    "School",
    "Sci-Fi",
    "Seinen",
    "Shoujo",
    "Shounen",
    "Slice of Life",
    "Sports",
    "Supernatural",
    "Suspense",
]

seasons = ["Winter", "Spring", "Summer", "Fall"]

MANIFEST: dict[str, Any] = {
    "id": "com.sagetendo.mal-stremio-addon",
    "version": "4.0.0",
    "name": "MAL-Stremio Addon",
    "logo": "https://i.imgur.com/zVYdffr.png",
    "description": "Provides users with watchlist content from MyAnimeList within Stremio. "
    "This addon only provides catalogs, with the help of AnimeKitsu",
    "types": ["anime", "series", "movie"],
    "catalogs": [
        {
            "type": "anime",
            "id": "plan_to_watch",
            "name": "MAL: Plan To Watch",
            "extra": [{"name": "skip"}, {"name": "genre", "options": genres}],
        },
        {
            "type": "anime",
            "id": "watching",
            "name": "MAL: Watching",
            "extra": [{"name": "skip"}, {"name": "genre", "options": genres}],
        },
        {
            "type": "anime",
            "id": "completed",
            "name": "MAL: Completed",
            "extra": [{"name": "skip"}, {"name": "genre", "options": genres}],
        },
        {
            "type": "anime",
            "id": "on_hold",
            "name": "MAL: On Hold",
            "extra": [{"name": "skip"}, {"name": "genre", "options": genres}],
        },
        {
            "type": "anime",
            "id": "dropped",
            "name": "MAL: Dropped",
            "extra": [{"name": "skip"}, {"name": "genre", "options": genres}],
        },
        {
            "type": "anime",
            "id": "seasonal",
            "name": "MAL: Seasonal",
            "extra": [
                {"name": "skip"},
                {"name": "season", "options": seasons},
                {"name": "genre", "options": genres},
            ],
        },
        {
            "type": "anime",
            "id": "search_list",
            "name": "MAL",
            "extra": [
                {"name": "search", "isRequired": True},
                {"name": "skip"},
                {"name": "genre", "options": genres, "isRequired": False},
            ],
        },
    ],
    "behaviorHints": {"configurable": True},
    "resources": ["catalog", "meta", "subtitles", "library"],
    "idPrefixes": ["mal", "kitsu", "tt", "tvdb", "tmdb"],
}


@manifest_blueprint.route("/manifest.json")
async def addon_unconfigured_manifest():
    """
    Provides the initial manifest for the addon before the user has authenticated with MyAnimeList
    The user is required to configure the addon before they can use it
    :return: JSON response
    """
    unconfigured_manifest = MANIFEST.copy()
    unconfigured_manifest["behaviorHints"] = {
        "configurable": True,
        "configurationRequired": True,
    }
    return await respond_with(
        unconfigured_manifest,
        cache_max_age=config.MANIFEST_DURATION,
        stale_revalidate=config.DEFAULT_STALE_WHILE_REVALIDATE,
        stremio_response=True,
    )


@manifest_blueprint.route("/<user_id>/manifest.json")
async def addon_configured_manifest(user_id: str):
    """
    Provides the manifest for the addon after the user has authenticated with MyAnimeList
    :param user_id: The user's MyAnimeList ID
    :return: JSON response
    """
    user = get_user(user_id)
    if not user:
        return await respond_with(
            {"error": f"User ID: {user_id} not found"}, private=True, cache_max_age=1800
        )

    user_catalogs = user.get("catalogs")
    if user_catalogs is not None:
        user_manifest = MANIFEST.copy()
        user_manifest["catalogs"] = list(
            filter(
                lambda x: x["id"] in user_catalogs or x["id"] == "search_list",
                MANIFEST["catalogs"],
            )
        )
        return await respond_with(
            user_manifest,
            cache_max_age=config.MANIFEST_DURATION,
            stale_revalidate=config.DEFAULT_STALE_WHILE_REVALIDATE,
            stremio_response=True,
        )
    return await respond_with(MANIFEST)
