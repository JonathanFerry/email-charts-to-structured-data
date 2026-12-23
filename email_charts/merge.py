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
        "value": source["value"],
        "what": source["what"],
        "role": role(source["what"], source["value"]),
    }
    set_status(level, status, **evidence)
    return level


# --- Which charts are the same panel ----------------------------------------------------------------
class Pair(NamedTuple):
    first: int
    second: int
    conflict: str = ""  # the symbol or timeframe the readings disagree on
    certain: bool = True  # False: other panels match just as well


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", text.lower())) - {"the", "and", "with", "chart", "price"}


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def conflict(x: Json, y: Json) -> str:
    """The identifying field on which two charts contradict each other. A blank contradicts nothing."""
    if x["symbol"] and y["symbol"] and not numbers.same_symbol(x["symbol"], y["symbol"]):
        return "symbol"
    a, b = numbers.timeframe(x["timeframe"]), numbers.timeframe(y["timeframe"])
    return "timeframe" if a and b and a != b else ""


def _likeness(x: Json, y: Json) -> float:
    """How strongly two entries look like the same panel; 0 means there is no reason to think so."""
    vx, vy = ({plain(lv["value"]) for lv in c["levels"]} for c in (x, y))
    shared, share = len(vx & vy), _overlap(vx, vy)
    if conflict(x, y):  # one panel can get two names, but then the numbers have to say so
        return share if shared >= 3 and share >= 0.5 else 0.0
    symbol = numbers.same_symbol(x["symbol"], y["symbol"])
    shows = _overlap(_words(x["shows"]), _words(y["shows"]))
    if not (symbol or shared >= 2 or share >= 0.5 or shows >= 0.5):
        return 0.0
    bars = bool(x["timeframe"]) and bool(y["timeframe"])
    exact = symbol and numbers.symbol(x["symbol"]) == numbers.symbol(y["symbol"])
    return 0.01 + symbol + exact + bars + 2 * share + 0.5 * shows


def pairs(a: list[Json], b: list[Json]) -> list[Pair]:
    """One-to-one, best evidence first. Charts without a counterpart are left out."""
    if len(a) == len(b) == 1:  # one picture, one chart in each reading: necessarily the same one
        return [Pair(0, 0, conflict(a[0], b[0]))]
    scores = {
        (i, j): s
        for i, x in enumerate(a)
        for j, y in enumerate(b)
        if (s := round(_likeness(x, y), 6))
    }
    out, todo = [], dict(scores)
    while todo:
        best = max(todo.values())
        ties = [k for k, s in todo.items() if s == best]
        i, j = min(ties, key=lambda k: (abs(k[0] - k[1]), k))
        # Judged on every score, not only those left: when two panels are alike, both are ambiguous.
        rival = any(
            s == best and k != (i, j) and (k[0] == i or k[1] == j) for k, s in scores.items()
        )
        out.append(Pair(i, j, conflict(a[i], b[j]), not rival))
        todo = {k: s for k, s in todo.items() if k[0] != i and k[1] != j}
    return sorted(out)


# --- Numbers on one pair of charts ------------------------------------------------------------------
def _apart(a: str, b: str) -> int | None:
    """Characters that differ between two values of equal length; None if they can't be the same label."""
    if len(a) != len(b) or any((x in ".(%)-") != (y in ".(%)-") for x, y in zip(a, b, strict=True)):
        return None
    return sum(x != y for x, y in zip(a, b, strict=True))


def _blend(a: str, b: str) -> str:
    """a's layout, with ? wherever the two readings show different digits."""
    other = iter(plain(b))
    return "".join(
        ch if numbers.is_filler(ch) else (ch if ch.lower() == next(other) else "?") for ch in a
    )


def levels(
    a: list[Json], b: list[Json], conflict: str = "", certain: bool = True, independent: bool = True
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
        elif not independent:
            out[i] = observation(x, OBSERVED, why="the same model read it twice", **said)
        elif not certain:
            out[i] = observation(
                x, DISPUTED, about="panel", why="more than one panel matches", **said
            )
        elif conflict:
            out[i] = observation(
                x, DISPUTED, about=conflict, why=f"the readings disagree on the {conflict}", **said
            )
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
        x, y = numbers.numbers(a[i]["value"]), numbers.numbers(b[j]["value"])
        return bool(x) and x == y and same_role(roles_a[i], roles_b[j])

    match(lambda i, j: equal(i, j) and roles_a[i] == roles_b[j])
    match(lambda i, j: equal(i, j) and same_role(roles_a[i], roles_b[j]))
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

    alone = [(x, 0) for i, x in enumerate(a) if out[i] is None] + [(b[j], 1) for j in left]
    result = [x for x in out if x is not None]
    for x, reader in alone:
        why = (
            why_not_a_number(x["value"], x["what"])
            or "only one of two readings has it on this chart"
        )
        readings: list[Json | None] = [None, None]
        readings[reader] = _said(x)
        result.append(observation(x, UNCONFIRMED, why=why, readings=readings))
        notes.append(f"{x['value']}: {why}")
    return result, notes


def _said(x: Json) -> Json:
    return {"value": x["value"], "what": x["what"]}


# --- Whole charts -----------------------------------------------------------------------------------
_NAMES = {k: k.replace("_", " ") for k in METADATA}


def _same_field(k: str, x: str, y: str) -> bool:
    if k == "symbol":
        return numbers.same_symbol(x, y)
    if k == "timeframe":
        return numbers.timeframe(x) == numbers.timeframe(y)
    if k in ("source", "shows"):
        a, b = _words(x), _words(y)
        return x.lower() == y.lower() or bool(a & b)
    return x == y


def _metadata(x: Json, y: Json, independent: bool) -> tuple[Json, Json, list[str]]:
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
        if p and q and _same_field(k, p, q):
            status[k] = {"status": CORROBORATED if independent else OBSERVED, "readings": [p, q]}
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
    known = {re.sub(r"[^a-z0-9]", "", t.lower()) for t in x}
    extra = [t for t in y if re.sub(r"[^a-z0-9]", "", t.lower()) not in known]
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


ONE_READING = "this chart was described in only one of two readings"


def readings(a: Json, b: Json, independent: bool = True) -> Json:
    """Merge two whole results. `independent` is False if both came from the same model."""
    charts, used_a, used_b = [], set(), set()
    for i, j, clash, certain in pairs(a["charts"], b["charts"]):
        x, y = a["charts"][i], b["charts"][j]
        used_a.add(i)
        used_b.add(j)
        fields, status, notes = _metadata(x, y, independent)
        lv, more = levels(x["levels"], y["levels"], clash, certain, independent)
        written, n1 = _union(x["written_notes"], y["written_notes"], "note")
        studies, n2 = _union(x["indicators"], y["indicators"], "indicator")
        unsure = _union(x["uncertain"], y["uncertain"], "")[0]
        if not certain:
            notes.append("the readings list several similar charts; which is which is unclear")
        c = {**fields, "levels": lv, "written_notes": written, "indicators": studies}
        charts.append((i, {**c, "uncertain": unsure + notes + n1 + n2 + more, "metadata": status}))
    for side, r, used in ((0, a, used_a), (1, b, used_b)):
        for i, c in enumerate(r["charts"]):
            if i not in used:
                solo = alone(c, side, UNCONFIRMED, "only one of two readings has this chart")
                solo["uncertain"].append(ONE_READING)
                charts.append((i + side * 1000, solo))
    out = [c for _, c in sorted(charts, key=lambda t: t[0])]
    _mark_moved(out)
    agree = a["is_chart"] == b["is_chart"]
    status_ = (CORROBORATED if independent else OBSERVED) if agree else DISPUTED
    if not agree:
        for c in out:
            c["uncertain"].insert(0, "one of the two readings found no chart in this picture")
    return {
        "is_chart": bool(out),
        "presence": {"status": status_, "readings": [a["is_chart"], b["is_chart"]]},
        "charts": out,
        "sender_says": a["sender_says"] or b["sender_says"],
    }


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
