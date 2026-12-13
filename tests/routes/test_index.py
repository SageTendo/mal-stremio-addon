import html as html_lib
import re

import pytest


def _text(html: str) -> str:
    """Visible text, including visually hidden text: no tags, scripts or styles."""
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", html)).split())


def _links(html: str) -> dict[str, str]:
    """Each link's visible text mapped to its href."""
    links = {}
    for attrs, inner in re.findall(r"<a\b([^>]*)>(.*?)</a>", html, re.S):
        href = re.search(r'href="([^"]*)"', attrs)
        text = _text(inner)
        if href and text:
            links[text] = href.group(1)
    return links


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
    text = _text(html)

    assert "Your MyAnimeList, inside Stremio" in text
    assert _links(html).get("Sign in with MyAnimeList") == "/authorization"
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
