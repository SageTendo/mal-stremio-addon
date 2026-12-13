import urllib.parse
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from mal import (
    Anime,
    BadRequestError,
    ForbiddenError,
    HTTPError,
    NotFoundError,
    UnauthorizedError,
)

from app.lib.content_sync import UpdateStatus

VALID_USER = {
    "access_token": "test_token",
    "refresh_token": "test_refresh",
    "expires_in": 9999999,
    "last_updated": datetime.now(UTC).replace(tzinfo=None),
    "track_unlisted_anime": False,
}


def _make_anime(
    status: str = "", num_episodes: int | None = 12, watched: int = 0
) -> Anime:
    my_list_status = (
        {"status": status, "num_episodes_watched": watched} if status else None
    )
    return Anime(
        {
            "id": "12345",
            "title": {"english": "Test Anime", "japanese": "テスト", "synonyms": []},
            "num_episodes": num_episodes,
            "my_list_status": my_list_status,
        }
    )


_LISTED_NOT_COMPLETED = ["watching", "plan_to_watch", "on_hold", "dropped"]


def _extras(**kwargs) -> str:
    raw = "&".join(f"{k}={v}" for k, v in kwargs.items())
    return urllib.parse.quote(raw, safe="")


# ----- Issue 01: Scaffold -----


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_no_extras_returns_success(mock_user, client):
    mock_user.return_value = (VALID_USER, None)
    response = await client.get("123/library/anime/mal:12345.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_unknown_action_returns_success(mock_user, client):
    mock_user.return_value = (VALID_USER, None)
    extras = _extras(action="unknownAction")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_invalid_user_returns_failure_for_any_action(mock_user, client):
    mock_user.return_value = ({}, "No user found. Please re-login to MyAnimeList.")

    extras = _extras(action="unknownAction")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_invalid_user_skips_content_lookup(mock_id, mock_user, client):
    mock_user.return_value = ({}, "No user found. Please re-login to MyAnimeList.")

    extras = _extras(action="watched", videoId="mal:12345:5")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False
    mock_id.assert_not_called()


# ----- Issue 02: libraryAdd and libraryRemove -----


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch(
    "app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock
)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_library_add_unlisted_calls_plan_to_watch(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("")  # not listed on MAL

    extras = _extras(action="libraryAdd")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["episode"] == 0
    assert kwargs["status"] == "plan_to_watch"


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch(
    "app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock
)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_library_add_already_listed_skips_write(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("watching")

    extras = _extras(action="libraryAdd")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_update.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch(
    "app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock
)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_library_remove_makes_no_mal_calls(
    mock_id, mock_details, mock_update, mock_sync, mock_user, client
):
    mock_user.return_value = (VALID_USER, None)
    extras = _extras(action="libraryRemove")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_id.assert_not_called()
    mock_details.assert_not_called()
    mock_update.assert_not_called()
    mock_sync.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_library_add_invalid_content_id_returns_failure(
    mock_id, mock_user, client
):
    mock_id.return_value = (None, -1)
    mock_user.return_value = (VALID_USER, None)
    extras = _extras(action="libraryAdd")
    response = await client.get(f"123/library/anime/invalid:id/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_library_add_invalid_user_returns_failure(mock_id, mock_user, client):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = ({}, "No user found. Please re-login to MyAnimeList.")
    extras = _extras(action="libraryAdd")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False


# ----- Issue 03: watched -----


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch(
    "app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock
)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_watched_no_video_id_marks_completed(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("watching", num_episodes=24)

    extras = _extras(action="watched")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["episode"] == 24
    assert kwargs["status"] == "completed"


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_watched_series_unlisted_untracked_is_never_added(
    mock_user, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("", num_episodes=24)
    user = VALID_USER | {"track_unlisted_anime": False}

    data = await _library_event(client, mock_user, user, action="watched")

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_watched_series_unlisted_tracked_is_added_as_completed(
    mock_user, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("", num_episodes=24)
    user = VALID_USER | {"track_unlisted_anime": True}

    data = await _library_event(client, mock_user, user, action="watched")

    assert data["success"] is True
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["episode"] == 24
    assert kwargs["status"] == "completed"


@pytest.mark.asyncio
@pytest.mark.parametrize("num_episodes", [0, None])
@patch("app.routes.library.get_valid_user")
@patch(
    "app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock
)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_watched_no_video_id_unknown_episode_count_skips_write(
    mock_id, mock_details, mock_update, mock_user, num_episodes, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("watching", num_episodes=num_episodes)

    extras = _extras(action="watched")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False
    mock_update.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("track_unlisted", [True, False])
@patch("app.routes.library.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_watched_single_video_id_syncs_unlisted_only_when_tracked(
    mock_id, mock_sync, mock_user, track_unlisted, client
):
    mock_id.return_value = ("12345", 5)
    mock_user.return_value = (VALID_USER | {"track_unlisted_anime": track_unlisted}, None)
    mock_sync.return_value = UpdateStatus.OK

    extras = _extras(action="watched", videoId="mal:12345:5")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_sync.assert_called_once()
    _, kwargs = mock_sync.call_args
    assert kwargs["episode"] == 5
    assert kwargs["sync_unlisted"] is track_unlisted


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_watched_without_track_unlisted_saved_does_not_sync_unlisted(
    mock_user, mal_mocks, resolves_to_mal, client
):
    user = {k: v for k, v in VALID_USER.items() if k != "track_unlisted_anime"}
    resolves_to_mal.return_value = ("12345", 5)

    data = await _library_event(
        client, mock_user, user, action="watched", videoId="mal:12345:5"
    )

    assert data["success"] is True
    _, kwargs = mal_mocks["sync_anime_status"].call_args
    assert kwargs["sync_unlisted"] is False


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_watched_batch_video_ids_uses_last(mock_id, mock_sync, mock_user, client):
    mock_id.return_value = ("12345", 7)
    mock_user.return_value = (VALID_USER, None)
    mock_sync.return_value = UpdateStatus.OK

    extras = _extras(action="watched", videoId="mal:12345:5,mal:12345:6,mal:12345:7")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_sync.assert_called_once()
    mock_id.assert_called_once()
    called_id = mock_id.call_args[0][0]
    assert called_id == "mal:12345:7"


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_watched_invalid_content_id_returns_failure(mock_id, mock_user, client):
    mock_id.return_value = (None, -1)
    mock_user.return_value = (VALID_USER, None)

    extras = _extras(action="watched", videoId="invalid:id")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_watched_invalid_user_returns_failure(mock_id, mock_user, client):
    mock_id.return_value = ("12345", 5)
    mock_user.return_value = ({}, "No user found. Please re-login to MyAnimeList.")

    extras = _extras(action="watched", videoId="mal:12345:5")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False


# ----- Issue 04: unwatched -----
# MAL stores a count, not which episodes were watched, so unwatching only rolls
# progress back when it takes back the latest episode watched on MAL.


async def _unwatched(client, mock_user, **extras) -> dict:
    return await _library_event(client, mock_user, VALID_USER, action="unwatched", **extras)


@pytest.mark.asyncio
@pytest.mark.parametrize("current_status", ["watching", "plan_to_watch"])
@patch("app.routes.library.get_valid_user")
async def test_unwatched_series_resets_to_plan_to_watch(
    mock_user, current_status, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime(current_status, watched=7)

    data = await _unwatched(client, mock_user)

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_called_once()
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["episode"] == 0
    assert kwargs["status"] == "plan_to_watch"


@pytest.mark.asyncio
@pytest.mark.parametrize("current_status", ["dropped", "on_hold"])
@pytest.mark.parametrize(
    "video_id, resolved_episode, expected_episode",
    [("", 1, 0), ("mal:12345:7", 7, 6), ("mal:12345:1", 1, 0)],
)
@patch("app.routes.library.get_valid_user")
async def test_unwatched_rollback_keeps_dropped_or_on_hold_status(
    mock_user,
    current_status,
    video_id,
    resolved_episode,
    expected_episode,
    mal_mocks,
    resolves_to_mal,
    client,
):
    watched = 7 if video_id != "mal:12345:1" else 1
    mal_mocks["get_anime_details"].return_value = _make_anime(
        current_status, watched=watched
    )
    resolves_to_mal.return_value = ("12345", resolved_episode)
    extras = {"videoId": video_id} if video_id else {}

    data = await _unwatched(client, mock_user, **extras)

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_called_once()
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["episode"] == expected_episode
    assert kwargs["status"] == current_status


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_unwatched_latest_episode_rolls_back_one(
    mock_user, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("watching", watched=10)
    resolves_to_mal.return_value = ("12345", 10)

    data = await _unwatched(client, mock_user, videoId="mal:12345:10")

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_called_once()
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["episode"] == 9
    assert kwargs["status"] == "watching"


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_unwatched_episode_one_sets_plan_to_watch(
    mock_user, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("watching", watched=1)
    resolves_to_mal.return_value = ("12345", 1)

    data = await _unwatched(client, mock_user, videoId="mal:12345:1")

    assert data["success"] is True
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["episode"] == 0
    assert kwargs["status"] == "plan_to_watch"


@pytest.mark.asyncio
@pytest.mark.parametrize("episode", [5, 11, 12])
@patch("app.routes.library.get_valid_user")
async def test_unwatched_episode_other_than_latest_leaves_mal_alone(
    mock_user, episode, mal_mocks, resolves_to_mal, client
):
    """Unwatching ep 5 of 10 can't be shown on MAL; past ep 10 isn't watched."""
    mal_mocks["get_anime_details"].return_value = _make_anime("watching", watched=10)
    resolves_to_mal.return_value = ("12345", episode)

    data = await _unwatched(client, mock_user, videoId=f"mal:12345:{episode}")

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("video_id", ["", "mal:12345:10"])
@patch("app.routes.library.get_valid_user")
async def test_unwatched_completed_entry_is_never_touched(
    mock_user, video_id, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("completed", watched=10)
    resolves_to_mal.return_value = ("12345", 10)
    extras = {"videoId": video_id} if video_id else {}

    data = await _unwatched(client, mock_user, **extras)

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("video_id", ["", "mal:12345:1"])
@patch("app.routes.library.get_valid_user")
async def test_unwatched_unlisted_anime_is_never_added(
    mock_user, video_id, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("")
    extras = {"videoId": video_id} if video_id else {}

    data = await _unwatched(client, mock_user, **extras)

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_unwatched_batch_including_latest_rolls_back_to_before_first(
    mock_user, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("watching", watched=4)
    resolves_to_mal.side_effect = [("12345", 3), ("12345", 5)]

    data = await _unwatched(
        client, mock_user, videoId="mal:12345:3,mal:12345:4,mal:12345:5"
    )

    assert data["success"] is True
    assert [c.args[0] for c in resolves_to_mal.call_args_list] == [
        "mal:12345:3",
        "mal:12345:5",
    ]
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["episode"] == 2
    assert kwargs["status"] == "watching"


@pytest.mark.asyncio
@pytest.mark.parametrize("watched", [2, 6])
@patch("app.routes.library.get_valid_user")
async def test_unwatched_batch_missing_latest_leaves_mal_alone(
    mock_user, watched, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("watching", watched=watched)
    resolves_to_mal.side_effect = [("12345", 3), ("12345", 5)]

    data = await _unwatched(
        client, mock_user, videoId="mal:12345:3,mal:12345:4,mal:12345:5"
    )

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_unwatched_batch_running_into_another_entry_covers_the_rest(
    mock_user, mal_mocks, resolves_to_mal, client
):
    """A batch ending in a sequel's MAL entry covers the rest of this one."""
    mal_mocks["get_anime_details"].return_value = _make_anime("watching", watched=12)
    resolves_to_mal.side_effect = [("12345", 10), ("67890", 2)]

    data = await _unwatched(client, mock_user, videoId="tt1:1:10,tt1:1:14")

    assert data["success"] is True
    mal_mocks["get_anime_details"].assert_called_once()
    assert mal_mocks["get_anime_details"].call_args.kwargs["anime_id"] == "12345"
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["anime_id"] == "12345"
    assert kwargs["episode"] == 9


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_unwatched_batch_with_unresolvable_end_uses_first_only(
    mock_user, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("watching", watched=4)
    resolves_to_mal.side_effect = [("12345", 3), (None, -1)]

    data = await _unwatched(client, mock_user, videoId="mal:12345:3,bad:id")

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_unwatched_invalid_content_id_returns_failure(mock_id, mock_user, client):
    mock_id.return_value = (None, -1)
    mock_user.return_value = (VALID_USER, None)

    extras = _extras(action="unwatched", videoId="invalid:id")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_unwatched_invalid_user_returns_failure(mock_id, mock_user, client):
    mock_id.return_value = ("12345", 5)
    mock_user.return_value = ({}, "No user found. Please re-login to MyAnimeList.")

    extras = _extras(action="unwatched", videoId="mal:12345:5")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False


# ----- Library sync config: watched / unwatched toggles -----

_MAL_METHODS = (
    "get_anime_details",
    "update_watch_status",
    "sync_anime_status",
    "delete_watch_status",
)


@pytest.fixture
def mal_mocks():
    """Patch every MalService method a library action can call."""
    patchers = {
        name: patch(
            f"app.services.mal_service.MalService.{name}", new_callable=AsyncMock
        )
        for name in _MAL_METHODS
    }
    mocks = {name: p.start() for name, p in patchers.items()}
    mocks["get_anime_details"].return_value = _make_anime("watching", num_episodes=12)
    mocks["sync_anime_status"].return_value = UpdateStatus.OK
    mocks["delete_watch_status"].return_value = True
    yield mocks
    for p in patchers.values():
        p.stop()


@pytest.fixture
def resolves_to_mal():
    """Resolve any content ID to MAL ID 12345, episode 1 (override per test)."""
    with patch(
        "app.routes.library.handle_content_id",
        new_callable=AsyncMock,
        return_value=("12345", 1),
    ) as mock_id:
        yield mock_id


def _assert_no_mal_calls(mal_mocks):
    for name, mock in mal_mocks.items():
        assert not mock.called, f"{name} was called"


async def _library_event(client, mock_user, user: dict, **extras) -> dict:
    mock_user.return_value = (user, None)
    response = await client.get(f"123/library/anime/mal:12345/{_extras(**extras)}.json")
    assert response.status_code == 200
    return await response.json


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action, setting",
    [("watched", "library_on_watched"), ("unwatched", "library_on_unwatched")],
)
@pytest.mark.parametrize("video_id", ["", "mal:12345:5"])
@patch("app.routes.library.get_valid_user")
async def test_toggle_none_makes_no_mal_calls(
    mock_user, action, setting, video_id, mal_mocks, client
):
    user = VALID_USER | {setting: "none"}
    extras = {"action": action} | ({"videoId": video_id} if video_id else {})

    data = await _library_event(client, mock_user, user, **extras)

    assert data["success"] is True
    _assert_no_mal_calls(mal_mocks)


# Users with no settings (older users), null columns (pre-migration SQLite rows),
# tampered values and the explicit defaults all keep today's behaviour.
_MISSING = object()
_DEFAULT_LIKE_VALUES = [_MISSING, None, "garbage", "default"]


def _with_setting(setting: str, value, default: str) -> dict:
    if value is _MISSING:
        return dict(VALID_USER)
    return VALID_USER | {setting: default if value == "default" else value}


@pytest.mark.asyncio
@pytest.mark.parametrize("value", _DEFAULT_LIKE_VALUES)
@patch("app.routes.library.get_valid_user")
async def test_watched_default_syncs_progress(
    mock_user, value, mal_mocks, resolves_to_mal, client
):
    user = _with_setting("library_on_watched", value, "sync")

    resolves_to_mal.return_value = ("12345", 5)

    data = await _library_event(
        client, mock_user, user, action="watched", videoId="mal:12345:5"
    )

    assert data["success"] is True
    mal_mocks["sync_anime_status"].assert_called_once()
    _, kwargs = mal_mocks["sync_anime_status"].call_args
    assert kwargs["episode"] == 5
    assert kwargs["sync_unlisted"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("value", _DEFAULT_LIKE_VALUES)
@patch("app.routes.library.get_valid_user")
async def test_unwatched_default_rolls_back_progress(
    mock_user, value, mal_mocks, resolves_to_mal, client
):
    user = _with_setting("library_on_unwatched", value, "rollback")

    mal_mocks["get_anime_details"].return_value = _make_anime("watching", watched=5)
    resolves_to_mal.return_value = ("12345", 5)

    data = await _library_event(
        client, mock_user, user, action="unwatched", videoId="mal:12345:5"
    )

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_called_once()
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["episode"] == 4
    assert kwargs["status"] == "watching"


# ----- Library sync config: add to library -----


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
async def test_add_none_makes_no_mal_calls(
    mock_user, mal_mocks, resolves_to_mal, client
):
    user = VALID_USER | {"library_on_add": "none"}

    data = await _library_event(client, mock_user, user, action="libraryAdd")

    assert data["success"] is True
    _assert_no_mal_calls(mal_mocks)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "setting, expected_start_date",
    [("plan_to_watch", ""), ("watching", "today")],
)
@patch("app.routes.library.get_valid_user")
async def test_add_unlisted_anime_with_chosen_status(
    mock_user, setting, expected_start_date, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("")  # not listed
    user = VALID_USER | {"library_on_add": setting}

    data = await _library_event(client, mock_user, user, action="libraryAdd")

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_called_once()
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["status"] == setting
    assert kwargs["episode"] == 0
    if expected_start_date == "today":
        assert kwargs["start_date"] == date.today().strftime("%Y-%m-%d")
    else:
        assert not kwargs.get("start_date")
    assert not kwargs.get("finish_date")


@pytest.mark.asyncio
@pytest.mark.parametrize("setting", ["plan_to_watch", "watching"])
@pytest.mark.parametrize(
    "status", ["watching", "plan_to_watch", "completed", "on_hold", "dropped"]
)
@patch("app.routes.library.get_valid_user")
async def test_add_already_listed_anime_makes_no_write(
    mock_user, setting, status, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime(status)
    user = VALID_USER | {"library_on_add": setting}

    data = await _library_event(client, mock_user, user, action="libraryAdd")

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("value", _DEFAULT_LIKE_VALUES)
@patch("app.routes.library.get_valid_user")
async def test_add_default_adds_as_plan_to_watch(
    mock_user, value, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("")
    user = _with_setting("library_on_add", value, "plan_to_watch")

    data = await _library_event(client, mock_user, user, action="libraryAdd")

    assert data["success"] is True
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["status"] == "plan_to_watch"
    assert not kwargs.get("start_date")


# ----- Library sync config: remove from library -----



@pytest.mark.asyncio
@pytest.mark.parametrize("setting", ["dropped", "on_hold"])
@pytest.mark.parametrize("current_status", _LISTED_NOT_COMPLETED)
@patch("app.routes.library.get_valid_user")
async def test_remove_changes_only_status(
    mock_user, setting, current_status, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime(
        current_status, num_episodes=24, watched=7
    )
    user = VALID_USER | {"library_on_remove": setting}

    data = await _library_event(client, mock_user, user, action="libraryRemove")

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_called_once()
    _, kwargs = mal_mocks["update_watch_status"].call_args
    assert kwargs["status"] == setting
    assert kwargs["episode"] == 7
    assert not kwargs.get("start_date")
    assert not kwargs.get("finish_date")


_REMOVE_OPTIONS = ["dropped", "on_hold", "delete"]


@pytest.mark.asyncio
@pytest.mark.parametrize("setting", _REMOVE_OPTIONS)
@pytest.mark.parametrize("current_status", ["", "completed"])
@patch("app.routes.library.get_valid_user")
async def test_remove_unlisted_or_completed_entry_makes_no_write(
    mock_user, setting, current_status, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime(
        current_status, num_episodes=24, watched=24 if current_status else 0
    )
    user = VALID_USER | {"library_on_remove": setting}

    data = await _library_event(client, mock_user, user, action="libraryRemove")

    assert data["success"] is True
    mal_mocks["update_watch_status"].assert_not_called()
    mal_mocks["delete_watch_status"].assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [_MISSING, None, "garbage", "none", "completed"])
@patch("app.routes.library.get_valid_user")
async def test_remove_default_or_none_makes_no_mal_calls(
    mock_user, value, mal_mocks, resolves_to_mal, client
):
    user = _with_setting("library_on_remove", value, "none")

    data = await _library_event(client, mock_user, user, action="libraryRemove")

    assert data["success"] is True
    _assert_no_mal_calls(mal_mocks)


# ----- Library sync config: remove from library → delete from MAL -----


@pytest.mark.asyncio
@pytest.mark.parametrize("current_status", _LISTED_NOT_COMPLETED)
@patch("app.routes.library.get_valid_user")
async def test_remove_delete_deletes_mal_entry(
    mock_user, current_status, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime(
        current_status, watched=3
    )
    user = VALID_USER | {"library_on_remove": "delete"}

    data = await _library_event(client, mock_user, user, action="libraryRemove")

    assert data["success"] is True
    mal_mocks["delete_watch_status"].assert_called_once()
    _, kwargs = mal_mocks["delete_watch_status"].call_args
    assert kwargs["anime_id"] == "12345"
    assert kwargs["token"] == VALID_USER["access_token"]
    mal_mocks["update_watch_status"].assert_not_called()


def _mal_error(error_cls, code: int | None = None):
    response = MagicMock(status=code)
    if code is None:
        return error_cls(response, "error")
    return error_cls(response, "error", code)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome",
    [False, _mal_error(NotFoundError)],
    ids=["returns-false", "raises-not-found"],
)
@patch("app.routes.library.get_valid_user")
async def test_remove_delete_already_gone_counts_as_success(
    mock_user, outcome, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("watching")
    if isinstance(outcome, Exception):
        mal_mocks["delete_watch_status"].side_effect = outcome
    else:
        mal_mocks["delete_watch_status"].return_value = outcome
    user = VALID_USER | {"library_on_remove": "delete"}

    data = await _library_event(client, mock_user, user, action="libraryRemove")

    assert data["success"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        _mal_error(BadRequestError),
        _mal_error(UnauthorizedError),
        _mal_error(ForbiddenError),
        _mal_error(HTTPError, 500),
    ],
    ids=["400", "401", "403", "500"],
)
@patch("app.routes.library.get_valid_user")
async def test_remove_delete_other_mal_errors_return_failure(
    mock_user, error, mal_mocks, resolves_to_mal, client
):
    mal_mocks["get_anime_details"].return_value = _make_anime("watching")
    mal_mocks["delete_watch_status"].side_effect = error
    user = VALID_USER | {"library_on_remove": "delete"}

    data = await _library_event(client, mock_user, user, action="libraryRemove")

    assert data["success"] is False
