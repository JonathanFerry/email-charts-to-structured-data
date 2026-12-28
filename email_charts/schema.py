"""The shape of the data: verification statuses, and strict checks on everything Claude returns.

An answer from Claude is untrusted input. Anything structurally wrong is rejected (InvalidAnswer, so the
item is tried again); a single impossible value, such as 30 February, is blanked and noted, so one bad
field does not cost a whole reading.
"""

from __future__ import annotations

import datetime
import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from .errors import InvalidAnswer

Json = dict[str, Any]

# 2 was also written by an unfinished 0.2, without the names of the models that answered. See workspace.upgrade.
SCHEMA_VERSION = 3

# --- Verification statuses, one per observation -----------------------------------------------------
OBSERVED = "observed"  # one model read it; nothing has checked it
CORROBORATED = (
    "corroborated"  # two different models read the same value, role and chart, separately
)
SECOND_LOOK = (
    "second_look"  # both models then picked it out from altered copies, or read it enlarged
)
INFERRED = "inferred"  # not (fully) read: worked out from the other levels of a percentage ladder
DISPUTED = "disputed"  # the evidence conflicts
UNCONFIRMED = "unconfirmed"  # not enough evidence either way
LEGACY = "legacy"  # called confirmed by an earlier version, whose rules or records were weaker

STATUSES = (OBSERVED, CORROBORATED, SECOND_LOOK, INFERRED, DISPUTED, UNCONFIRMED, LEGACY)
CONFIRMED = frozenset({CORROBORATED, SECOND_LOOK})

METADATA = (
    "symbol",
    "timeframe",
    "chart_date",
    "source",
    "shows",
    "first_year",
    "last_year",
    "direction",
)
DIRECTIONS = ("up", "down", "flat", "")
LABELS = ("chart", "not_chart", "unsure")
ANSWERS = ("yes", "no", "unclear")

MAX_CHARTS, MAX_ITEMS, MAX_VALUE, MAX_TEXT = 60, 400, 80, 2000


def is_confirmed(level: Json) -> bool:
    return level.get("status") in CONFIRMED


_PLAIN = {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)} | {0x2212: ord("-")}


# --- Checks -----------------------------------------------------------------------------------------
def _need(ok: bool, what: str) -> None:
    if not ok:
        raise InvalidAnswer(f"Claude's answer was not usable: {what}")


def _text(value: Any, what: str, limit: int = MAX_TEXT) -> str:
    _need(isinstance(value, str), f"{what} is not text")
    # Control and direction marks could disguise a value. Full-width forms become plain ones; superscripts
    # are left alone, because 10\u00b2 is not 102.
    clean = "".join(
        ch if ch in "\n\t" or unicodedata.category(ch)[0] != "C" else " "
        for ch in value.translate(_PLAIN)
    ).strip()
    _need(len(clean) <= limit, f"{what} is too long")
    return clean


def _list(value: Any, what: str, limit: int = MAX_ITEMS) -> list[Any]:
    _need(isinstance(value, list), f"{what} is not a list")
    _need(len(value) <= limit, f"{what} has too many entries")
    return list(value)


def _object(value: Any, what: str, fields: Iterable[str]) -> Json:
    _need(isinstance(value, dict), f"{what} is not an object")
    missing = [f for f in fields if f not in value]
    _need(not missing, f"{what} has no {', '.join(missing)}")
    return dict(value)


def check_date(text: str) -> bool:
    """YYYY, YYYY-MM or YYYY-MM-DD, and a day that exists."""
    if not re.fullmatch(r"[0-9]{4}(-[0-9]{2}){0,2}", text):
        return False
    try:
        datetime.date.fromisoformat((text + "-01-01")[:10])
    except ValueError:
        return False
    return 1800 <= int(text[:4]) <= 2200


def reading(answer: Any) -> Json:
    """Check one whole-image reading. Returns a clean copy."""
    a = _object(answer, "the reading", ("is_chart", "charts", "sender_says"))
    _need(isinstance(a["is_chart"], bool), "is_chart is not true or false")
    charts = [_chart(c, n) for n, c in enumerate(_list(a["charts"], "charts", MAX_CHARTS), start=1)]
    _need(a["is_chart"] == bool(charts), "it contradicts itself about whether there is a chart")
    return {
        "is_chart": a["is_chart"],
        "charts": charts,
        "sender_says": _text(a["sender_says"], "sender_says"),
    }


def _chart(value: Any, n: int) -> Json:
    lists = ("written_notes", "indicators", "uncertain")
    c = _object(value, f"chart {n}", (*METADATA, "levels", *lists))
    out: Json = {k: _text(c[k], k) for k in METADATA}
    if "title" in c:  # readings saved by earlier versions have none
        out["title"] = _text(c["title"], "title")
    for k in lists:
        out[k] = [t for t in (_text(x, k) for x in _list(c[k], k)) if t]
    if out["chart_date"] and not check_date(out["chart_date"]):
        out["uncertain"].append(f"chart date was given as {out['chart_date']}, which is not a date")
        out["chart_date"] = ""
    for k in ("first_year", "last_year"):
        if out[k] and not (len(out[k]) == 4 and check_date(out[k])):
            out["uncertain"].append(f"{k.replace('_', ' ')} was given as {out[k]}, not a year")
            out[k] = ""
    if out["first_year"] and out["last_year"] and out["first_year"] > out["last_year"]:
        out["uncertain"].append(
            f"the years were given backwards: {out['first_year']} to {out['last_year']}"
        )
        out["first_year"] = out["last_year"] = ""
    _need(out["direction"] in DIRECTIONS, "direction is not one of the choices")
    out["levels"] = []
    for x in _list(c["levels"], "levels"):
        x = _object(x, "a level", ("value", "what"))
        level = {
            "value": _text(x["value"], "a level's value", MAX_VALUE),
            "what": _text(x["what"], "a level's label"),
        }
        if level["value"]:
            out["levels"].append(level)
        else:
            out["uncertain"].append(f"a level without a number was listed: {level['what'] or '-'}")
    return out


def _numbered(answer: Any, n: int, key: str, choices: tuple[str, ...]) -> dict[int, str]:
    """Answers by number. A number answered twice in different ways, or out of range, has no answer."""
    items = _list(_object(answer, "the answer", ("items",))["items"], "items", 10 * n + 50)
    got: dict[int, set[str]] = {}
    for i in items:
        i = _object(i, "an entry", ("number", key))
        _need(type(i["number"]) is int, "an entry's number is not a whole number")
        _need(i[key] in choices, f"an entry's {key} is not one of the choices")
        got.setdefault(i["number"], set()).add(i[key])
    return {k: v.pop() for k, v in got.items() if 1 <= k <= n and len(v) == 1}


def sort_labels(answer: Any, n: int) -> list[str]:
    """A label per thumbnail. Skipped or contradictory ones become "unsure", which means they get read."""
    got = _numbered(answer, n, "label", LABELS)
    return [got.get(k, "unsure") for k in range(1, n + 1)]


def raised(answer: Any, n: int) -> dict[int, Json]:
    """What each enlarged label says. A number answered twice, or out of range, has no answer."""
    items = _list(_object(answer, "the answer", ("items",))["items"], "items", 10 * n + 50)
    got: dict[int, list[Json]] = {}
    for i in items:
        i = _object(i, "an entry", ("number", "raised", "value"))
        _need(type(i["number"]) is int, "an entry's number is not a whole number")
        said = {k: _text(i[k], f"an entry's {k}", MAX_VALUE) for k in ("raised", "value")}
        got.setdefault(i["number"], []).append(said)
    return {k: v[0] for k, v in got.items() if 1 <= k <= n and len(v) == 1}


def verdicts(answer: Any, n: int) -> dict[int, str]:
    return _numbered(answer, n, "answer", ANSWERS)
