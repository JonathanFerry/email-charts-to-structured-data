"""The scoring rules, the same for every version and for simulated and live readings."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any

from .charts import PREFIX, Item, Label, Panel
from .roles import bars

# A reader may call a line's number a tag. It may not call a cursor readout anything else.
ROLES = {
    "line": ("line", "tag", ""),
    "last price": ("last price", "tag", "line", ""),
    "cursor": ("cursor",),
    "ladder": ("ladder", "fan", "tag", "line", ""),
}


# What each result of sorting means for a picture. "left out" is a decision that it is no chart, by Claude or
# because of its size. "failed" is no decision: the picture could not be used, so it earns no credit either way.
SORTED = {
    "chart": "passed on", "unsure": "passed on",
    "not_chart": "left out", "excluded": "left out",
    "unavailable": "failed", "unreadable": "failed", "unsupported": "failed",
}  # fmt: skip


def sorting(label: str, repeats: str = "") -> str:
    """What became of a picture. A repeat shares the fate of the image it repeats, whose label is `repeats`;
    without one, nothing was decided. An unknown label is an error, not a pass."""
    if label == "repeat":
        return SORTED[repeats] if repeats else "failed"
    return SORTED[label]


DASHES = {ord(d): "-" for d in "\u2212\u2013\u2014"}  # used for a minus
SPLIT = re.compile(r"[0-9.] +[0-9.]")  # "8 82.56" is not 882.56


def plain(value: str) -> str:
    """Commas go only where they separate thousands. Written apart from the code being scored."""
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", value).replace("$", "").translate(DASHES)


def matches(label: Label, value: str) -> bool:
    """The number, with or without the word printed in front of it: "Last 882.56" is what the picture says."""
    said = plain(value).lower().strip()
    if word := PREFIX.get(label.role, "").strip(" :").lower():
        said = re.sub(rf"^{word}( price)?[ :]+|[ :]+{word}( price)?$", "", said)
    return "".join(said.split(" ")) == plain(label.value).replace(" ", "") and not SPLIT.search(
        said
    )


def wilson(good: int, n: int) -> tuple[float, float]:
    """95% interval for a share. It assumes separate numbers; several come from one picture, so the real
    uncertainty is somewhat larger."""
    if not 0 <= good <= n:
        raise ValueError(f"{good} of {n} is not a share: something was counted twice")
    if not n:
        return 0.0, 1.0
    z, p = 1.96, good / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    low, high = (mid - half) / (1 + z * z / n), (mid + half) / (1 + z * z / n)
    return max(0.0, min(low, p)), min(1.0, max(high, p))


FACTS = (
    ("symbol", "symbol"), ("timeframe", "timeframe"), ("chart_date", "date"),
    ("first_year", "first_year"), ("last_year", "last_year"), ("direction", "direction"),
)  # fmt: skip


def _is(ch: dict[str, Any], p: Panel, panels: list[Panel]) -> bool:
    """Can this chart be that panel? It needs the panel's symbol. If other panels have the same symbol, the
    timeframe and the date must not be theirs instead."""
    if ch["symbol"] != p.symbol:
        return False
    for key, name in (("timeframe", "timeframe"), ("chart_date", "date")):
        said = bars(ch.get(key) or "")
        others = {getattr(q, name) for q in panels if q is not p and q.symbol == p.symbol}
        if said and said != getattr(p, name) and said in others:
            return False
    return True


def _facts_right(ch: dict[str, Any], p: Panel) -> int:
    return sum(
        bool(ch.get(k)) and (bars(ch[k]) if k == "timeframe" else ch[k]) == getattr(p, name)
        for k, name in FACTS
    )


def pair(charts: list[dict[str, Any]], panels: list[Panel], role_of: Any) -> dict[int, int]:
    """Which chart is which panel. Every panel is used at most once, so a chart given twice counts once.

    Of all ways to do that, the one with the most right facts, then the most right labels.
    """
    # best[panels used so far] = (score, who is who)
    best: dict[int, tuple[int, dict[int, int]]] = {0: (0, {})}
    for i, ch in enumerate(charts):
        gains = {
            j: 1000 * (1 + _facts_right(ch, p)) + len(_hits(ch["levels"], p, role_of))
            for j, p in enumerate(panels)
            if _is(ch, p, panels)
        }
        for used, (score, who) in list(best.items()):
            for j, gain in gains.items():
                now = used | 1 << j
                if not used & 1 << j and score + gain > best.get(now, (-1, {}))[0]:
                    best[now] = (score + gain, {**who, i: j})
    return max(best.values(), key=lambda b: b[0])[1]


def _hits(levels: list[dict[str, Any]], p: Panel, role_of: Any) -> dict[int, int]:
    """Which entry is which label: as many as possible, each used once, confirmed entries first."""
    taken: dict[int, int] = {}

    def place(i: int, tried: set[int]) -> bool:
        x = levels[i]
        for j, label in enumerate(p.labels):
            if j in tried or not matches(label, x["value"]):
                continue
            if role_of(x["what"], x["value"]) not in ROLES[label.role]:
                continue
            tried.add(j)
            if j not in taken or place(taken[j], tried):
                taken[j] = i
                return True
        return False

    for i in sorted(range(len(levels)), key=lambda i: not levels[i]["sure"]):
        place(i, set())
    return {i: j for j, i in taken.items()}


def grade(it: Item, result: dict[str, Any], role_of: Any) -> Counter[str]:
    """Count one picture. Each true panel and each true label can be used once.

    right = the number, on the right panel, as a kind of label it can be. misplaced = the number is in the
    picture, but not there, or given once too often. wrong = not in the picture.
    """
    c: Counter[str] = Counter(pictures=1)
    charts = result["charts"]
    if it.is_chart:
        c["picture " + ("found" if charts else "missed")] += 1
    else:
        c["false picture" if charts else "no chart"] += 1
    if label := result.get("sorted"):  # live runs only
        c[
            f"sort {'chart' if it.is_chart else 'other'} {sorting(label, result.get('repeats', ''))}"
        ] += 1
        c["sort repeat"] += label == "repeat"
    who = pair(charts, it.panels, role_of)
    c["panels"], c["charts"], c["panels found"] = len(it.panels), len(charts), len(who)
    c["labels"] = sum(len(p.labels) for p in it.panels)
    c["true facts"] = sum(bool(getattr(p, name)) for p in it.panels for _, name in FACTS)
    for i, ch in enumerate(charts):
        p = it.panels[who[i]] if i in who else None
        hits = _hits(ch["levels"], p, role_of) if p else {}
        for k, x in enumerate(ch["levels"]):
            kind = (
                "confirmed"
                if x["sure"]
                else "inferred"
                if x.get("status") == "inferred"
                else "open"
            )
            known = any(matches(t, x["value"]) for q in it.panels for t in q.labels)
            c[f"{kind} {'right' if k in hits else 'misplaced' if known else 'wrong'}"] += 1
        given = sum(bool(ch.get(k)) for k, _ in FACTS)
        c["facts"] += given  # blanks are left out here and count as missing from the true facts
        c["facts left blank"] += len(FACTS) - given
        c["facts right"] += _facts_right(ch, p) if p else 0
    return c


def _share(good: int, n: int) -> dict[str, Any]:
    lo, hi = wilson(good, n)
    share = round(good / n, 4) if n else None
    return {"good": good, "of": n, "share": share, "low": round(lo, 4), "high": round(hi, 4)}


def metrics(c: Counter[str]) -> dict[str, Any]:
    confirmed = sum(c[f"confirmed {v}"] for v in ("right", "misplaced", "wrong"))
    listed = confirmed + sum(
        c[f"{k} {v}"] for k in ("inferred", "open") for v in ("right", "misplaced", "wrong")
    )
    listed_right = c["confirmed right"] + c["inferred right"] + c["open right"]
    # Every sorted picture counts, also one that could not be used or that repeats another.
    sorted_ = {k: sum(c[f"sort {k} {v}"] for v in set(SORTED.values())) for k in ("chart", "other")}
    inferred = sum(c[f"inferred {v}"] for v in ("right", "misplaced", "wrong"))
    return {
        "pictures": c["pictures"],
        "confirmed numbers right": _share(c["confirmed right"], confirmed),
        "confirmed numbers in the picture": _share(
            c["confirmed right"] + c["confirmed misplaced"], confirmed
        ),
        "false confirmations among listed": _share(confirmed - c["confirmed right"], listed),
        "labels listed right": _share(listed_right, c["labels"]),
        "labels confirmed right": _share(c["confirmed right"], c["labels"]),
        "listed but not confirmed": _share(listed - confirmed, listed),
        "inferred numbers right": _share(c["inferred right"], inferred),
        "facts given that are right": _share(c["facts right"], c["facts"]),
        "true facts given right": _share(c["facts right"], c["true facts"]),
        "facts left blank": _share(c["facts left blank"], c["facts"] + c["facts left blank"]),
        # Three different questions: is there a chart in the picture, which panels, and what sorting did.
        "pictures said to have a chart that do": _share(
            c["picture found"], c["picture found"] + c["false picture"]
        ),
        "pictures with a chart noticed": _share(
            c["picture found"], c["picture found"] + c["picture missed"]
        ),
        "charts given that are a panel": _share(c["panels found"], c["charts"]),
        "panels found": _share(c["panels found"], c["panels"]),
        "sorting: pictures with a chart passed on": _share(
            c["sort chart passed on"], sorted_["chart"]
        ),
        "sorting: other pictures left out": _share(c["sort other left out"], sorted_["other"]),
        "sorting: pictures it could not use": _share(
            c["sort chart failed"] + c["sort other failed"], sum(sorted_.values())
        ),
        "sorting: repeats of another picture": _share(c["sort repeat"], sum(sorted_.values())),
    }


def summarise(graded: list[tuple[Item, Counter[str]]]) -> dict[str, Any]:
    by: dict[str, Counter[str]] = defaultdict(Counter)
    for it, c in graded:
        by["all"] += c
        by[it.category] += c
    return {k: metrics(v) for k, v in by.items()}
