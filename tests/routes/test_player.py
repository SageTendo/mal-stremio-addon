import urllib.parse
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

from mal import Anime
import pytest

from app.lib.content_sync import UpdateStatus


VALID_USER = {
    "access_token": "test_token",
    "refresh_token": "test_refresh",
    "expires_in": 9999999,
    "last_updated": datetime.utcnow(),
    "track_unlisted_anime": False,
}


def _make_anime(status: str) -> Anime:
    my_list_status = {"status": status, "num_episodes_watched": 0} if status else None
    return Anime(
        {
            "id": "12345",
            "title": {"english": "Test Anime", "japanese": "テスト", "synonyms": []},
            "num_episodes": 12,
            "my_list_status": my_list_status,
        }
    )


def _extras(action: str, current_time: float = 0, duration: float = 6000) -> str:
    raw = f"action={action}&currentTime={current_time}&duration={duration}"
    return urllib.parse.quote(raw, safe="")


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_at_threshold_calls_sync(mock_id, mock_sync, mock_user, client):
    mock_id.return_value = ("12345", 3)
    mock_user.return_value = (VALID_USER, None)
    mock_sync.return_value = UpdateStatus.OK

    extras = _extras("stop", current_time=4800, duration=6000)  # exactly 80%
    response = await client.get(f"123/player/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_sync.assert_called_once()


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_above_threshold_calls_sync(mock_id, mock_sync, mock_user, client):
    mock_id.return_value = ("12345", 3)
    mock_user.return_value = (VALID_USER, None)
    mock_sync.return_value = UpdateStatus.OK

    extras = _extras("stop", current_time=5500, duration=6000)  # ~91.7%
    response = await client.get(f"123/player/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_sync.assert_called_once()


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_below_threshold_skips_sync(mock_id, mock_sync, mock_user, client):
    mock_id.return_value = ("12345", 3)
    mock_user.return_value = (VALID_USER, None)

    extras = _extras("stop", current_time=100, duration=6000)  # ~1.7%
    response = await client.get(f"123/player/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_sync.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_start_plan_to_watch_calls_update_without_advancing_episode(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 3)  # user is on episode 3
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("plan_to_watch")  # 0 episodes watched

    extras = _extras("start")
    response = await client.get(f"123/player/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    # Episode counter must stay at 0 (not jump to 3)
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["episode"] == 0
    assert kwargs["status"] == "watching"


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_start_already_watching_skips_update(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 2)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("watching")

    extras = _extras("start")
    response = await client.get(f"123/player/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_update.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_start_on_hold_skips_update(mock_id, mock_details, mock_update, mock_user, client):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("on_hold")

    extras = _extras("start")
    response = await client.get(f"123/player/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_update.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_start_dropped_skips_update(mock_id, mock_details, mock_update, mock_user, client):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("dropped")

    extras = _extras("start")
    response = await client.get(f"123/player/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    mock_update.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_invalid_content_id_returns_failure(mock_id, client):
    mock_id.return_value = (None, -1)

    extras = _extras("stop", current_time=5000, duration=6000)
    response = await client.get(f"123/player/anime/mal:invalid/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_invalid_user_returns_failure(mock_id, mock_user, client):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = ({}, "No user found. Please re-login to MyAnimeList.")

    extras = _extras("stop", current_time=5000, duration=6000)
    response = await client.get(f"123/player/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is False
