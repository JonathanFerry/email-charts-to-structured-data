"""Scoring for the third external set: two programs on the same pictures. Locked before the first reading.

Each program is scored by the rules of the second set, unchanged, with the same seven thresholds. New is only the
comparison of the two programs, and what the new version has to reach beyond the seven.
"""

from __future__ import annotations

import random
from collections import Counter
from typing import Any

from . import external2_score

Json = dict[str, Any]
rules = external2_score.rules
CRITERIA, summarise, judged = rules.CRITERIA, rules.summarise, rules.judged
MATERIAL = 0.02  # a share that falls by more than this has got materially worse
ORDINARY = ("labelled, NCHS", "labelled, AHRQ", "labelled, Our World in Data")
COMPARED = (
    "confirmed numbers right",
    "labels confirmed right",
    "labels listed right",
    "facts given that are right",
    "true facts given right",
    "confirmed numbers on the right panel",
)
Counts = list[Counter[str]]


def changed(picture: Json, result: Json) -> Counter[str]:
    """Numbers that the new version read again in an enlarged label and changed: how many are now right, and how many
    were right before and are not any more?"""
    c: Counter[str] = Counter()
    who = rules.pair(result["charts"], picture["panels"])
    for i, chart in enumerate(result["charts"]):
        panel = picture["panels"][who[i]] if i in who else None
        good = set(rules.hits(chart["levels"], panel)) if panel else set()
        printed = {v.replace(",", "") for v in panel["labels"]} if panel else set()
        for k, x in enumerate(chart["levels"]):
            steps = x.get("evidence") or [{}]
            if not any("enlarged" in e for e in steps):
                continue
            said = {rules.number(s["value"]) for s in steps[0].get("readings") or [] if s}
            c["read enlarged"] += 1
            if rules.number(x["value"]) not in said:
                c["changed"] += 1
                c["changed, now right"] += k in good
                c["changed, was right before"] += bool(said & printed) and k not in good
    return c


def errors(pictures: list[Json], results: list[Json]) -> Json:
    """Mistakes by chart instead of by number, and numbers confirmed on the wrong one of two charts."""
    c: Counter[str] = Counter()
    for p, r in zip(pictures, results, strict=True):
        who = rules.pair(r["charts"], p["panels"])
        printed = {v.replace(",", "") for q in p["panels"] for v in q["labels"]}
        for i, chart in enumerate(r["charts"]):
            panel = p["panels"][who[i]] if i in who else None
            good = set(rules.hits(chart["levels"], panel)) if panel else set()
            bad = [x for k, x in enumerate(chart["levels"]) if x["sure"] and k not in good]
            c["charts with a confirmed number"] += any(x["sure"] for x in chart["levels"])
            c["charts with a wrong confirmed number"] += bool(bad)
            if len(p["panels"]) > 1:
                c["confirmed on the wrong panel"] += sum(rules.number(x["value"]) in printed for x in bad)  # fmt: skip
        c.update(changed(p, r))
    return dict(c)


def difference(new: Counts, old: Counts, name: str) -> Json:
    """New minus old, with a 95% interval from drawing whole pictures again, the same ones for both programs."""
    up, down = rules.MEASURES[name]
    rows = [
        tuple(sum(c[k] for k in keys) for c in (n, o) for keys in (up, down))
        for n, o in zip(new, old, strict=True)
    ]

    def gap(drawn: list[tuple[int, ...]]) -> float | None:
        a, b, c, d = (sum(r[i] for r in drawn) for i in range(4))
        return a / b - c / d if b and d else None

    rng = random.Random(rules.SEED)
    got = sorted(
        g for _ in range(rules.REPEATS) if (g := gap(rng.choices(rows, k=len(rows)))) is not None
    )
    low, high = got[int(0.025 * len(got))], got[int(0.975 * len(got)) - 1]
    here = gap(rows)
    return {
        "difference": round(here or 0.0, 4),
        "by_picture": [round(low, 4), round(high, 4)],
        "shown": low > 0 or high < 0,
    }


def compare(pictures: list[Json], new: list[Json], old: list[Json]) -> Json:
    counts = [[rules.grade(p, r) for p, r in zip(pictures, rs, strict=True)] for rs in (new, old)]
    groups = {"all": range(len(pictures))}
    for name in dict.fromkeys(p["category"] for p in pictures):
        groups[name] = [i for i, p in enumerate(pictures) if p["category"] == name]  # type: ignore[assignment]
    groups["ordinary charts"] = [i for i, p in enumerate(pictures) if p["category"] in ORDINARY]  # type: ignore[assignment]
    out: Json = {}
    for g, which in groups.items():
        out[g] = {}
        for m in COMPARED:
            shares = []
            for cs in counts:
                up, down = rules.MEASURES[m]
                shares.append([sum(cs[i][k] for i in which for k in ks) for ks in (up, down)])
            out[g][m] = {"new": shares[0], "old": shares[1]}
            if all(n for _, n in shares):
                out[g][m] |= difference([counts[0][i] for i in which], [counts[1][i] for i in which], m)  # fmt: skip
    return out


def accepted(summary: Json, compared: Json, mistakes: Json) -> Json:
    """What the new version has to reach. Each is a statement about these charts; `shown` in the comparison says
    whether a difference is more than chance could explain."""

    def share(group: str, name: str, side: str) -> float:
        good, n = compared[group][name][side]
        return good / n if n else 1.0

    def not_worse(group: str, name: str, by: float = 0.0) -> bool:
        return share(group, name, "new") >= share(group, name, "old") - by

    right, sure, listed = COMPARED[:3]
    return {
        "all seven criteria met": all(c["met"] for c in judged(summary).values()),
        "at least 75% of labels confirmed right": share("all", sure, "new") >= 0.75,
        "confirmed numbers right: at least 97.5%, and not below the old version": share("all", right, "new") >= 0.975 and not_worse("all", right),
        "labels listed right: not more than 2 points below the old version": not_worse("all", listed, MATERIAL),
        "ordinary charts: no share more than 2 points below the old version": all(not_worse("ordinary charts", m, MATERIAL) for m in (right, sure, listed)),
        "footnote charts: confirmed numbers right and labels confirmed right not below the old version": not_worse("footnotes", right) and not_worse("footnotes", sure),
        "no rightly read number changed into a wrong one": not mistakes.get("changed, was right before", 0) and mistakes.get("changed", 0) == mistakes.get("changed, now right", 0),
    }  # fmt: skip
