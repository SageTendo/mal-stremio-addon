import urllib.parse
from datetime import datetime, timedelta
from typing import Union
from unittest.mock import AsyncMock, MagicMock, patch

from mal import Anime, HTTPError, NotFoundError, UnauthorizedError
import pytest

from app.lib.content_sync import UpdateStatus


VALID_USER = {
    "access_token": "test_token",
    "refresh_token": "test_refresh",
    "expires_in": 9999999,
    "last_updated": datetime.utcnow(),
    "track_unlisted_anime": False,
}
UNLISTED_TRACKING_USER = {**VALID_USER, "track_unlisted_anime": True}
_MAL_URL = "123/player/anime/mal:12345/{extras}.json"


@pytest.fixture(autouse=True)
def mock_clear_legacy_install():
    with patch("app.routes.player.clear_legacy_install") as mock_clear:
        yield mock_clear


def _make_anime(status: str, num_episodes: int = 12, watched: int = 0) -> Anime:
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


def _extras(
    action: str, current_time: Union[float, str] = 0, duration: Union[float, str] = 6000
) -> str:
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
    mock_details.return_value = _make_anime("plan_to_watch", watched=2)

    extras = _extras("start")
    response = await client.get(f"123/player/anime/mal:12345/{extras}.json")
    assert response.status_code == 200
    data = await response.json
    assert data["success"] is True
    # Episode counter must stay at 0 (not jump to 3)
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["episode"] == 2  # existing count kept, not the current episode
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


async def _get(client, action: str, **kwargs) -> dict:
    response = await client.get(_MAL_URL.format(extras=_extras(action, **kwargs)))
    assert response.status_code == 200
    return await response.json


# ----- Non-start/stop actions -----
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action", ["pause", "unknownAction", ""], ids=["pause", "unknown", "missing"]
)
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_non_start_stop_actions_are_noop(
    mock_id, mock_sync, mock_update, action, client
):
    data = await _get(client, action, current_time=6000, duration=6000)

    assert data["success"] is True
    mock_id.assert_not_called()
    mock_sync.assert_not_called()
    mock_update.assert_not_called()


# ----- Stop path edge cases -----
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "current_time,duration", [("abc", "6000"), ("5000", "xyz"), ("5000", "0")]
)
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_with_unusable_progress_skips_sync(
    mock_id, mock_sync, mock_user, current_time, duration, client
):
    mock_id.return_value = ("12345", 3)
    mock_user.return_value = (VALID_USER, None)

    data = await _get(client, "stop", current_time=current_time, duration=duration)

    assert data["success"] is True
    mock_sync.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_passes_episode_and_unlisted_setting_to_sync(
    mock_id, mock_sync, mock_user, client
):
    mock_id.return_value = ("12345", 7)
    mock_user.return_value = (UNLISTED_TRACKING_USER, None)
    mock_sync.return_value = UpdateStatus.OK

    await _get(client, "stop", current_time=5000, duration=6000)

    mock_sync.assert_called_once()
    _, kwargs = mock_sync.call_args
    assert kwargs["anime_id"] == "12345"
    assert kwargs["episode"] == 7
    assert kwargs["sync_unlisted"] is True


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_on_final_episode_marks_series_completed(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 12)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("watching", num_episodes=12, watched=11)

    data = await _get(client, "stop", current_time=5000, duration=6000)

    assert data["success"] is True
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["status"] == "completed"
    assert kwargs["episode"] == 12


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_on_movie_marks_completed(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("plan_to_watch", num_episodes=1)

    data = await _get(client, "stop", current_time=5000, duration=6000)

    assert data["success"] is True
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["status"] == "completed"
    assert kwargs["episode"] == 1


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_on_new_episode_resumes_on_hold_to_watching(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 5)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("on_hold", num_episodes=12, watched=4)

    data = await _get(client, "stop", current_time=5000, duration=6000)

    assert data["success"] is True
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["status"] == "watching"
    assert kwargs["episode"] == 5


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_on_already_watched_on_hold_episode_skips_update(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 3)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("on_hold", num_episodes=12, watched=4)

    data = await _get(client, "stop", current_time=5000, duration=6000)

    assert data["success"] is True
    mock_update.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_on_dropped_skips_update(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 5)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("dropped", num_episodes=12, watched=4)

    data = await _get(client, "stop", current_time=5000, duration=6000)

    assert data["success"] is True
    mock_update.assert_not_called()


# ----- MAL API errors -----
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        UnauthorizedError(MagicMock(), "unauthorized"),
        HTTPError(MagicMock(), "server error", 500),
    ],
    ids=["unauthorized", "http_error"],
)
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_mal_error_returns_failure(
    mock_id, mock_sync, mock_user, error, client
):
    mock_id.return_value = ("12345", 3)
    mock_user.return_value = (VALID_USER, None)
    mock_sync.side_effect = error

    data = await _get(client, "stop", current_time=5000, duration=6000)

    assert data["success"] is False


# ----- Start path status guards -----
@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_start_unlisted_with_tracking_enabled_adds_as_watching(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (UNLISTED_TRACKING_USER, None)
    mock_details.return_value = _make_anime("")

    data = await _get(client, "start")

    assert data["success"] is True
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["status"] == "watching"
    assert kwargs["episode"] == 0


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_start_unlisted_with_tracking_disabled_skips_update(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("")

    data = await _get(client, "start")

    assert data["success"] is True
    mock_update.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_start_completed_skips_update(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("completed", watched=12)

    data = await _get(client, "start")

    assert data["success"] is True
    mock_update.assert_not_called()


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_stop_on_final_episode_of_on_hold_marks_completed(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 12)
    mock_user.return_value = (VALID_USER, None)
    mock_details.return_value = _make_anime("on_hold", num_episodes=12, watched=11)

    data = await _get(client, "stop", current_time=5000, duration=6000)

    assert data["success"] is True
    mock_update.assert_called_once()
    _, kwargs = mock_update.call_args
    assert kwargs["status"] == "completed"
    assert kwargs["episode"] == 12


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.update_watch_status", new_callable=AsyncMock)
@patch("app.services.mal_service.MalService.get_anime_details", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_start_mal_error_returns_failure(
    mock_id, mock_details, mock_update, mock_user, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)
    mock_details.side_effect = NotFoundError(MagicMock(), "not found")

    data = await _get(client, "start")

    assert data["success"] is False
    mock_update.assert_not_called()


# ----- Legacy install flag -----
@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.services.mal_service.MalService.sync_anime_status", new_callable=AsyncMock)
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_player_event_clears_legacy_install_flag(
    mock_id, mock_sync, mock_user, mock_clear_legacy_install, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = (VALID_USER, None)

    await _get(client, "stop", current_time=1000, duration=6000)

    mock_clear_legacy_install.assert_called_once_with("123")


@pytest.mark.asyncio
@patch("app.routes.player.get_valid_user")
@patch("app.routes.player.handle_content_id", new_callable=AsyncMock)
async def test_player_event_invalid_user_does_not_clear_flag(
    mock_id, mock_user, mock_clear_legacy_install, client
):
    mock_id.return_value = ("12345", 1)
    mock_user.return_value = ({}, "No user found. Please re-login to MyAnimeList.")

    await _get(client, "stop", current_time=5000, duration=6000)

    mock_clear_legacy_install.assert_not_called()
