import pytest

from app.lib.metadata import parse_query_params


@pytest.mark.parametrize("extra", [None, ""])
def test_empty_extra_returns_empty_dict(extra):
    assert parse_query_params(extra) == {}


def test_parses_key_value_pairs():
    assert parse_query_params("genre=Action&search=batman&skip=20") == {
        "genre": "Action",
        "search": "batman",
        "skip": "20",
    }


def test_skips_segments_without_equals():
    assert parse_query_params("genre=Action&junk&skip=20") == {
        "genre": "Action",
        "skip": "20",
    }


def test_keeps_equals_inside_value():
    assert parse_query_params("videoId=a=b") == {"videoId": "a=b"}
