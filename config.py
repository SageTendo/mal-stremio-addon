import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


class Config:
    """
    Configuration class
    """

    JSON_SORT_KEYS = False
    FLASK_HOST = os.getenv("FLASK_RUN_HOST", "localhost")
    FLASK_PORT = os.getenv("FLASK_RUN_PORT", "5000")
    SECRET_KEY = os.getenv("SECRET_KEY", "this is not a secret key")
    SESSION_TYPE = os.getenv("SESSION_TYPE", "filesystem")
    SEND_FILE_MAX_AGE_DEFAULT = timedelta(days=7)
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)
    COMPRESS_ALGORITHM = ["gzip"]
    COMPRESS_BR_LEVEL = 4
    DEBUG = os.getenv("FLASK_DEBUG", False)

    # Database backend: "sqlite" (default) or "mongo"
    DB_BACKEND = os.getenv("DB_BACKEND", "sqlite")
    SQLITE_PATH = os.getenv("SQLITE_PATH", "./data/app.db")

    # MongoDB (only required when DB_BACKEND=mongo)
    MONGO_URI = os.getenv("MONGO_URI", "")
    MONGO_DB = os.getenv("MONGO_DB", "")
    MONGO_UID_MAP = os.getenv("MONGO_UID_MAP_COLLECTION", "")
    MONGO_CACHE_COLLECTION = os.getenv("MONGO_CACHE_COLLECTION", "cache")

    # Env dependent configs
    if DEBUG in ["1", True, "True"]:  # Local development
        # Pick up template edits on refresh; uvicorn's reloader only watches .py files
        TEMPLATES_AUTO_RELOAD = True
        PROTOCOL = "http"
        REDIRECT_URL = f"{FLASK_HOST}:{FLASK_PORT}"
    else:  # Production environment
        PROTOCOL = "https"
        REDIRECT_URL = f"{FLASK_HOST}"


# Directories
ROOT_DIR = Path(__file__).parent.resolve()
ANIME_MAPPING_JSON = ROOT_DIR / "data" / "anime-list-mini.json"

# Source: https://raw.githubusercontent.com/TheBeastLT/stremio-kitsu-anime/master/static/data/imdb_mapping.json
IMDB_MAPPING_JSON = ROOT_DIR / "data" / "imdb_mapping.json"
IMDB_MAPPING_SOURCE_URL = "https://raw.githubusercontent.com/TheBeastLT/stremio-kitsu-anime/master/static/data/imdb_mapping.json"

# Catalog and Meta Prefixes
MAL_ID_PREFIX = "mal:"
KITSU_ID_PREFIX = "kitsu:"
IMDB_ID_PREFIX = "tt"
TVDB_ID_PREFIX = "tvdb"
TMDB_ID_PREFIX = "tmdb"

# Cinemeta
CINEMETA_BASE_URL = os.getenv("CINEMETA_BASE_URL", "https://v3-cinemeta.strem.io")

# headers for external API requests
REQ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 6.1; Win64; x64; rv:47.0) Gecko/20100101 Firefox/47.0",
    "Content-Type": "application/json",
    "Accept": "application/json",
}

# Cache durations
DEFAULT_STALE_WHILE_REVALIDATE = 600  # 10 minutes
DEFAULT_STALE_IF_ERROR = 300  # 5 minutes
MANIFEST_DURATION = 3600 * 3  # 3 hours
CATALOG_ON_SUCCESS_DURATION = 900  # 15 minutes
CATALOG_STALE_WHILE_REVALIDATE = 300  # 5 minutes
CATALOG_STALE_IF_ERROR = 86400  # 1 day
META_ON_SUCCESS_DURATION = 43200  # 12 hours
META_ON_INVALID_DURATION = 86400  # 1 day
CONTENT_SYNC_NO_UPDATE_DURATION = 86400  # 1 day
CONTENT_SYNC_ON_INVALID_DURATION = 86400  # 1 day
CINEMETA_CACHE_TTL = 86400  # 1 day

# Addon configuration options
DEFAULT_SORT_OPTION = "list_updated_at"
SORT_OPTIONS = {
    "Last Updated": "list_updated_at",
    "Title": "anime_title",
    "Release Date": "anime_start_date",
    "Score": "list_score",
}
DEFAULT_SEASONAL_SORT_OPTION = "anime_num_list_users"
SEASONAL_SORT_OPTIONS = {
    "Score": "anime_score",
    "Popularity": "anime_num_list_users",
}

# Library sync: what each Stremio library action does on MAL. Every setting is
# stored as one of its option values; "none" means "do nothing" and is never
# stored as null (null/missing means "never set, use the default").
LIBRARY_SYNC_OPTIONS = {
    "library_on_add": {
        "Do nothing": "none",
        "Plan to Watch": "plan_to_watch",
        "Watching": "watching",
    },
    "library_on_remove": {
        "Do nothing": "none",
        "Completed": "completed",
        "Dropped": "dropped",
        "On Hold": "on_hold",
        "Remove from MAL list": "delete",
    },
    "library_on_watched": {"Do nothing": "none", "Sync progress": "sync"},
    "library_on_unwatched": {"Do nothing": "none", "Roll back progress": "rollback"},
}
LIBRARY_SYNC_DEFAULTS = {
    "library_on_add": "plan_to_watch",
    "library_on_remove": "none",
    "library_on_watched": "sync",
    "library_on_unwatched": "rollback",
}
