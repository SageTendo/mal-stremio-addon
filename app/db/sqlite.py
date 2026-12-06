import json
import sqlite3
from datetime import datetime, timedelta

from app.db import DBBackend
from config import Config


class _SQLiteBackend(DBBackend):
    _CREATE_CACHE_TABLE = """
        CREATE TABLE IF NOT EXISTS cache (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
    """

    _USER_COLUMNS = {
        "uid": "TEXT PRIMARY KEY",
        "access_token": "TEXT",
        "refresh_token": "TEXT",
        "expires_in": "INTEGER",
        "last_updated": "TEXT",
        "catalogs": "TEXT",
        "sort_watchlist": "TEXT",
        "sort_seasonal": "TEXT",
        "track_unlisted_anime": "INTEGER",
        "nsfw_enabled": "INTEGER",
        "library_on_add": "TEXT",
        "library_on_remove": "TEXT",
        "library_on_watched": "TEXT",
        "library_on_unwatched": "TEXT",
    }

    _COLS = tuple(_USER_COLUMNS)
    _CREATE_USER_TABLE = "CREATE TABLE IF NOT EXISTS users ({})".format(
        ", ".join(f"{col} {col_type}" for col, col_type in _USER_COLUMNS.items())
    )

    def __init__(self):
        self._path = Config.SQLITE_PATH
        with self._connect() as con:
            con.execute(self._CREATE_USER_TABLE)
            con.execute(self._CREATE_CACHE_TABLE)
            self._add_missing_user_columns(con)

    def _add_missing_user_columns(self, con: sqlite3.Connection) -> None:
        existing = {row["name"] for row in con.execute("PRAGMA table_info(users)")}
        for col, col_type in self._USER_COLUMNS.items():
            if col not in existing:
                con.execute(f"ALTER TABLE users ADD COLUMN {col} {col_type}")

    def _connect(self):
        con = sqlite3.connect(self._path)
        con.row_factory = sqlite3.Row
        return con

    def _deserialize_user(self, row: sqlite3.Row) -> dict:
        data = dict(row)
        if data.get("catalogs"):
            data["catalogs"] = json.loads(data["catalogs"])

        if data.get("last_updated"):
            data["last_updated"] = datetime.fromisoformat(data["last_updated"])

        data["track_unlisted_anime"] = bool(data.get("track_unlisted_anime"))
        data["nsfw_enabled"] = bool(data.get("nsfw_enabled"))
        return data

    def get_user(self, user_id: str) -> dict | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM users WHERE uid = ?", (user_id,)
            ).fetchone()
        return self._deserialize_user(row) if row else None

    def store_user(self, user_details: dict) -> bool:
        data = user_details.copy()
        uid = data.pop("id", data.get("uid"))

        if isinstance(data.get("catalogs"), list):
            data["catalogs"] = json.dumps(data["catalogs"])
        if isinstance(data.get("last_updated"), datetime):
            data["last_updated"] = data["last_updated"].isoformat()

        # Upsert only the provided columns
        cols = [col for col in self._COLS if col in data and col != "uid"]
        try:
            with self._connect() as con:
                con.execute("INSERT OR IGNORE INTO users (uid) VALUES (?)", (uid,))
                if cols:
                    assignments = ", ".join(f"{col} = ?" for col in cols)
                    con.execute(
                        f"UPDATE users SET {assignments} WHERE uid = ?",
                        [data[col] for col in cols] + [uid],
                    )
            return True
        except sqlite3.Error:
            return False

    def get_cache(self, key: str) -> dict | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT value, expires_at FROM cache WHERE key = ?", (key,)
            ).fetchone()

        if not row:
            return None
        if datetime.utcnow() > datetime.fromisoformat(row["expires_at"]):
            return None
        return json.loads(row["value"])

    def set_cache(self, key: str, value: dict, ttl_seconds: int) -> bool:
        expires_at = (datetime.utcnow() + timedelta(seconds=ttl_seconds)).isoformat()
        try:
            with self._connect() as con:
                con.execute(
                    "INSERT INTO cache (key, value, expires_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
                    "expires_at = excluded.expires_at",
                    (key, json.dumps(value), expires_at),
                )
            return True
        except sqlite3.Error:
            return False
