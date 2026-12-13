import html as html_lib
import re
from html.parser import HTMLParser
from unittest.mock import patch

import pytest
import pytest_asyncio

from tests.routes.page_html import assert_one_stable_bootstrap, links, visible_text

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


async def _page_html(client) -> str:
    response = await client.get("/configure")
    assert response.status_code == 200
    return await response.get_data(as_text=True)


async def _page_text(client) -> str:
    """The configure page's visible text."""
    return visible_text(await _page_html(client))


@pytest.mark.asyncio
async def test_get_has_no_options_accordion(db_user, logged_in):
    text = await _page_text(logged_in)

    assert "Addon Options Explained" not in text


@pytest.mark.asyncio
async def test_get_explains_library_sync_and_tracking_scope(db_user, logged_in):
    text = await _page_text(logged_in)

    # Track unlisted anime: playback and Mark watched only
    assert "Applies when you play an episode and when you mark episodes watched" in text
    assert "Adding, removing and marking unwatched don't use it" in text
    # Protections, next to the actions they protect
    assert "Anime already on your MAL list are never changed" in text
    assert "Completed entries are never changed or deleted" in text
    assert "Removing never adds an anime to MAL" in text
    assert "Marking unwatched never adds an anime to MAL" in text
    # "How this works" detail
    assert "unwatching an earlier episode doesn't change MAL" in text
    assert "Dropped and On Hold keep their status" in text
    # Compatibility
    assert "needs a Stremio app that sends Library changes to the addon" in text


@pytest.mark.asyncio
async def test_get_explains_watchlist_selection(db_user, logged_in):
    text = await _page_text(logged_in)

    assert "If none are selected, only search results are available" in text
    assert "Tracking and syncing still work" in text
    assert "uninstall and reinstall the addon after changing this setting" in text


@pytest.mark.asyncio
async def test_get_labels_delete_option_as_permanent(db_user, logged_in):
    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    select = re.search(
        r'<select[^>]*name="library_on_remove"[^>]*>(.*?)</select>', html, re.S
    )
    assert select, "no library_on_remove dropdown on the page"
    option = re.search(
        r'<option value="delete"[^>]*>(.*?)</option>', select.group(1), re.S
    )
    assert option, "no delete option in the library_on_remove dropdown"
    assert " ".join(option.group(1).split()) == "Remove from MAL list (permanent)"


SWITCHES = ["track_unlisted_anime", "nsfw_enabled"]


def _switch_checked(html: str, name: str) -> bool:
    """Whether the named on/off checkbox is checked."""
    inputs = re.findall(rf'<input[^>]*name="{name}"[^>]*>', html)
    assert len(inputs) == 1, f"expected one input named {name!r}, got {inputs}"
    assert 'type="checkbox"' in inputs[0], f"{name!r} is not a checkbox"
    assert 'value="true"' in inputs[0]
    return re.search(r"\schecked\b", inputs[0]) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("name", SWITCHES)
async def test_get_checks_switch_saved_on(name, db_user, logged_in):
    user, _ = db_user
    user[name] = True

    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    assert _switch_checked(html, name)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", SWITCHES)
@pytest.mark.parametrize("stored_value", ["missing", False, None])
async def test_get_leaves_switch_unchecked_when_off_or_unset(
    name, stored_value, db_user, logged_in
):
    user, _ = db_user
    if stored_value != "missing":
        user[name] = stored_value

    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    assert not _switch_checked(html, name)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", SWITCHES)
async def test_post_checked_switch_saves_true(name, db_user, logged_in):
    _, mock_store = db_user

    await _post_configure(logged_in, {name: "true"})

    assert _stored(mock_store)[name] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("name", SWITCHES)
async def test_post_unchecked_switch_saves_false(name, db_user, logged_in):
    user, mock_store = db_user
    user[name] = True  # was on; an unchecked box submits nothing

    await _post_configure(logged_in, {})

    assert _stored(mock_store)[name] is False


@pytest.mark.asyncio
async def test_get_has_one_save_settings_button(db_user, logged_in):
    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    form = re.search(r"<form\b.*?</form>", html, re.S)
    assert form, "no form on the page"
    submits = re.findall(
        r'<button[^>]*type="submit"[^>]*>(.*?)</button>', form.group(0), re.S
    )
    assert [" ".join(label.split()) for label in submits] == ["Save settings"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "select_name, default",
    [("sort_watchlist", "list_updated_at"), ("sort_seasonal", "anime_num_list_users")],
)
async def test_get_preselects_default_sort_when_unset(
    select_name, default, db_user, logged_in
):
    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    assert _selected_option(html, select_name) == default


@pytest.mark.asyncio
async def test_header_shows_account_name_and_actions(db_user, logged_in):
    html = await _page_html(logged_in)
    text = visible_text(html)

    assert "tester" in text
    assert "Connected to MyAnimeList" in text
    assert links(html).get("Refresh token") == "/refresh"
    assert links(html).get("Log out") == "/logout"


@pytest.mark.asyncio
async def test_header_falls_back_for_user_without_name_or_picture(db_user, logged_in):
    user, _ = db_user
    del user["name"]
    del user["picture"]

    html = await _page_html(logged_in)

    assert "MAL user 123" in visible_text(html)
    assert not re.search(r'<img\b[^>]*src="(None)?"', html)


@pytest.mark.asyncio
async def test_get_shows_heading_and_sections(db_user, logged_in):
    text = await _page_text(logged_in)

    assert (
        "Configure MAL-Stremio Choose what the addon shows in Stremio "
        "and how it updates your MyAnimeList." in text
    )
    for title, subtitle in [
        ("Discovery & Display", "What appears in Stremio, and in what order."),
        ("Playback Tracking", "What happens when you watch an episode."),
        ("Library Sync", "What your Stremio Library does on MyAnimeList."),
    ]:
        assert f"{title} {subtitle}" in text, title


WATCHLISTS = [
    "plan_to_watch",
    "watching",
    "completed",
    "on_hold",
    "dropped",
    "seasonal",
]


class _FormDefaults(HTMLParser):
    """What a browser submits for the page's first <form> when nothing is changed."""

    def __init__(self):
        super().__init__()
        self.fields: list[tuple[str, str]] = []
        self._in_form = False
        self._form_done = False
        self._select: str | None = None
        self._select_value: str | None = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form" and not self._form_done:
            self._in_form = True
        if not self._in_form or "disabled" in attributes:
            return
        if tag == "input" and attributes.get("name"):
            kind = attributes.get("type", "text")
            if kind in ("checkbox", "radio"):
                if "checked" in attributes:
                    self.fields.append(
                        (attributes["name"], attributes.get("value", "on"))
                    )
            elif kind not in ("submit", "button", "reset"):
                self.fields.append((attributes["name"], attributes.get("value", "")))
        elif tag == "select" and attributes.get("name"):
            self._select, self._select_value = attributes["name"], None
        elif tag == "option" and self._select is not None:
            if self._select_value is None or "selected" in attributes:
                self._select_value = attributes.get("value", "")

    def handle_endtag(self, tag):
        if tag == "select" and self._select is not None:
            if self._select_value is not None:
                self.fields.append((self._select, self._select_value))
            self._select = None
        elif tag == "form" and self._in_form:
            self._in_form, self._form_done = False, True


async def _submit_unchanged(client) -> None:
    response = await client.get("/configure")
    parser = _FormDefaults()
    parser.feed(await response.get_data(as_text=True))
    response = await client.post("/configure", form=parser.fields)
    assert response.status_code == 200


CONFIGURED_SETTINGS = {
    "catalogs": ["watching", "seasonal"],
    "sort_watchlist": "anime_title",
    "sort_seasonal": "anime_score",
    "nsfw_enabled": True,
    "track_unlisted_anime": False,
    "library_on_add": "watching",
    "library_on_remove": "delete",
    "library_on_watched": "none",
    "library_on_unwatched": "none",
}


@pytest.mark.asyncio
async def test_unchanged_form_saves_the_settings_it_loaded(db_user, logged_in):
    user, mock_store = db_user
    user |= CONFIGURED_SETTINGS

    await _submit_unchanged(logged_in)

    stored = _stored(mock_store)
    for setting, value in CONFIGURED_SETTINGS.items():
        assert stored[setting] == value, setting


@pytest.mark.asyncio
async def test_unchanged_form_saves_defaults_for_a_new_user(db_user, logged_in):
    _, mock_store = db_user

    await _submit_unchanged(logged_in)

    stored = _stored(mock_store)
    assert stored["catalogs"] == WATCHLISTS
    assert stored["sort_watchlist"] == "list_updated_at"
    assert stored["sort_seasonal"] == "anime_num_list_users"
    assert stored["nsfw_enabled"] is False
    assert stored["track_unlisted_anime"] is False
    for setting, default in SPEC_DEFAULTS.items():
        assert stored[setting] == default, setting


def _checked_watchlists(html: str) -> list[str]:
    """The watchlists whose include_* checkbox is checked."""
    checked = []
    for key in WATCHLISTS:
        inputs = re.findall(rf'<input[^>]*name="include_{key}"[^>]*>', html)
        assert len(inputs) == 1, f"expected one include_{key} input, got {inputs}"
        assert 'type="checkbox"' in inputs[0]
        if re.search(r"\schecked\b", inputs[0]):
            checked.append(key)
    return checked


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "saved, expected",
    [
        ("missing", WATCHLISTS),
        (None, WATCHLISTS),
        (["watching", "seasonal"], ["watching", "seasonal"]),
        (["completed"], ["completed"]),
        ([], []),
    ],
)
async def test_get_checks_saved_watchlists(saved, expected, db_user, logged_in):
    user, _ = db_user
    if saved != "missing":
        user["catalogs"] = saved

    response = await logged_in.get("/configure")

    assert _checked_watchlists(await response.get_data(as_text=True)) == expected


def _label_for(html: str, control_id: str) -> str:
    """The visible text of the <label> attached to a control."""
    labels = re.findall(
        rf'<label[^>]*for="{control_id}"[^>]*>(.*?)</label>', html, re.S
    )
    assert len(labels) == 1, f"expected one label for {control_id!r}, got {labels}"
    text = re.sub(r"<[^>]+>", " ", labels[0])
    return " ".join(html_lib.unescape(text).split())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "setting, when",
    [
        ("library_on_add", "When you add an anime to your Stremio Library"),
        ("library_on_remove", "When you remove an anime from your Stremio Library"),
        ("library_on_watched", "When you mark episodes or a series as watched"),
        ("library_on_unwatched", "When you mark episodes or a series as unwatched"),
    ],
)
async def test_library_sync_dropdowns_are_labelled_with_when_sentence(
    setting, when, db_user, logged_in
):
    response = await logged_in.get("/configure")

    assert _label_for(await response.get_data(as_text=True), setting) == when


@pytest.mark.asyncio
async def test_install_section_offers_manifest_url_and_open_in_stremio(
    db_user, logged_in
):
    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    manifest = re.search(r'value="(https?://([^"]+)/123/manifest\.json)"', html)
    assert manifest, "manifest URL not on the page"
    address = manifest.group(1).split("://", 1)[1]
    assert links(html).get("Open in Stremio") == f"stremio://{address}"


@pytest.mark.asyncio
async def test_no_content_note_links_to_refresh_token(db_user, logged_in):
    response = await logged_in.get("/configure")
    html = await response.get_data(as_text=True)

    note = re.search(r"No content showing\?(.*?)</p>", html, re.S | re.I)
    assert note, "no 'No content showing?' note on the page"
    assert links(note.group(1)).get("Refresh token") == "/refresh"


@pytest.mark.asyncio
async def test_configure_page_does_not_alert(db_user, logged_in):
    response = await logged_in.get("/configure")

    assert "alert(" not in await response.get_data(as_text=True)


@pytest.mark.asyncio
async def test_configure_page_loads_one_stable_bootstrap(db_user, logged_in):
    assert_one_stable_bootstrap(await _page_html(logged_in))
