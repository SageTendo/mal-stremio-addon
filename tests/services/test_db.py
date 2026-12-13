import datetime
import re
import sqlite3
from unittest.mock import AsyncMock, patch

import mongomock
import pytest
from mal import Anime

from app.db.mongo import _MongoBackend
from app.db.sqlite import _SQLiteBackend
from app.services.db import get_user, get_valid_user, store_user
from config import Config


# ── Backend fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def sqlite_backend(tmp_path):
    with patch.object(Config, "SQLITE_PATH", str(tmp_path / "test.db")):
        yield _SQLiteBackend()


@pytest.fixture
def mongo_backend():
    with patch("pymongo.MongoClient", mongomock.MongoClient), \
         patch.object(Config, "MONGO_URI", "mongodb://localhost/"), \
         patch.object(Config, "MONGO_DB", "testdb"), \
         patch.object(Config, "MONGO_UID_MAP", "users"):
        yield _MongoBackend()


@pytest.fixture(params=["sqlite", "mongo"])
def backend(request, sqlite_backend, mongo_backend):
    return sqlite_backend if request.param == "sqlite" else mongo_backend


# ── Backend-level tests (run against both SQLite and Mongo) ───────────────────

def test_backend_store_new_user(backend):
    assert backend.store_user({"id": "123"}) is True
    user = backend.get_user("123")
    assert user is not None
    assert user["uid"] == "123"


def test_backend_update_user(backend):
    backend.store_user({"id": "123"})
    assert backend.store_user({"id": "123", "access_token": "tok"}) is True
    user = backend.get_user("123")
    assert user["access_token"] == "tok"


def test_backend_partial_update_keeps_other_fields(backend):
    backend.store_user(
        {
            "id": "123",
            "access_token": "old-access",
            "refresh_token": "old-refresh",
            "catalogs": ["watching", "completed"],
            "sort_watchlist": "anime_title",
            "track_unlisted_anime": True,
            "nsfw_enabled": True,
        }
    )

    # Same shape as the token-only update stored by the /refresh route
    assert backend.store_user(
        {
            "id": "123",
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "expires_in": 3600,
            "last_updated": datetime.datetime.utcnow(),
        }
    )

    user = backend.get_user("123")
    assert user["access_token"] == "new-access"
    assert user["refresh_token"] == "new-refresh"
    assert user["catalogs"] == ["watching", "completed"]
    assert user["sort_watchlist"] == "anime_title"
    assert user["track_unlisted_anime"] is True
    assert user["nsfw_enabled"] is True


def test_backend_store_existing_user_with_only_id(backend):
    backend.store_user({"id": "123", "access_token": "tok"})
    assert backend.store_user({"id": "123"}) is True
    assert backend.get_user("123")["access_token"] == "tok"


def test_backend_round_trips_every_user_field(backend):
    user = {
        "id": "123",
        "access_token": "access",
        "refresh_token": "refresh",
        "expires_in": 3600,
        "last_updated": datetime.datetime(2026, 1, 1, 12, 0, 0),
        "catalogs": ["watching", "completed"],
        "sort_watchlist": "anime_title",
        "sort_seasonal": "anime_score",
        "track_unlisted_anime": True,
        "nsfw_enabled": True,
    }
    assert backend.store_user(user) is True

    stored = backend.get_user("123")
    for field, value in user.items():
        if field != "id":
            assert stored[field] == value, field


def test_backend_get_nonexistent_user(backend):
    assert backend.get_user("nonexistent") is None


# ── Cache tests (run against both SQLite and Mongo) ────────────────────────────

def test_cache_miss(backend):
    assert backend.get_cache("missing-key") is None


def test_cache_hit(backend):
    assert backend.set_cache("key", {"a": 1}, 3600) is True
    assert backend.get_cache("key") == {"a": 1}


def test_cache_overwrite(backend):
    backend.set_cache("key", {"a": 1}, 3600)
    backend.set_cache("key", {"a": 2}, 3600)
    assert backend.get_cache("key") == {"a": 2}


def test_cache_expiry(backend):
    backend.set_cache("key", {"a": 1}, -1)
    assert backend.get_cache("key") is None


# ── SQLite schema migration tests ─────────────────────────────────────────────

# The users table as it existed before sort_seasonal was added. Kept verbatim so
# the migration is tested against a real pre-existing database shape.
_LEGACY_USERS_TABLE = """
    CREATE TABLE users (
        uid TEXT PRIMARY KEY,
        access_token TEXT,
        refresh_token TEXT,
        expires_in INTEGER,
        last_updated TEXT,
        catalogs TEXT,
        sort_watchlist TEXT,
        track_unlisted_anime INTEGER,
        nsfw_enabled INTEGER
    )
"""


def _user_table_columns(db_path) -> list[str]:
    with sqlite3.connect(db_path) as con:
        return [row[1] for row in con.execute("PRAGMA table_info(users)")]


@pytest.fixture
def legacy_db_path(tmp_path):
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as con:
        con.execute(_LEGACY_USERS_TABLE)
        con.execute(
            "INSERT INTO users (uid, access_token, catalogs, sort_watchlist, "
            "track_unlisted_anime, nsfw_enabled) VALUES (?, ?, ?, ?, ?, ?)",
            ("123", "tok", '["watching"]', "anime_title", 1, 1),
        )
    con.close()
    return db_path


def _open_backend(db_path) -> _SQLiteBackend:
    with patch.object(Config, "SQLITE_PATH", str(db_path)):
        return _SQLiteBackend()


def test_sqlite_new_db_has_all_user_columns(tmp_path):
    db_path = tmp_path / "new.db"
    _open_backend(db_path)
    assert _user_table_columns(db_path) == list(_SQLiteBackend._USER_COLUMNS)


def test_sqlite_adds_missing_columns_to_existing_db(legacy_db_path):
    assert "sort_seasonal" not in _user_table_columns(legacy_db_path)

    _open_backend(legacy_db_path)

    assert set(_user_table_columns(legacy_db_path)) == set(
        _SQLiteBackend._USER_COLUMNS
    )


def test_sqlite_migration_keeps_existing_users(legacy_db_path):
    backend = _open_backend(legacy_db_path)

    user = backend.get_user("123")
    assert user["access_token"] == "tok"
    assert user["catalogs"] == ["watching"]
    assert user["sort_watchlist"] == "anime_title"
    assert user["track_unlisted_anime"] is True
    assert user["nsfw_enabled"] is True
    assert user["sort_seasonal"] is None


def test_sqlite_migrated_db_stores_new_column(legacy_db_path):
    backend = _open_backend(legacy_db_path)

    assert backend.store_user({"id": "123", "sort_seasonal": "anime_score"})

    user = backend.get_user("123")
    assert user["sort_seasonal"] == "anime_score"
    assert user["sort_watchlist"] == "anime_title"


def test_sqlite_migration_is_idempotent(legacy_db_path):
    _open_backend(legacy_db_path)
    columns = _user_table_columns(legacy_db_path)

    # Reopening an already-migrated database must not try to re-add columns
    _open_backend(legacy_db_path)

    assert _user_table_columns(legacy_db_path) == columns


# ── Service-layer tests (mock db_backend) ─────────────────────────────────────

@patch("app.services.db.db_backend")
def test_store_new_user(mock_backend):
    mock_backend.store_user.return_value = True
    result = store_user({"id": "123", "uid": "123"})
    mock_backend.store_user.assert_called_once_with({"id": "123", "uid": "123"})
    assert result is True


@patch("app.services.db.db_backend")
def test_get_user(mock_backend):
    mock_backend.get_user.return_value = None
    assert get_user("123") is None

    mock_backend.get_user.return_value = {"uid": "123"}
    assert get_user("123") == {"uid": "123"}

    mock_backend.get_user.return_value = {"uid": "123", "access_token": "abc"}
    assert get_user("123") == {"uid": "123", "access_token": "abc"}

    mock_backend.get_user.return_value = {
        "uid": "123",
        "access_token": "abc",
        "track_unlisted_anime": True,
    }
    assert get_user("123") == {
        "uid": "123",
        "access_token": "abc",
        "track_unlisted_anime": True,
    }


@patch("app.services.db.get_user")
def test_valid_user(mock_get_user):
    now = datetime.datetime.utcnow()
    mock_get_user.return_value = {
        "uid": "123",
        "access_token": "123",
        "refresh_token": "123",
        "expires_in": 3600,
        "last_updated": now,
    }
    user, error = get_valid_user("123")
    assert error is None
    assert user is not None


@patch("app.services.db.get_user")
def test_invalid_user(mock_get_user):
    mock_get_user.return_value = None
    user, error = get_valid_user("123")
    assert error == "No user found. Please re-login to MyAnimeList."
    assert not user


@patch("app.services.db.get_user")
def test_invalid_mal_session(mock_get_user):
    mock_get_user.return_value = {
        "uid": "123",
        "access_token": "123",
        "refresh_token": "123",
        "expires_in": 3600,
    }
    user, error = get_valid_user("123")
    assert error == "Invalid MAL session. Please refresh or login again."
    assert not user


@patch("app.services.db.get_user")
def test_invalid_mal_session_expired(mock_get_user):
    mock_get_user.return_value = {
        "uid": "123",
        "access_token": "123",
        "refresh_token": "123",
        "expires_in": 3600,
        "last_updated": datetime.datetime.utcnow() - datetime.timedelta(seconds=3601),
    }
    user, error = get_valid_user("123")
    assert error == "MAL session expired. Please refresh or login again."
    assert not user


# ── Library sync settings ─────────────────────────────────────────────────────

_LIBRARY_SETTINGS = {
    "library_on_add": "none",
    "library_on_remove": "dropped",
    "library_on_watched": "none",
    "library_on_unwatched": "none",
}


def test_backend_round_trips_library_settings(backend):
    assert backend.store_user({"id": "123", **_LIBRARY_SETTINGS}) is True

    stored = backend.get_user("123")
    for field, value in _LIBRARY_SETTINGS.items():
        assert stored[field] == value, field


def test_backend_token_refresh_keeps_library_settings(backend):
    backend.store_user({"id": "123", "access_token": "old", **_LIBRARY_SETTINGS})

    # Same shape as the token-only update stored by the /refresh route
    assert backend.store_user(
        {
            "id": "123",
            "access_token": "new",
            "refresh_token": "new-refresh",
            "expires_in": 3600,
            "last_updated": datetime.datetime.utcnow(),
        }
    )

    stored = backend.get_user("123")
    assert stored["access_token"] == "new"
    for field, value in _LIBRARY_SETTINGS.items():
        assert stored[field] == value, field


def test_sqlite_migration_adds_library_settings_as_null(legacy_db_path):
    for field in _LIBRARY_SETTINGS:
        assert field not in _user_table_columns(legacy_db_path)

    backend = _open_backend(legacy_db_path)

    user = backend.get_user("123")
    for field in _LIBRARY_SETTINGS:
        assert field in _user_table_columns(legacy_db_path)
        assert user[field] is None, field


@pytest.mark.asyncio
async def test_sqlite_migrated_user_resolves_to_default_library_settings(
    legacy_db_path, client
):
    backend = _open_backend(legacy_db_path)
    backend.store_user(
        {
            "id": "123",
            "name": "tester",
            "picture": "",
            "refresh_token": "refresh",
            "expires_in": 9999999,
            "last_updated": datetime.datetime.utcnow(),
        }
    )
    migrated_user = backend.get_user("123")
    assert migrated_user["library_on_add"] is None

    # Config page pre-selects the defaults
    with patch("app.routes.ui.get_user", return_value=migrated_user):
        async with client.session_transaction() as sess:
            sess["user"] = {"uid": "123"}
        html = await (await client.get("/configure")).get_data(as_text=True)
    for setting, default in [
        ("library_on_add", "plan_to_watch"),
        ("library_on_remove", "none"),
        ("library_on_watched", "sync"),
        ("library_on_unwatched", "rollback"),
    ]:
        assert re.search(
            rf'name="{setting}"(?:(?!</select>).)*<option value="{default}"\s*selected',
            html,
            re.S,
        ), setting

    # Library route adds as Plan to Watch, like today
    unlisted = Anime({"id": "12345", "num_episodes": 12, "my_list_status": None})
    with (
        patch("app.services.db.get_user", return_value=migrated_user),
        patch(
            "app.services.mal_service.MalService.get_anime_details",
            new_callable=AsyncMock,
            return_value=unlisted,
        ),
        patch(
            "app.services.mal_service.MalService.update_watch_status",
            new_callable=AsyncMock,
        ) as mock_update,
    ):
        response = await client.get("/123/library/anime/mal:12345/action=libraryAdd.json")

    assert (await response.json)["success"] is True
    assert mock_update.call_args.kwargs["status"] == "plan_to_watch"
