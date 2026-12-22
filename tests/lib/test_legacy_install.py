from unittest.mock import patch

import pytest

import config
from app.lib.legacy_install import (
    clear_legacy_install,
    is_legacy_install,
    mark_legacy_install,
)


@pytest.fixture
def fake_cache():
    store: dict = {}
    ttls: dict = {}

    def _set(key, value, ttl_seconds):
        store[key] = value
        ttls[key] = ttl_seconds
        return True

    with (
        patch("app.lib.legacy_install.get_cache", side_effect=store.get),
        patch("app.lib.legacy_install.set_cache", side_effect=_set) as mock_set,
    ):
        yield store, ttls, mock_set


def test_unknown_user_is_not_legacy(fake_cache):
    assert is_legacy_install("123") is False


def test_mark_flags_user_with_configured_ttl(fake_cache):
    _, ttls, _ = fake_cache

    mark_legacy_install("123")

    assert is_legacy_install("123") is True
    assert ttls["legacy_install:123"] == config.LEGACY_INSTALL_FLAG_TTL


def test_flag_is_per_user(fake_cache):
    mark_legacy_install("123")

    assert is_legacy_install("456") is False


def test_clear_unflags_user(fake_cache):
    mark_legacy_install("123")

    clear_legacy_install("123")

    assert is_legacy_install("123") is False


def test_clear_skips_write_when_not_flagged(fake_cache):
    _, _, mock_set = fake_cache

    clear_legacy_install("123")

    mock_set.assert_not_called()
