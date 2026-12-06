import re
from unittest.mock import patch

import pytest
import pytest_asyncio

STORED_USER = {
    "uid": "123",
    "id": "123",
    "name": "tester",
    "picture": "http://example.com/me.jpg",
    "access_token": "tok",
}


@pytest.fixture
def db_user():
    """The user the configure page loads, and a mock capturing what it stores."""
    user = dict(STORED_USER)
    with (
        patch("app.routes.ui.get_user", side_effect=lambda _uid: dict(user)),
        patch("app.routes.ui.store_user", return_value=True) as mock_store,
    ):
        yield user, mock_store


@pytest_asyncio.fixture
async def logged_in(client):
    async with client.session_transaction() as sess:
        sess["user"] = {"uid": "123"}
    return client


async def _post_configure(client, form: dict):
    response = await client.post("/configure", form=form)
    assert response.status_code == 200
    return response


def _stored(mock_store) -> dict:
    mock_store.assert_called_once()
    return mock_store.call_args[0][0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "watched, unwatched",
    [("none", "none"), ("sync", "rollback"), ("none", "rollback"), ("sync", "none")],
)
async def test_post_saves_valid_watched_unwatched_settings(
    watched, unwatched, db_user, logged_in
):
    _, mock_store = db_user

    await _post_configure(
        logged_in,
        {"library_on_watched": watched, "library_on_unwatched": unwatched},
    )

    stored = _stored(mock_store)
    assert stored["library_on_watched"] == watched
    assert stored["library_on_unwatched"] == unwatched


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "form",
    [
        {},
        {"library_on_watched": "", "library_on_unwatched": ""},
        {"library_on_watched": "rollback", "library_on_unwatched": "sync"},
        {"library_on_watched": "None", "library_on_unwatched": "null"},
    ],
)
async def test_post_missing_or_invalid_settings_save_defaults(form, db_user, logged_in):
    _, mock_store = db_user

    await _post_configure(logged_in, form)

    stored = _stored(mock_store)
    assert stored["library_on_watched"] == "sync"
    assert stored["library_on_unwatched"] == "rollback"


def _selected_option(html: str, select_name: str) -> str:
    """The value of the pre-selected <option> in the named <select>."""
    select = re.search(
        rf'<select[^>]*name="{select_name}"[^>]*>(.*?)</select>', html, re.S
    )
    assert select, f"no <select name={select_name!r}> on the page"
    selected = re.findall(r'<option value="([^"]*)"\s*selected', select.group(1))
    assert len(selected) == 1, f"expected one selected option, got {selected}"
    return selected[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stored, expected",
    [
        (
            {"library_on_watched": "none", "library_on_unwatched": "none"},
            ("none", "none"),
        ),
        (
            {"library_on_watched": "sync", "library_on_unwatched": "rollback"},
            ("sync", "rollback"),
        ),
        ({}, ("sync", "rollback")),
        (
            {"library_on_watched": None, "library_on_unwatched": None},
            ("sync", "rollback"),
        ),
        (
            {"library_on_watched": "bogus", "library_on_unwatched": "bogus"},
            ("sync", "rollback"),
        ),
    ],
)
async def test_get_preselects_saved_or_default_settings(
    stored, expected, db_user, logged_in
):
    user, _ = db_user
    user |= stored

    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    assert _selected_option(html, "library_on_watched") == expected[0]
    assert _selected_option(html, "library_on_unwatched") == expected[1]


@pytest.mark.asyncio
async def test_get_explains_library_sync(db_user, logged_in):
    response = await logged_in.get("/configure")
    html = " ".join((await response.get_data(as_text=True)).split())

    assert "Library Sync" in html
    assert "applies only to playback sync" in html
    assert "only work in Stremio apps that send library events" in html
