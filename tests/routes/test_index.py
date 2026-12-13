import re

import pytest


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
