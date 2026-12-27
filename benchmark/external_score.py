"""Scoring for the external set: real published charts. Locked together with the set, before the first run.

It differs from `score` because real charts have no trading symbol: a chart is matched to a panel by its numbers and
title. The meaning is the same. A number is right only with the right digits, on the right chart, and every printed
number can be used once.
"""

from __future__ import annotations

import itertools
import math
import random
import re
from collections import Counter
from typing import Any

from .score import wilson

Json = dict[str, Any]
# The thresholds of `run.CRITERIA`, unchanged. The one on pictures without a chart is missing: there are none here.
CRITERIA = {
    "confirmed numbers right": 0.975,
    "labels confirmed right": 0.75,
    "labels listed right": 0.90,
    "facts given that are right": 0.95,
    "true facts given right": 0.90,
    "panels found": 0.95,
    "pictures with a chart noticed": 0.95,
}
REPEATS, SEED = 10_000, 20261227

NUMBER = re.compile(r"(?<![\w.,])-?\d[\d,]*(?:\.\d+)?|(?<![\d.,])\.\d+")
# Raised footnote numbers, also several: 1,2 or 3-5, where the comma or dash may be an ordinary one.
RAISED = re.compile(
    "[\u2070\u00b9\u00b2\u00b3\u2074-\u207b]+([,\u2013-][\u2070\u00b9\u00b2\u00b3\u2074-\u207b]+)*"
)
MARKS = dict.fromkeys(map(ord, "*\u2020\u2021\u00a7\u00b6#%$"))  # footnote signs and units
COMMON = frozenset(
    "a an and at by for from in of on or the to with who had were was ages age older past united states".split()
)


def number(value: str) -> str:
    """The one number an entry gives, or "" if that is not clear. Footnote numbers count as part of the number
    unless they are written as superscripts: a reader who turns a raised 1 and 58.2 into 158.2 is wrong."""
    said = re.sub(r"<sup>.*?</sup>|\^\{[^}]*\}|\^\([^)]*\)", "", value)
    said = RAISED.sub("", said)
    said = said.translate(MARKS).translate({0x2212: "-"}).strip()
    if "?" in said or re.search(r"\d[ ,]+\d[\d,]*\.\d", re.sub(r"\d,(?=\d{3}(?!\d))", "0", said)):
        return ""  # an unclear digit, or "1 58.2"
    found = [n.rstrip(",") for n in NUMBER.findall(said)]
    if len(found) > 1:  # "65 and older: 18.2" names a group too
        found = [n for n in found if "." in n]
    return found[0].replace(",", "") if len(found) == 1 else ""


def words(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]+", text.lower())} - COMMON - {""}


def topic(title: str) -> set[str]:
    """What a chart is about: its title up to the place, time and groups."""
    return words(re.split(r", by |: United States", title)[0])


def same_topic(chart: Json, panel: Json) -> bool:
    """At least half of the words of the title's subject are given."""
    want = topic(panel["title"])
    return 2 * len(want & words(f"{chart['shows']} {chart['symbol']}")) >= len(want)


def facts(chart: Json, panel: Json) -> dict[str, bool | None]:
    """For each fact: right, wrong, or None if left blank."""
    source = chart["source"].lower()
    parts = [p.strip().lower() for p in panel["source"].split(",")]
    names = [p for p in parts if re.match(r"national ", p)] + ["nchs"]
    ok = {
        "first_year": chart["first_year"] in panel["first_year"],
        "last_year": chart["last_year"] in panel["last_year"],
        "chart_date": chart["chart_date"][:4] in panel["last_year"],
        "source": any(n in source for n in names),
        "shows": same_topic(chart, panel),
    }
    return {k: v if chart[k] else None for k, v in ok.items()}


def needed(panel: Json) -> tuple[str, ...]:
    """Facts every reading should have. The years are the ends of a time axis, so only trends need them."""
    return ("chart_date", "source", "shows") + (
        () if panel["labels"] else ("first_year", "last_year")
    )


def hits(levels: list[Json], panel: Json) -> list[int]:
    """Entries that are a number printed in this panel. Each printed number is used once, by confirmed entries first."""
    left = Counter(v.replace(",", "") for v in panel["labels"])
    out = []
    for i in sorted(range(len(levels)), key=lambda i: not levels[i]["sure"]):
        if left[n := number(levels[i]["value"])] > 0:
            left[n] -= 1
            out.append(i)
    return out


def pair(charts: list[Json], panels: list[Json]) -> dict[int, int]:
    """Which chart is which panel: the way with the most right numbers, then the most right facts. A chart that has
    neither a number nor the topic of a panel is not that panel."""

    def gain(c: Json, p: Json) -> int:
        n = len(hits(c["levels"], p))
        if not n and not same_topic(c, p):
            return -1
        return 100 * n + 10 * same_topic(c, p) + sum(v is True for v in facts(c, p).values())

    gains = [[gain(c, p) for p in panels] for c in charts]
    best: tuple[int, dict[int, int]] = (0, {})
    slots = [*range(len(charts)), *([None] * len(panels))]
    for way in set(itertools.permutations(slots, len(panels))):
        who = {i: j for j, i in enumerate(way) if i is not None and gains[i][j] >= 0}
        total = sum(1 + gains[i][j] for i, j in who.items())
        if (total, sorted(who.items(), reverse=True)) > (
            best[0],
            sorted(best[1].items(), reverse=True),
        ):
            best = (total, who)
    return best[1]


def grade(picture: Json, result: Json) -> Counter[str]:
    """Count one picture. right = printed there; misplaced = printed in the picture, but on another chart or given once
    too often; wrong = any other number, also one that belongs to an axis."""
    c: Counter[str] = Counter()
    panels, charts = picture["panels"], result["charts"]
    who = pair(charts, panels)
    c["pictures"], c["noticed"] = 1, bool(charts)
    c["passed on"] = result["sorted"] in ("chart", "unsure")
    c["panels"], c["charts"], c["panels found"] = len(panels), len(charts), len(who)
    c["labels"] = sum(len(p["labels"]) for p in panels)
    c["needed facts"] = sum(len(needed(p)) for p in panels)
    printed = {v.replace(",", "") for p in panels for v in p["labels"]}
    for i, ch in enumerate(charts):
        p = panels[who[i]] if i in who else None
        good = set(hits(ch["levels"], p)) if p else set()
        for k, x in enumerate(ch["levels"]):
            kind = "confirmed" if x["sure"] else "inferred" if x["status"] == "inferred" else "open"
            there = number(x["value"]) in printed
            c[f"{kind} {'right' if k in good else 'misplaced' if there else 'wrong'}"] += 1
        if p is None:
            given = sum(
                bool(ch[k]) for k in ("first_year", "last_year", "chart_date", "source", "shows")
            )
            c["facts given"] += given
            continue
        for name, ok in facts(ch, p).items():
            c["facts given"] += ok is not None
            c["facts right"] += ok is True
            c[f"{name} given"] += ok is not None
            c[f"{name} right"] += ok is True
            c["needed facts right"] += ok is True and name in needed(p)
        if not p.get("one_line"):
            c["direction due blank"] += 1
            c["direction blank"] += not ch["direction"]
    return c


MEASURES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "confirmed numbers right": (
        ("confirmed right",),
        ("confirmed right", "confirmed misplaced", "confirmed wrong"),
    ),
    "confirmed numbers in the picture": (
        ("confirmed right", "confirmed misplaced"),
        ("confirmed right", "confirmed misplaced", "confirmed wrong"),
    ),
    "labels confirmed right": (("confirmed right",), ("labels",)),
    "labels listed right": (("confirmed right", "inferred right", "open right"), ("labels",)),
    "labels listed right, not confirmed": (("inferred right", "open right"), ("labels",)),
    "facts given that are right": (("facts right",), ("facts given",)),
    "true facts given right": (("needed facts right",), ("needed facts",)),
    "first year, if given": (("first_year right",), ("first_year given",)),
    "last year, if given": (("last_year right",), ("last_year given",)),
    "date of the data, if given": (("chart_date right",), ("chart_date given",)),
    "source, if given": (("source right",), ("source given",)),
    "topic, if given": (("shows right",), ("shows given",)),
    "direction left blank where it should be": (("direction blank",), ("direction due blank",)),
    "panels found": (("panels found",), ("panels",)),
    "charts given that are a panel": (("panels found",), ("charts",)),
    # Of the confirmed numbers that the picture does show: how many are on the right chart?
    "confirmed numbers on the right panel": (
        ("confirmed right",),
        ("confirmed right", "confirmed misplaced"),
    ),
    "pictures with a chart noticed": (("noticed",), ("pictures",)),
    "sorting: pictures passed on": (("passed on",), ("pictures",)),
}  # fmt: skip


def exact(good: int, n: int) -> tuple[float, float]:
    """95% interval of Clopper and Pearson for a share of independent things."""

    def most(k: int, p: float) -> float:
        return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))

    def solve(k: int, want: float) -> float:
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if most(k, mid) > want else (lo, mid)
        return lo

    if not n:
        return 0.0, 1.0
    return (solve(good - 1, 0.975) if good else 0.0), (solve(good, 0.025) if good < n else 1.0)


def resampled(pairs: list[tuple[int, int]]) -> tuple[float, float] | None:
    """95% interval that takes whole pictures, not numbers, as independent: draw as many pictures again, 10,000 times.
    None if every picture gives the same share, where drawing again can't show any uncertainty."""
    pairs = [p for p in pairs if p[1]]
    if len({g / n for g, n in pairs}) < 2:
        return None
    rng, got = random.Random(SEED), []
    for _ in range(REPEATS):
        drawn = rng.choices(pairs, k=len(pairs))
        got.append(sum(g for g, _ in drawn) / sum(n for _, n in drawn))
    got.sort()
    return got[int(0.025 * REPEATS)], got[int(0.975 * REPEATS) - 1]


def measure(counts: list[Counter[str]], name: str) -> Json:
    up, down = MEASURES[name]
    pairs = [(sum(c[k] for k in up), sum(c[k] for k in down)) for c in counts]
    good, n = sum(g for g, _ in pairs), sum(n for _, n in pairs)
    lo, hi = wilson(good, n)
    out: Json = {
        "good": good,
        "of": n,
        "share": round(good / n, 4) if n else None,
        "if_independent": [round(lo, 4), round(hi, 4)],
    }
    drawn = resampled(pairs)
    out["by_picture"] = [round(x, 4) for x in drawn] if drawn else None
    with_any = [(g, n) for g, n in pairs if n]
    clean = sum(g == n for g, n in with_any)
    # Pictures without any mistake. This holds however strongly the numbers of one picture depend on each other.
    out["perfect_pictures"] = {
        "good": clean,
        "of": len(with_any),
        "exact": [round(x, 4) for x in exact(clean, len(with_any))],
    }
    return out


def summarise(pictures: list[Json], results: list[Json]) -> Json:
    counts = [grade(p, r) for p, r in zip(pictures, results, strict=True)]
    groups = {"all": counts}
    for category in dict.fromkeys(p["category"] for p in pictures):
        groups[category] = [
            c for p, c in zip(pictures, counts, strict=True) if p["category"] == category
        ]
    out: Json = {
        g: {"pictures": len(cs), **{m: measure(cs, m) for m in MEASURES}}
        for g, cs in groups.items()
    }
    total: Counter[str] = sum(counts, Counter())
    kinds = [
        f"{k} {v}"
        for k in ("confirmed", "inferred", "open")
        for v in ("right", "misplaced", "wrong")
    ]
    out["counts"] = {k: total[k] for k in ("labels", *kinds)}
    out["by picture"] = {
        p["id"]: {k: c[k] for k in ("labels", *kinds, "charts") if c[k]}
        for p, c in zip(pictures, counts, strict=True)
    }
    return out


def judged(summary: Json) -> Json:
    """Each criterion: what is needed, what was reached, and whether it is met. For the first, also whether the lower
    end of the interval by picture reaches it: only then does this set by itself support the claim."""
    out: Json = {}
    for name, least in CRITERIA.items():
        m = summary["all"][name]
        share = m["good"] / (m["of"] or 1)
        out[name] = {"needed": least, "reached": round(share, 4), "met": share >= least}
    low = summary["all"]["confirmed numbers right"]["by_picture"]
    # None: every picture gave the same share, so there is no interval to judge by.
    out["confirmed numbers right"]["interval_reaches_it"] = low[0] >= 0.975 if low else None
    return out
