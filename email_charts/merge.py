"""Combine two separate readings of one picture, without mistaking equal numbers for equal facts.

A number counts as corroborated only when both readings put the same value, on the same kind of label, on
the same chart; and each entry can vouch for one entry in the other reading, once. Charts are paired only
on evidence that they are the same panel. Whatever stays ambiguous is kept and marked, never settled here.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple

from . import numbers
from .numbers import plain, role, same_role, why_not_a_number
from .schema import (
    CORROBORATED,
    DISPUTED,
    METADATA,
    OBSERVED,
    UNCONFIRMED,
    Json,
    is_confirmed,
)


def set_status(level: Json, status: str, **evidence: object) -> None:
    """Change a status and record why. `sure` is kept for programs written for older exports."""
    level["status"] = status
    level.setdefault("evidence", []).append({"status": status, **evidence})
    level["sure"] = is_confirmed(level)


def observation(source: Json, status: str, **evidence: object) -> Json:
    level = {
        "value": numbers.unmarked(source["value"]),
        "what": source["what"],
        "role": role(source["what"], source["value"]),
    }
    set_status(level, status, **evidence)
    return level


_ABOUT = {
    "symbol": "the symbol",
    "timeframe": "the timeframe",
    "chart_date": "the date",
    "shows": "what it shows",
}


# --- Which charts are the same panel ----------------------------------------------------------------
class Pair(NamedTuple):
    first: int
    second: int
    conflict: str = ""  # the identifying field the readings disagree on
    certain: bool = True  # False: other panels match just as well
    known: bool = True  # False: nothing shows that they are the same chart
    by_numbers: bool = False  # the names differ in wording; the numbers printed on it settled it


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}|[^\x00-\x7f]+", text.lower())) - {
        "the",
        "and",
        "with",
        "chart",
        "price",
    }


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def same_name(x: Json, y: Json) -> bool:
    """The same symbol, or the same title, which one reader may have put in the description. Two whole titles are
    compared only as titles: they share most of their words also when they are two figures of one report."""
    if printed := _printed(x, y):
        return printed == "same"
    if numbers.same_chart_title(x["symbol"], x["shows"], y["symbol"], y["shows"]):
        return True
    titles = numbers.is_title(x["symbol"]) and numbers.is_title(y["symbol"])
    return not titles and numbers.same_symbol(x["symbol"], y["symbol"])


def _title(c: Json) -> str:
    return str(c.get("title", ""))  # older readings were not asked for it


def _said_about(c: Json) -> str:
    return f"{c['symbol']}; {_title(c)}; {c['shows']}"


def _printed(x: Json, y: Json) -> str:
    """What the printed titles say, as each reader copied them: "same", "other", or "" if they don't settle it."""
    a, b, one, two = _title(x), _title(y), _said_about(x), _said_about(y)
    if not (numbers.is_title(a) and numbers.is_title(b)):
        return ""
    if numbers.other_years(a, b):
        return "other"
    if numbers.same_printed_title(a, b, one, two):
        # Panels under one common title have names of their own: "Germany" and "France".
        named = numbers.mentioned(x["symbol"], two) or numbers.mentioned(y["symbol"], one)
        return "same" if named or numbers.same_symbol(x["symbol"], y["symbol"]) else ""
    return "other" if numbers.contradict(a, one, b, two) else ""


def conflict(x: Json, y: Json) -> str:
    """The identifying field on which two charts contradict each other. A blank contradicts nothing."""
    if x["symbol"] and y["symbol"] and not same_name(x, y):
        return "symbol"
    a, b = numbers.timeframe(x["timeframe"]), numbers.timeframe(y["timeframe"])
    if a and b and a != b:
        return "timeframe"
    p, q = numbers.measured(x["shows"]), numbers.measured(y["shows"])
    named = (  # one reader may put "2-year returns" in the name
        f"{c['symbol']}: {c['shows']}" if numbers.measures(c["symbol"]) else c["shows"]
        for c in (x, y)
    )
    return "shows" if (p and q and not p & q) or numbers.other_spans(*named) else ""


# Found in the description of almost any series, so sharing them shows nothing.
_GENERAL = frozenset(
    "rate rates percent percentage index level levels line lines bar bars daily weekly monthly quarterly annual "
    "yearly year month change over time series data value values from since showing".split()
)


def identified(x: Json, y: Json) -> bool:
    """Is there evidence that these are one chart? The same name, or without one, much the same description.
    That a picture has only one chart is not enough: each reading may have picked something else in it."""
    if x["symbol"] and y["symbol"]:
        return same_name(x, y)
    if printed := _printed(x, y):
        return printed == "same"
    if numbers.is_title(_title(x)) and numbers.is_title(_title(y)):
        return False  # two whole titles, and not one: like descriptions don't outweigh that
    p, q = (_words(c["shows"]) - _GENERAL for c in (x, y))
    here, there = p & numbers.PLACES, q & numbers.PLACES
    if here and there and not here & there:
        return False
    return len(p & q) >= 2 and len(p & q) > 0.5 * min(len(p), len(q))


def _likeness(x: Json, y: Json) -> float:
    """How strongly two entries look like the same panel; 0 means there is no reason to think so."""
    vx, vy = ({plain(lv["value"]) for lv in c["levels"]} for c in (x, y))
    shared, share = len(vx & vy), _overlap(vx, vy)
    if conflict(x, y):  # one panel can get two names, but then the numbers have to say so
        return share if shared >= 3 and share >= 0.5 else 0.0
    symbol = bool(x["symbol"] and y["symbol"]) and same_name(x, y)
    shows = _overlap(_words(x["shows"]), _words(y["shows"]))
    if not (symbol or shared >= 2 or share >= 0.5 or shows >= 0.5):
        return 0.0
    bars = bool(x["timeframe"]) and bool(y["timeframe"])
    exact = symbol and numbers.symbol(x["symbol"]) == numbers.symbol(y["symbol"])
    return 0.01 + symbol + exact + bars + 2 * share + 0.5 * shows


def _printed_values(c: Json) -> set[str]:
    """The numbers on a chart that can tell it from others."""
    good = (
        x["value"]
        for x in c["levels"]
        if not why_not_a_number(x["value"], x["what"]) and numbers.distinctive(x["value"])
    )
    return {plain(v) for v in good}


SHARED, OF_FEWER, OF_ALL = 4, 0.8, 0.5


def _same_by_numbers(a: list[Json], b: list[Json], i: int, j: int) -> bool:
    """Are two charts one although their titles are worded differently? It takes all of this:

    - Each reading, apart from the other, has mostly the same numbers on it: at least four that are not round, four
      fifths of the shorter list and half of all. Equal numbers on an axis or a ladder don't count.
    - At least one name is a printed title, and the descriptions share at least half of the shorter one's words.
      Two ticker symbols that differ are two series, whatever the numbers.
    - Nothing in the titles speaks against it: figure number, year, place, group of people, age, breakdown, or a word
      such as "severe" or "change" that only one reading has.
    - No other chart in the picture has half as many of the numbers, or fits the words as well.
    """
    x, y = a[i], b[j]
    names = ["; ".join(t for t in (_title(c), c["symbol"]) if t) for c in (x, y)]
    if not any(numbers.is_title(c["symbol"]) or numbers.is_title(_title(c)) for c in (x, y)):
        return False
    one_title = numbers.same_printed_title(_title(x), _title(y), _said_about(x), _said_about(y))
    if numbers.contradict(names[0], _said_about(x), names[1], _said_about(y), telling=not one_title):  # fmt: skip
        return False
    vx, vy = _printed_values(x), _printed_values(y)
    shared = vx & vy
    if len(shared) < SHARED or numbers.evenly_spaced(shared):
        return False
    if len(shared) < OF_FEWER * min(len(vx), len(vy)) or len(shared) < OF_ALL * len(vx | vy):
        return False

    def words(p: Json, q: Json) -> float:
        one, two = (numbers.content(_said_about(c)) - _GENERAL for c in (p, q))
        return len(one & two) / min(len(one), len(two)) if len(one & two) >= 2 else 0.0

    fit = words(x, y)
    others = [(x, c) for k, c in enumerate(b) if k != j] + [(c, y) for k, c in enumerate(a) if k != i]  # fmt: skip
    return fit >= 0.5 and not any(
        2 * len(_printed_values(p) & _printed_values(q)) >= len(shared) or words(p, q) >= fit
        for p, q in others
    )


def _pair(a: list[Json], b: list[Json], i: int, j: int, clash: str, certain: bool = True) -> Pair:
    known = identified(a[i], b[j])
    if certain and (clash == "symbol" or (not clash and not known)) and _same_by_numbers(a, b, i, j):  # fmt: skip
        rest = conflict({**a[i], "symbol": ""}, {**b[j], "symbol": ""})  # timeframe, what is shown
        if not rest and not (clash and _twin_conflict(a, b, i, j)):
            return Pair(i, j, by_numbers=True)
    return Pair(i, j, clash, certain, known)


def pairs(a: list[Json], b: list[Json]) -> list[Pair]:
    """One-to-one, best evidence first. Charts without a counterpart are left out."""
    if len(a) == len(b) == 1:
        return [_pair(a, b, 0, 0, conflict(a[0], b[0]))]
    scores = {
        (i, j): s
        for i, x in enumerate(a)
        for j, y in enumerate(b)
        if (s := round(_likeness(x, y), 6))
    }
    out: list[Pair] = []
    todo = dict(scores)
    unsure: set[tuple[str, int]] = set()  # charts whose own match is a toss-up
    while todo:
        best = max(todo.values())
        group = _linked([k for k, s in todo.items() if s == best])
        nodes = {n for i, j in group for n in (("a", i), ("b", j))}
        # A chart that would fit a toss-up at least as well could belong there instead.
        doubt = len(group) > 1 or any(
            s >= best and ({("a", i), ("b", j)} & nodes) and ({("a", i), ("b", j)} & unsure)
            for (i, j), s in scores.items()
        )
        if doubt:
            unsure |= nodes
        while group:
            i, j = min(group, key=lambda k: (abs(k[0] - k[1]), k))
            clash = conflict(a[i], b[j]) or _twin_conflict(a, b, i, j)
            out.append(_pair(a, b, i, j, clash, not doubt))
            group = [k for k in group if k[0] != i and k[1] != j]
            todo = {k: s for k, s in todo.items() if k[0] != i and k[1] != j}
    return sorted(out)


def _linked(edges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The edges that hang together with the first one."""
    group = [min(edges)]
    while more := [
        e for e in edges if e not in group and any(e[0] == g[0] or e[1] == g[1] for g in group)
    ]:
        group += more
    return group


def _twin_conflict(a: list[Json], b: list[Json], i: int, j: int) -> str:
    """Where a picture has several charts of one series, what each shows and its date tell them apart. If one
    reading's date or description fits a sibling of the chart instead, the readings may have swapped them.
    One that fits no sibling is a misread date or another wording, which is only noted."""
    x, y = a[i], b[j]
    twins_x = [c for k, c in enumerate(a) if k != i and not conflict(c, x)]
    twins_y = [c for k, c in enumerate(b) if k != j and not conflict(c, y)]
    for name, same in (("chart_date", _same_date), ("shows", _related)):
        p, q = x[name], y[name]
        if p and q and not same(p, q):
            if any(same(q, c[name]) for c in twins_x) or any(same(p, c[name]) for c in twins_y):
                return name
    return ""


def _same_date(p: str, q: str) -> bool:
    n = min(len(p), len(q))
    return n > 0 and p[:n] == q[:n]


def _related(p: str, q: str) -> bool:
    return bool(_words(p) & _words(q))


# --- Numbers on one pair of charts ------------------------------------------------------------------
def _apart(a: str, b: str) -> int | None:
    """Characters that differ between two values of equal length; None if they can't be the same label."""
    digit = "0123456789?"
    if len(a) != len(b) or any(
        x != y and not (x in digit and y in digit) for x, y in zip(a, b, strict=True)
    ):
        return None
    return sum(x != y for x, y in zip(a, b, strict=True))


def _blend(a: str, b: str) -> str:
    """a's layout, with ? wherever the two readings show different digits."""
    p, q = plain(a), plain(b)
    differ = [x != y for x, y in zip(p, q, strict=True) if x in "0123456789?"]
    if len(differ) != sum(ch in "0123456789?" for ch in a):  # ".50" is compared as "0.50"
        a = p
    flags = iter(differ)
    return "".join("?" if ch in "0123456789?" and next(flags) else ch for ch in a)


def levels(
    a: list[Json],
    b: list[Json],
    conflict: str = "",
    certain: bool = True,
    distinct: bool = True,
    known: bool = True,
) -> tuple[list[Json], list[str]]:
    """Match the numbers of one chart in two readings, each entry used once. Returns (levels, notes)."""
    left = list(range(len(b)))
    out: list[Json | None] = [None] * len(a)
    notes: list[str] = []
    roles_a = [role(x["what"], x["value"]) for x in a]
    roles_b = [role(y["what"], y["value"]) for y in b]

    def agree(i: int, j: int) -> None:
        x, y = a[i], b[j]
        said: Json = {"readings": [_said(x), _said(y)]}
        why = why_not_a_number(x["value"], x["what"]) or why_not_a_number(y["value"], y["what"])
        if why:
            out[i] = observation(x, UNCONFIRMED, why=why, **said)
        elif not distinct:
            out[i] = observation(
                x, OBSERVED, why="not known to be read by two different models", **said
            )
        elif not certain:
            out[i] = observation(
                x, DISPUTED, about="panel", why="more than one panel matches", **said
            )
        elif conflict:
            out[i] = observation(
                x,
                DISPUTED,
                about=conflict,
                why=f"the readings disagree on {_ABOUT[conflict]}",
                **said,
            )
        elif not known:
            out[i] = observation(x, UNCONFIRMED, why=UNKNOWN_CHART, **said)
        else:
            if roles_a[i] != roles_b[j]:
                said["label"] = "the kind of label is not corroborated"
            out[i] = observation(x, CORROBORATED, why="two models read the same", **said)
        left.remove(j)

    def match(test: Callable[[int, int], bool]) -> None:
        for i in range(len(a)):
            if out[i] is None:
                j = next((j for j in left if test(i, j)), None)
                if j is not None:
                    agree(i, j)

    def equal(i: int, j: int) -> bool:
        return plain(a[i]["value"]) == plain(b[j]["value"])

    def reworded(i: int, j: int) -> bool:  # "Target ($56.38)" and "$56.38"
        return numbers.same_value(a[i]["value"], b[j]["value"]) and same_role(
            roles_a[i], roles_b[j]
        )

    match(lambda i, j: equal(i, j) and roles_a[i] == roles_b[j])
    for first, second in _most_pairs(
        {
            i: [j for j in left if equal(i, j) and same_role(roles_a[i], roles_b[j])]
            for i in range(len(a))
            if out[i] is None
        }
    ):
        agree(first, second)
    match(reworded)

    for i, x in enumerate(a):  # same number, different kind of label
        if out[i] is None and (j := next((j for j in left if equal(i, j)), None)) is not None:
            why = why_not_a_number(x["value"], x["what"])
            out[i] = observation(
                x,
                UNCONFIRMED if why else DISPUTED,
                about="label",
                why=why or "the readings call it different things",
                readings=[_said(x), _said(b[j])],
            )
            notes.append(f"{x['value']}: read as {x['what'] or '-'} and {b[j]['what'] or '-'}")
            left.remove(j)

    if certain:
        close = sorted(
            (d, i, j)
            for i, x in enumerate(a)
            if out[i] is None
            for j in left
            if same_role(roles_a[i], roles_b[j])
            and (d := _apart(plain(x["value"]), plain(b[j]["value"]))) is not None
            and d <= max(1, sum(c.isdigit() or c == "?" for c in plain(x["value"])) // 3)
        )
        for _, i, j in close:  # same label, some digits differ
            if out[i] is None and j in left:
                level = {**a[i], "value": _blend(a[i]["value"], b[j]["value"])}
                out[i] = observation(
                    level,
                    DISPUTED,
                    about="digits",
                    why="the readings differ on some digits",
                    readings=[_said(a[i]), _said(b[j])],
                )
                notes.append(f"{level['value']}: read as {a[i]['value']} and {b[j]['value']}")
                left.remove(j)

    lone = [i for i, x in enumerate(a) if out[i] is None]
    footnote = {
        n
        for i in lone
        for j in left
        if same_role(roles_a[i], roles_b[j])
        and not why_not_a_number(a[i]["value"], a[i]["what"])
        and not why_not_a_number(b[j]["value"], b[j]["what"])
        and (
            numbers.with_footnote(a[i]["value"], b[j]["value"])
            or numbers.with_footnote(b[j]["value"], a[i]["value"])
        )
        for n in ((0, i), (1, j))
    }
    asked = [(0, i) for i in lone] + [(1, j) for j in left]
    alone = [(x, 0) for i, x in enumerate(a) if out[i] is None] + [(b[j], 1) for j in left]
    result = [x for x in out if x is not None]
    for (x, reader), entry in zip(alone, asked, strict=True):
        why = why_not_a_number(x["value"], x["what"]) or ONE_SIDED
        readings: list[Json | None] = [None, None]
        readings[reader] = _said(x)
        level = observation(x, UNCONFIRMED, why=why, readings=readings)
        if entry in footnote:
            why = "the readings differ on whether digits in front are a footnote number"
            set_status(level, DISPUTED, about="footnote", why=why)
        result.append(level)
        notes.append(f"{level['value']}: {why}")
    return result, notes


def _most_pairs(options: dict[int, list[int]]) -> list[tuple[int, int]]:
    """As many pairs as possible, so the order in which numbers were listed makes no difference."""
    taken: dict[int, int] = {}

    def place(i: int, tried: set[int]) -> bool:
        for j in options[i]:
            if j not in tried:
                tried.add(j)
                if j not in taken or place(taken[j], tried):
                    taken[j] = i
                    return True
        return False

    for i in options:
        place(i, set())
    return sorted((i, j) for j, i in taken.items())


def _said(x: Json) -> Json:
    return {"value": x["value"], "what": x["what"]}


# --- Whole charts -----------------------------------------------------------------------------------
_NAMES = {k: k.replace("_", " ") for k in METADATA}


def same_field(k: str, x: str, y: str) -> bool:
    if k == "symbol":
        return numbers.same_symbol(x, y)
    if k == "timeframe":
        return numbers.timeframe(x) == numbers.timeframe(y)
    if k in ("source", "shows"):
        return x.lower() == y.lower() or _alike(x, y) > 0.5
    return x == y


def _alike(x: str, y: str) -> float:
    """The share of the shorter description's words that the other one has."""
    a, b = _words(x), _words(y)
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def _metadata(x: Json, y: Json, distinct: bool, one_chart: bool) -> tuple[Json, Json, list[str]]:
    """The fields both readings support, a status for each, and notes on the rest."""
    fields: Json = {}
    status: Json = {}
    notes = []
    for k in METADATA:
        p, q = x[k], y[k]
        fields[k] = p
        if not p and not q:
            status[k] = {"status": UNCONFIRMED, "readings": ["", ""]}
            continue
        if p and q and same_field(k, p, q):
            same = CORROBORATED if one_chart else UNCONFIRMED  # a fact of which chart?
            status[k] = {"status": same if distinct else OBSERVED, "readings": [p, q]}
            continue
        if (
            p
            and q
            and ((k in ("source", "shows") and _alike(p, q)) or (k == "symbol" and same_name(x, y)))
        ):
            # Partly the same words: neither support nor a contradiction.
            status[k] = {"status": UNCONFIRMED, "readings": [p, q]}
            continue
        status[k] = {"status": DISPUTED if p and q else UNCONFIRMED, "readings": [p, q]}
        if k in ("first_year", "last_year", "direction"):
            fields[k] = ""  # wrong too often when only one reading supports it
        elif k == "chart_date":
            fields[k] = _common_date(p, q)
        else:
            fields[k] = p or q
        if k != "shows" or (p and q):
            notes.append(f"{_NAMES[k]}: read as {p or 'none'} and {q or 'none'}")
    return fields, status, notes


def _common_date(p: str, q: str) -> str:
    """The part both agree on: 2026-01-05 and 2026-01-31 give 2026-01."""
    parts = []
    for a, b in zip(p.split("-"), q.split("-"), strict=False):
        if a != b:
            break
        parts.append(a)
    return "-".join(parts)


def _union(x: list[str], y: list[str], name: str) -> tuple[list[str], list[str]]:

    def key(t: str) -> str:  # signs and other scripts matter: "up +5%" is not "up -5%"
        return " ".join(t.lower().split()).strip(" .,;:!\"'\u201c\u201d\u2018\u2019")

    known = {key(t) for t in x}
    extra = [t for t in y if key(t) not in known]
    return x + extra, [f"{name} in the second reading only: {t}" for t in extra]


def alone(c: Json, reader: int, status: str, why: str) -> Json:
    """A chart with only one reading behind it. `reader` is which one, 0 or 1."""

    def both(value: object) -> list[object]:
        return [value, None] if reader == 0 else [None, value]

    out = dict(c)
    out["metadata"] = {k: {"status": status, "readings": both(c[k])} for k in METADATA}
    if status != OBSERVED:
        out.update(first_year="", last_year="", direction="")
    out["levels"] = [
        observation(
            x,
            UNCONFIRMED if (bad := why_not_a_number(x["value"], x["what"])) else status,
            why=bad or why,
            readings=both(_said(x)),
        )
        for x in c["levels"]
    ]
    out["uncertain"] = list(c["uncertain"])
    return out


def single(a: Json) -> Json:
    """One reading only. Nothing in it can be called confirmed."""
    return {
        "is_chart": a["is_chart"],
        "presence": {"status": OBSERVED, "readings": [a["is_chart"]]},
        "charts": [alone(c, 0, OBSERVED, "read once; nothing has checked it") for c in a["charts"]],
        "sender_says": a["sender_says"],
    }


BY_NUMBERS = "the titles are worded differently; the numbers on it, and nothing against it, show that it is one chart"
UNKNOWN_CHART = "neither a shared name nor the description shows that both readings mean this chart"
ONE_SIDED = "only one of two readings has it on this chart"
ONE_READING = "this chart was described in only one of two readings"


def readings(a: Json, b: Json, distinct: bool = True) -> Json:
    """Merge two whole results. `distinct` is False unless the answers are known to come from two different models."""
    charts, used_a, used_b = [], set(), set()
    for i, j, clash, certain, known, by_numbers in pairs(a["charts"], b["charts"]):
        x, y = a["charts"][i], b["charts"][j]
        used_a.add(i)
        used_b.add(j)
        c_ok = certain and known and not clash
        fields, status, notes = _metadata(x, y, distinct, c_ok)
        lv, more = levels(x["levels"], y["levels"], clash, certain, distinct, known)
        written, n1 = _union(x["written_notes"], y["written_notes"], "note")
        studies, n2 = _union(x["indicators"], y["indicators"], "indicator")
        unsure = _union(x["uncertain"], y["uncertain"], "")[0]
        if not certain:
            notes.append("the readings list several similar charts; which is which is unclear")
        c = {**fields, "levels": lv, "written_notes": written, "indicators": studies}
        c["match"] = _match(clash, certain, known, distinct)
        if any(titles := [_title(x), _title(y)]):
            c["match"]["titles"] = titles
        if by_numbers:
            c["match"]["by"] = BY_NUMBERS
        charts.append((i, {**c, "uncertain": unsure + notes + n1 + n2 + more, "metadata": status}))
    for side, r, used in ((0, a, used_a), (1, b, used_b)):
        for i, c in enumerate(r["charts"]):
            if i not in used:
                solo = alone(c, side, UNCONFIRMED, "only one of two readings has this chart")
                solo["uncertain"].append(ONE_READING)
                solo["match"] = {"status": UNCONFIRMED, "why": ONE_READING}
                charts.append((i + side * 1000, solo))
    out = [c for _, c in sorted(charts, key=lambda t: t[0])]
    _mark_moved(out)
    agree = a["is_chart"] == b["is_chart"]
    status_ = (CORROBORATED if distinct else OBSERVED) if agree else DISPUTED
    if not agree:
        for c in out:
            c["uncertain"].insert(0, "one of the two readings found no chart in this picture")
    return {
        "is_chart": bool(out),
        "presence": {"status": status_, "readings": [a["is_chart"], b["is_chart"]]},
        "charts": out,
        "sender_says": a["sender_says"] or b["sender_says"],
        "sender_says_readings": [a["sender_says"], b["sender_says"]],
    }


def _match(clash: str, certain: bool, known: bool, distinct: bool) -> Json:
    """Do two different models describe the same chart here?"""
    if not certain:
        return {"status": DISPUTED, "why": "more than one panel matches"}
    if clash:
        return {"status": DISPUTED, "why": f"the readings disagree on {_ABOUT[clash]}"}
    if not known:
        return {"status": UNCONFIRMED, "why": UNKNOWN_CHART}
    if not distinct:
        return {"status": OBSERVED, "why": "not known to be read by two different models"}
    return {"status": CORROBORATED, "why": "two models describe this chart"}


def _mark_moved(charts: list[Json]) -> None:
    """A number each reading put on a different chart is on one of them: say so on both, choose neither."""
    lone: dict[str, list[tuple[int, int, Json]]] = {}
    for n, c in enumerate(charts):
        for lv in c["levels"]:
            said = lv["evidence"][-1].get("readings") or []
            if (
                lv["status"] == UNCONFIRMED
                and len(said) == 2
                and (said[0] is None) != (said[1] is None)
            ):
                if not why_not_a_number(lv["value"], lv["what"]):
                    lone.setdefault(plain(lv["value"]), []).append((n, int(said[0] is None), lv))
    for group in lone.values():
        for n, reader, lv in group:
            others = sorted({m + 1 for m, r, _ in group if m != n and r != reader})
            if others:
                why = f"the other reading puts it on chart {', '.join(map(str, others))}"
                set_status(lv, DISPUTED, about="panel", why=why)
