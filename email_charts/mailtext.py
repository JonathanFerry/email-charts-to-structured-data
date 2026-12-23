"""Plain text from emails. Emails are hostile input: every function here takes time in proportion to the
length of the text, whatever it contains."""

from __future__ import annotations

import html
import re

LONGEST = 200_000  # characters looked at; far more than is ever sent or shown
_HIDDEN = ("script", "style", "head", "title")
_NAME = re.compile(r"/?([a-z][a-z0-9]*)")
_SRC = re.compile(r"""\ssrc\s*=\s*["']?\s*(https?:|//|data:)""", re.I)


def _pieces(source: str) -> tuple[list[str], list[str]]:
    """The text outside tags, and the tags themselves without their brackets."""
    low = source.lower()
    if len(low) != len(source):  # a few letters change length; positions have to match
        low = source
    text: list[str] = []
    tags: list[str] = []
    at = 0
    while (start := source.find("<", at)) >= 0:
        text.append(source[at:start])
        if source.startswith("<!--", start):
            end = source.find("-->", start)
            at = len(source) if end < 0 else end + 3
            continue
        end = source.find(">", start)
        if end < 0:  # an unfinished tag swallows the rest, as in a browser
            return text, tags
        tags.append(source[start + 1 : end])
        name = _NAME.match(low, start + 1, end)
        at = end + 1
        if name and name[1] in _HIDDEN and low[start + 1] != "/":
            close = low.find("</" + name[1], at)
            at = len(source) if close < 0 else close
    text.append(source[at:])
    return text, tags


def visible(source: str) -> str:
    """The text a reader of an HTML email sees, roughly."""
    return " ".join(_pieces(source[: 10 * LONGEST])[0])[:LONGEST]


def of(e: dict[str, str]) -> str:
    return e["text"][:LONGEST] if e["text"].strip() else visible(e["html"])


def pictures_elsewhere(source: str) -> int:
    """<img> tags whose picture is on the web or written into the HTML, not attached to the email."""
    return sum(
        bool(re.match(r"img\b", t, re.I) and _SRC.search(t[:LONGEST])) for t in _pieces(source)[1]
    )


_DOMAIN = re.compile(r"[^\W_]\.[^\W\d_]{2,}")

_SITE = re.compile(
    r"[^\W_]\.[^\W\d_]{2,}[/?#:]|\b[0-9]{1,3}(\.[0-9]{1,3}){3}\b|\.(com|net|org|info|biz|io|co|app|dev|ai)\b|\blocalhost\b",
    re.I,
)


def slim(text: str, limit: int) -> str:
    """Only what helps describe a chart: no web links (they often identify you) or email addresses.

    Works word by word. A word with an address or a site name in it goes as a whole; a missing space after
    a full stop ("up.Then") can look like one, unless the next word has a capital.
    """
    text = html.unescape(html.unescape(text[:LONGEST]))
    for wide, usual in zip("\uff20\uff0e\u3002\uff61\uff1a\uff0f", "@...:/", strict=True):
        text = text.replace(wide, usual)
    out, size = [], 0
    for word in text.split():
        if "@" in word and re.search(r"[^\s@]@[^\s@]", word):
            word = "[address]"
        elif "://" in word or "www." in word.lower():
            word = "[link]"
        elif (m := _DOMAIN.search(word)) and not m[0][2].isupper():
            word = "[link]"
        elif _SITE.search(word):
            word = "[link]"
        out.append(word)
        size += len(word) + 1
        if size > limit:
            break
    return " ".join(out)[:limit]
