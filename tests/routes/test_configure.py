import html as html_lib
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


# Allowed values and defaults from the spec, kept independent of config.py so a
# wrong config value fails these tests instead of passing by construction.
SPEC_SETTINGS = {
    "library_on_add": (["none", "plan_to_watch", "watching"], "plan_to_watch"),
    "library_on_remove": (
        ["none", "dropped", "on_hold", "delete"],
        "none",
    ),
    "library_on_watched": (["none", "sync"], "sync"),
    "library_on_unwatched": (["none", "rollback"], "rollback"),
}
SPEC_DEFAULTS = {setting: default for setting, (_, default) in SPEC_SETTINGS.items()}
VALID_CHOICES = [
    (setting, value)
    for setting, (values, _) in SPEC_SETTINGS.items()
    for value in values
]


@pytest.mark.asyncio
@pytest.mark.parametrize("setting, value", VALID_CHOICES)
async def test_post_saves_valid_setting(setting, value, db_user, logged_in):
    _, mock_store = db_user

    await _post_configure(logged_in, {setting: value})

    stored = _stored(mock_store)
    assert stored[setting] == value
    # "Do nothing" is the literal string "none", never null or missing
    assert isinstance(stored[setting], str)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_value", [None, "", "None", "null", "bogus"])
async def test_post_missing_or_invalid_settings_save_defaults(
    bad_value, db_user, logged_in
):
    _, mock_store = db_user
    form = {} if bad_value is None else dict.fromkeys(SPEC_SETTINGS, bad_value)

    await _post_configure(logged_in, form)

    stored = _stored(mock_store)
    for setting, default in SPEC_DEFAULTS.items():
        assert stored[setting] == default, setting


@pytest.mark.asyncio
async def test_post_rejects_values_from_other_settings(db_user, logged_in):
    _, mock_store = db_user

    await _post_configure(
        logged_in,
        {
            "library_on_add": "sync",
            "library_on_remove": "watching",
            "library_on_watched": "rollback",
            "library_on_unwatched": "watching",
        },
    )

    stored = _stored(mock_store)
    for setting, default in SPEC_DEFAULTS.items():
        assert stored[setting] == default, setting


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
@pytest.mark.parametrize("setting, value", VALID_CHOICES)
async def test_get_preselects_saved_setting(setting, value, db_user, logged_in):
    user, _ = db_user
    user[setting] = value

    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    assert _selected_option(html, setting) == value


@pytest.mark.asyncio
@pytest.mark.parametrize("stored_value", ["missing", None, "bogus"])
async def test_get_preselects_default_for_unset_settings(
    stored_value, db_user, logged_in
):
    user, _ = db_user
    if stored_value != "missing":
        user |= dict.fromkeys(SPEC_SETTINGS, stored_value)

    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    for setting, default in SPEC_DEFAULTS.items():
        assert _selected_option(html, setting) == default, setting


@pytest.mark.asyncio
async def test_get_explains_library_sync(db_user, logged_in):
    response = await logged_in.get("/configure")
    html = html_lib.unescape(" ".join((await response.get_data(as_text=True)).split()))

    assert "Library Sync" in html
    assert "Library actions above" not in html
    assert "Library Sync actions ignore this setting" not in html
    assert (
        "<b>Track unlisted anime</b> applies when you play an episode and when you"
        " mark episodes or a series as watched"
    ) in html
    assert (
        "If the anime isn't on your MAL list, it's only added when"
        " <b>Track unlisted anime</b> is on"
    ) in html
    assert "requires a Stremio app that supports sending Library changes" in html
    assert "Adding an anime never changes an entry that's already on your MAL list" in html
    assert (
        "never changes or deletes an entry that's already marked <em>Completed</em>"
        in html
    )
    assert "Removing an anime from Stremio never adds it to MAL" in html
    assert (
        "Marking an anime unwatched never changes an entry that's already marked"
        " <em>Completed</em> on MAL, and never adds it to MAL"
    ) in html
    assert "unwatching an earlier episode doesn't change your MAL list" in html
    assert "<em>Dropped</em> and <em>On Hold</em> entries keep their status" in html


@pytest.mark.asyncio
async def test_get_has_delete_confirmation_dialog(db_user, logged_in):
    response = await logged_in.get("/configure")
    html = " ".join((await response.get_data(as_text=True)).split())

    assert 'id="confirmDeleteModal"' in html
    assert "deleted from MyAnimeList permanently, including its score and dates" in html
    assert "Completed entries are never deleted" in html


def _hint(html: str, setting: str) -> str:
    """The text of the hint shown under a library sync dropdown."""
    hint = re.search(rf'<div[^>]*id="{setting}_hint"[^>]*>(.*?)</div>', html, re.S)
    assert hint, f"no hint for {setting!r} on the page"
    return html_lib.unescape(" ".join(hint.group(1).split()))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "setting, value, expected",
    [
        ("library_on_add", "watching", "Adds it to your Watching list"),
        ("library_on_add", "none", "Your MAL list isn't touched"),
        ("library_on_remove", "delete", "Deletes the MAL entry permanently"),
        ("library_on_remove", "on_hold", "Sets it to On Hold"),
        (
            "library_on_watched",
            "sync",
            "Anime not on your MAL list are only added if Track unlisted anime is on",
        ),
        (
            "library_on_unwatched",
            "rollback",
            "Sets your MAL progress back to before that episode, if it's the latest",
        ),
    ],
)
async def test_get_shows_hint_for_selected_option(
    setting, value, expected, db_user, logged_in
):
    user, _ = db_user
    user[setting] = value

    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    assert expected in _hint(html, setting)


@pytest.mark.asyncio
async def test_post_completed_remove_option_is_no_longer_accepted(db_user, logged_in):
    _, mock_store = db_user

    await _post_configure(logged_in, {"library_on_remove": "completed"})

    assert _stored(mock_store)["library_on_remove"] == "none"


@pytest.mark.asyncio
async def test_get_has_no_completed_remove_option(db_user, logged_in):
    user, _ = db_user
    user["library_on_remove"] = "completed"  # saved before the option was removed

    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    select = re.search(
        r'<select[^>]*name="library_on_remove"[^>]*>(.*?)</select>', html, re.S
    )
    assert select, "no library_on_remove dropdown on the page"
    assert 'value="completed"' not in select.group(1)
    assert _selected_option(html, "library_on_remove") == "none"
