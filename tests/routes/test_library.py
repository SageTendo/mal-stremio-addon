import urllib.parse
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from mal import Anime

from app.lib.content_sync import UpdateStatus

VALID_USER = {
    "access_token": "test_token",
    "refresh_token": "test_refresh",
    "expires_in": 9999999,
    "last_updated": datetime.now(timezone.utc).replace(tzinfo=None),
    "track_unlisted_anime": False,
}


def _make_anime(status: str = "", num_episodes: int | None = 12) -> Anime:
    my_list_status = {"status": status, "num_episodes_watched": 0} if status else None
    return Anime(
        {
            "id": "12345",
            "title": {"english": "Test Anime", "japanese": "テスト", "synonyms": []},
            "num_episodes": num_episodes,
            "my_list_status": my_list_status,
        }
    )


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
@patch("app.routes.library.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_watched_single_video_id_calls_sync(
    mock_id, mock_sync, mock_user, client
):
    mock_id.return_value = ("12345", 5)
    mock_user.return_value = (VALID_USER, None)
    mock_sync.return_value = UpdateStatus.OK

    extras = _extras(action="watched", videoId="mal:12345:5")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_sync.assert_called_once()
    _, kwargs = mock_sync.call_args
    assert kwargs["episode"] == 5
    assert kwargs["sync_unlisted"] is True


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


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch(
    "app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock
)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_unwatched_no_video_id_resets_to_plan_to_watch(
    mock_id, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)

    extras = _extras(action="unwatched")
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
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_unwatched_single_video_id_decrements_episode(
    mock_id, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 5)
    mock_user.return_value = (VALID_USER, None)

    extras = _extras(action="unwatched", videoId="mal:12345:5")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["episode"] == 4
    assert kwargs["status"] == "watching"


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch(
    "app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock
)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_unwatched_batch_video_ids_uses_first(
    mock_id, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 3)
    mock_user.return_value = (VALID_USER, None)

    extras = _extras(action="unwatched", videoId="mal:12345:3,mal:12345:4,mal:12345:5")
    response = await client.get(f"123/library/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_id.assert_called_once()
    called_id = mock_id.call_args[0][0]
    assert called_id == "mal:12345:3"
    _, kwargs = mock_update.call_args
    assert kwargs["episode"] == 2
    assert kwargs["status"] == "watching"


@pytest.mark.asyncio
@patch("app.routes.library.get_valid_user")
@patch(
    "app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock
)
@patch("app.routes.library.handle_content_id", new_callable=AsyncMock)
async def test_unwatched_episode_one_sets_plan_to_watch(
    mock_id, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)

    extras = _extras(action="unwatched", videoId="mal:12345:1")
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
