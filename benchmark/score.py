"""The scoring rules, the same for every version and for simulated and live readings."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any

from .charts import PREFIX, Item, Label

# A reader may call a line's number a tag. It may not call a cursor readout anything else.
ROLES = {
    "line": ("line", "tag", ""),
    "last price": ("last price", "tag", "line", ""),
    "cursor": ("cursor",),
    "ladder": ("ladder", "fan", "tag", "line", ""),
}


def plain(value: str) -> str:
    """Commas go only where they separate thousands. Written apart from the code being scored."""
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", value).replace("$", "").replace(" ", "")


def matches(label: Label, value: str) -> bool:
    """The number, with or without the word printed in front of it: "Last 882.56" is what the picture says."""
    want = {plain(label.value), plain(PREFIX.get(label.role, "") + label.value).lower()}
    return plain(value).lower() in want


def wilson(good: int, n: int) -> tuple[float, float]:
    """95% interval for a share. It assumes independent numbers; several come from one picture, so the
    real uncertainty is somewhat larger."""
    if not n:
        return 0.0, 1.0
    z, p = 1.96, good / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (mid - half) / (1 + z * z / n)), min(1.0, (mid + half) / (1 + z * z / n))


def grade(it: Item, result: dict[str, Any], role_of: Any) -> Counter[str]:
    """Count one picture. Each true label can be used once.

    right = the number, on the right panel, as a kind of label it can be. misplaced = the number is in the
    picture, but not there. wrong = not in the picture.
    """
    c: Counter[str] = Counter(pictures=1)
    said = bool(result["charts"])
    c[
        "chart " + ("found" if said else "missed")
        if it.is_chart
        else "false chart"
        if said
        else "no chart"
    ] += 1
    left = [(p.symbol, x) for p in it.panels for x in p.labels]
    c["labels"] = len(left)
    entries = [(ch["symbol"], x) for ch in result["charts"] for x in ch["levels"]]
    entries.sort(
        key=lambda e: not e[1]["sure"]
    )  # a confirmed entry gets first claim on a true label

    def fits(symbol: str, x: dict[str, Any], t: tuple[str, Label]) -> bool:
        return (
            t[0] == symbol
            and matches(t[1], x["value"])
            and role_of(x["what"], x["value"]) in ROLES[t[1].role]
        )

    for symbol, x in entries:
        kind = "confirmed" if x["sure"] else "inferred" if x.get("status") == "inferred" else "open"
        hit = next((t for t in left if fits(symbol, x, t)), None)
        if hit:
            left.remove(hit)
            verdict = "right"
        else:
            known = any(matches(t, x["value"]) for p in it.panels for t in p.labels)
            verdict = "misplaced" if known else "wrong"
        c[f"{kind} {verdict}"] += 1
    c["true facts"] = 6 * len(it.panels)
    truth = {p.symbol: p for p in it.panels}
    for ch in result["charts"]:
        p = truth.get(ch["symbol"])
        for key, want in (
            ("symbol", p.symbol if p else None),
            ("timeframe", p.timeframe if p else None),
            ("chart_date", p.date if p else None),
            ("first_year", p.first_year if p else None),
            ("last_year", p.last_year if p else None),
            ("direction", p.direction if p else None),
        ):
            if ch.get(key):  # blanks are left out here and counted as "facts left blank"
                c["facts"] += 1
                c["facts right"] += ch[key] == want
            else:
                c["facts left blank"] += 1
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
        "chart precision": _share(c["chart found"], c["chart found"] + c["false chart"]),
        "chart recall": _share(c["chart found"], c["chart found"] + c["chart missed"]),
    }


def summarise(graded: list[tuple[Item, Counter[str]]]) -> dict[str, Any]:
    by: dict[str, Counter[str]] = defaultdict(Counter)
    for it, c in graded:
        by["all"] += c
        by[it.category] += c
    return {k: metrics(v) for k, v in by.items()}
