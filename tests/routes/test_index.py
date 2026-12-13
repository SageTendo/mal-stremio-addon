import re

import pytest

from tests.routes.page_html import assert_one_stable_bootstrap, links, visible_text


@pytest.mark.asyncio
async def test_signed_out_index_has_no_account_menu(client):
    response = await client.get("/")
    html = await response.get_data(as_text=True)

    assert response.status_code == 200
    assert not re.search(r'href="/refresh"', html)
    assert not re.search(r'href="/logout"', html)
    assert "Connected to MyAnimeList" not in html


@pytest.mark.asyncio
async def test_index_does_not_alert(client):
    response = await client.get("/")

    assert "alert(" not in await response.get_data(as_text=True)


@pytest.mark.asyncio
async def test_signed_out_index_explains_and_offers_sign_in(client):
    response = await client.get("/")
    html = await response.get_data(as_text=True)
    text = visible_text(html)

    assert "Your MyAnimeList, inside Stremio" in text
    assert links(html).get("Sign in with MyAnimeList") == "/authorization"
    for row in [
        "Watching an episode Plan to Watch becomes Watching",
        "Watching a movie Plan to Watch becomes Completed",
        "Watching an episode Watching becomes Progress updated; "
        "the last episode marks Completed",
        "Watching an episode On Hold becomes Watching",
    ]:
        assert row in text
    assert "the addon marks progress when subtitles are requested" in text
    assert "Your MyAnimeList session may have expired. Sign in again above." in text


@pytest.mark.asyncio
async def test_signed_in_index_redirects_to_configure(client):
    async with client.session_transaction() as sess:
        sess["user"] = {"uid": "123"}

    response = await client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/configure")


@pytest.mark.asyncio
async def test_index_loads_one_stable_bootstrap(client):
    response = await client.get("/")

    assert_one_stable_bootstrap(await response.get_data(as_text=True))
