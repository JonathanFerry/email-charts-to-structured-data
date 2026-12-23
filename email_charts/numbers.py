"""What counts as a printed number, and when two readings describe the same kind of label."""

from __future__ import annotations

import re

_SPACE = re.compile(r"[\s,$]")
_NUMBER = re.compile(r"(?:(?<![\w.%)])-)?[0-9?][0-9?,]*(?:\.[0-9?]+)?")
_ESTIMATE = re.compile(
    r"~|\u2248|\u2243|\b(about|approx\w*|around|roughly|circa|est|estimated?|unlabel\w*|no printed|"
    r"(judged|read|taken) (from|off|against) the axis)\b",
    re.I,
)
SHARE = re.compile(r"^-?[0-9?]+(?:\.[0-9?]+)?%?\(-?[0-9?][0-9?]*(?:\.[0-9?]+)?\)$")


def plain(value: str) -> str:
    """The value without spaces, thousands commas and dollar signs, for comparing."""
    return _SPACE.sub("", value).lower()


def is_filler(ch: str) -> bool:
    return bool(_SPACE.match(ch))


def numbers(value: str) -> list[str]:
    """Every number in a value, commas removed, in order. Digits may be "?"."""
    return [n.replace(",", "") for n in _NUMBER.findall(value)]


def why_not_a_number(value: str, what: str = "") -> str:
    """Why this can never be confirmed as a printed number, or "" if it can."""
    if _ESTIMATE.search(value) or _ESTIMATE.search(what):
        return "an estimate, not a printed number"
    if any(ch.isnumeric() and ch not in "0123456789" for ch in value):
        return "digits of a kind this tool does not compare"
    if not re.search(r"[0-9]", value):
        return "no digits"
    if "?" in value:
        return "some digits could not be read"
    return ""


# The reader is asked to name what carries each number.
_SPECIFIC = (
    ("cursor", r"cursor|cross-?hair|hover"),
    ("last price", r"\b(last|current|latest|closing)\b"),
    ("fan", r"\bfan\b"),
    ("ladder", r"ladder|fib|retrace|extension"),
    ("arrow", r"arrow"),
    ("point", r"\bpoints?\b|\b(high|low|peak|trough|pivot)\b"),
)


def role(what: str, value: str = "") -> str:
    """Which kind of label this is, or "" when the reader's words don't say, or say two things."""
    found = [name for name, words in _SPECIFIC if re.search(words, what, re.I)]
    if len(found) > 1:
        return ""
    # "61.80% (138.20)" says itself that it belongs to a ladder or fan, whatever the words.
    if not found and SHARE.match(plain(value)):
        return "ladder"
    if found:
        return found[0]
    if re.search(r"\btags?\b|\blabel|\bbox\b|\bflag\b", what, re.I):
        return "tag"
    return "line" if re.search(r"\blines?\b|\blevel\b", what, re.I) else ""


def same_role(a: str, b: str) -> bool:
    """Can two readings mean the same label? A tag is how a number looks and a line, a point or the last
    price is what it marks, so "tag" fits those, and so does a reading that doesn't say. A cursor readout
    is not a mark on the chart at all, so it fits nothing but itself."""
    vague = {"tag", ""}
    return a == b or (bool({a, b} & vague) and "cursor" not in (a, b))


def timeframe(text: str) -> str:
    """Daily, 1 day and D are one bar size; so are 60 min and 1 hour. A capital M means months."""
    text = re.sub(r"\(.*?\)", "", text).strip() or text
    if m := re.fullmatch(r"([0-9]*) ?M", text):
        return f"{int(m[1] or 1)}mo"
    t = re.sub(r"[^a-z0-9]", "", text.lower())
    words = {"daily": "1d", "weekly": "1w", "monthly": "1mo", "hourly": "60m", "quarterly": "3mo"}
    if t in words:
        return words[t]
    m = re.fullmatch(
        r"([0-9]*)(minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|wks?|w|months?|mo)", t
    )
    if not m:
        return t
    n, unit = int(m[1] or 1), m[2]
    if unit.startswith("mo"):
        return f"{n}mo"
    if unit.startswith("h"):
        return f"{n * 60}m"
    return f"{n}{unit[0]}"


def symbol(text: str) -> frozenset[str]:
    """The words of a symbol or series name, without platform marks such as $, @ and .X."""
    t = re.sub(r"^[$@^/]+|\.(x|d)$", "", text.strip().lower())
    return frozenset(re.findall(r"[a-z0-9]+", t)) - {"index", "the"}


# Names and tickers of the best-known indexes, which readers use for one another.
_ALIASES = (
    ("spx", "s p 500", "sp500", "gspc", "inx"),
    ("ndx", "nasdaq 100"),
    ("dji", "djia", "dow jones industrial average"),
    ("rut", "russell 2000"),
    ("vix", "cboe volatility"),
)


def _ticker(words: frozenset[str]) -> str:
    return next((names[0] for names in _ALIASES if any(set(n.split()) <= words for n in names)), "")


def same_symbol(a: str, b: str) -> bool:
    """ "S&P 500" and "S&P 500 Index (SPX)" may be one series; "AAA" and "BBB" may not."""
    x, y = symbol(a), symbol(b)
    if not x or not y:
        return False
    # A ratio of two series contains each of their names but is neither.
    ratio = [
        bool(re.search(r"\w\s*/\s*\w|\w:\w|\b(vs|versus|ratio|minus|spread)\b", s, re.I))
        for s in (a, b)
    ]
    alias = bool(_ticker(x)) and _ticker(x) == _ticker(y)
    return x == y or (ratio[0] == ratio[1] and (x <= y or y <= x or alias))
