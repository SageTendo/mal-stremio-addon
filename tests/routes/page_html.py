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
