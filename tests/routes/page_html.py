"""Read rendered pages the way a user sees them."""

import html as html_lib
import re


def visible_text(html: str) -> str:
    """The page's text with tags, scripts and styles removed, entities decoded and
    whitespace collapsed. Visually hidden text is included, as screen readers read it."""
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", html)
    return " ".join(html_lib.unescape(text).split())


def links(html: str) -> dict[str, str]:
    """Each link's visible text mapped to its href."""
    found = {}
    for attrs, inner in re.findall(r"<a\b([^>]*)>(.*?)</a>", html, re.S):
        href = re.search(r'href="([^"]*)"', attrs)
        text = visible_text(inner)
        if href and text:
            found[text] = html_lib.unescape(href.group(1))
    return found


def assert_one_stable_bootstrap(html: str) -> None:
    """Bootstrap's CSS and JS come from one stable release, each with SRI.

    Unlike the readers above this checks asset tags, since a version mismatch or a
    missing integrity hash has no visible text to read."""
    tags = re.findall(r"<(?:link|script)\b[^>]*bootstrap@[^>]*>", html)
    kinds = {"css" if t.startswith("<link") else "js" for t in tags}
    assert kinds == {"css", "js"}, f"expected Bootstrap CSS and JS, got {tags}"
    versions = {re.search(r"bootstrap@([^/]+)/", t).group(1) for t in tags}
    assert len(versions) == 1, f"Bootstrap CSS and JS versions differ: {versions}"
    assert re.fullmatch(r"5\.\d+\.\d+", versions.pop()), "not a stable 5.x release"
    for tag in tags:
        assert re.search(r'integrity="sha384-[A-Za-z0-9+/=]{64}"', tag), tag
        assert 'crossorigin="anonymous"' in tag, tag
