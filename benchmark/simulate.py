"""Made-up readers with made-up mistakes, to test the rules that combine readings.

THIS SAYS NOTHING ABOUT HOW WELL CLAUDE READS. The mistake rates below were chosen by hand before the first
run and are deliberately pessimistic. What it does show is what the rules do with known mistakes: how many
become false confirmations, and how many right numbers are left unconfirmed. Sorting is not simulated: every
picture goes straight to the two readings.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from .charts import Item, Label, Panel
from .roles import role
from .score import ROLES

DIGITS = "0123456789"


@dataclass(frozen=True)
class Rates:
    digit: float = 0.03  # one digit misread by one reader
    both: float = 0.004  # the same digit misread the same way by both: no rule can catch it
    missed: float = 0.05
    moved: float = 0.04  # put on another panel
    kind: float = 0.04  # called the wrong kind of label
    vague: float = 0.3  # called a tag
    fact: float = 0.03
    chart: float = 0.02  # wrong about whether there is a chart
    fooled: float = 0.01  # a second-look answer that is wrong
    swayed: float = 0.3  # says yes to a number that is there, but on another chart or kind of label


HARD = Rates(digit=0.15, both=0.015, missed=0.12, fact=0.08)
RATES = {"small": HARD, "blurry": HARD, "compressed": HARD}
WORDS = {
    "line": "line",
    "last price": "last price",
    "cursor": "cursor readout",
    "ladder": "ladder level",
}


def _slip(value: str, rng: random.Random) -> str:
    spots = [n for n, ch in enumerate(value) if ch.isdigit()]
    n = rng.choice(spots)
    return value[:n] + rng.choice([d for d in DIGITS if d != value[n]]) + value[n + 1 :]


def _shared(it: Item) -> dict[tuple[int, int], str]:
    """The mistakes both readers make."""
    rng, rate = random.Random(it.id + "/both"), RATES.get(it.category, Rates())
    return {
        (i, j): _slip(x.value, rng)
        for i, p in enumerate(it.panels)
        for j, x in enumerate(p.labels)
        if rng.random() < rate.both
    }


def _seen(x: Label, value: str) -> str:
    if not x.covered:
        return value
    n = len(value)
    return "".join(
        "?" if ch.isdigit() and 0.6 * n <= k < 0.8 * n else ch for k, ch in enumerate(value)
    )


def _chart(p: Panel, rng: random.Random, rate: Rates) -> dict[str, Any]:
    facts = {
        "symbol": p.symbol,
        "timeframe": p.timeframe,
        "chart_date": p.date,
        "source": "",
        "shows": "Price",
        "first_year": p.first_year,
        "last_year": p.last_year,
        "direction": p.direction,
    }
    if rng.random() < rate.fact:
        facts["symbol"] = p.symbol[:-1] + rng.choice("BCDFG")
    if p.date and rng.random() < rate.fact:
        facts["chart_date"] = p.date[:-1] + rng.choice("12345678")
    if p.first_year and rng.random() < rate.fact:
        facts["first_year"] = str(int(p.first_year) - 1)
    return {**facts, "levels": [], "written_notes": [], "indicators": [], "uncertain": []}


def read(it: Item, model: str) -> dict[str, Any]:
    """One reader's answer about one picture."""
    rng, rate, shared = (
        random.Random(f"{it.id}/{model}"),
        RATES.get(it.category, Rates()),
        _shared(it),
    )
    flip = rng.random() < rate.chart
    if flip:
        if it.is_chart:
            return {"is_chart": False, "charts": [], "sender_says": ""}
        ghost = Panel("TEXT", "", "", "", "", "", [Label("12.50", "line", 0.5)])
        it = Item(it.id, it.category, True, [ghost])
    charts = [_chart(p, rng, rate) for p in it.panels] if it.is_chart else []
    for i, p in enumerate(it.panels):
        for j, x in enumerate(p.labels):
            if rng.random() < rate.missed:
                continue
            value = _seen(x, shared.get((i, j), x.value))
            if rng.random() < rate.digit:
                value = _slip(value, rng)
            what = WORDS[x.role]
            if rng.random() < rate.vague:
                what = "tag"
            if rng.random() < rate.kind:
                what = rng.choice([w for w in WORDS.values() if w != WORDS[x.role]])
            to = rng.randrange(len(charts)) if rng.random() < rate.moved else i
            charts[to]["levels"].append({"value": value, "what": what})
    if rng.random() < 0.3:
        charts.reverse()
    return {"is_chart": bool(charts), "charts": charts, "sender_says": ""}


def second_look(it: Item) -> Any:
    """Answers "is this number there?" from the truth, with some mistakes.

    A number counts as there if it is on the chart and kind of label the question names. If it is somewhere
    else in the picture, a reader sometimes says yes all the same.
    """
    shared, rate = _shared(it), RATES.get(it.category, Rates())
    there = [
        (p, x.role, shared.get((i, j), x.value).replace(",", ""))
        for i, p in enumerate(it.panels)
        for j, x in enumerate(p.labels)
        if not x.covered
    ]

    def ask(model: str, views: Any, text: str, schema: Any, timeout: float = 0) -> Any:
        rng = random.Random(f"{it.id}/{model}/look")
        out = []
        for row in text.split("The list, as data:\n")[1].splitlines():
            n, _, rest = row.partition(". ")
            value, what, chart = rest.split(" | ")
            symbol, _, bars = chart.removeprefix("chart: ").partition(" ")
            same = [t for t in there if t[2] == value.replace(",", "")]
            yes = any(
                symbol == p.symbol
                and bars in ("", p.timeframe)
                and role(what, value) in ROLES[kind]
                for p, kind, _ in same
            )
            if same and not yes:
                yes = rng.random() < rate.swayed
            if rng.random() < rate.fooled:
                yes = not yes
            out.append({"number": int(n), "answer": "yes" if yes else "no"})
        return {"items": out}, {"model": f"{model}-simulated-1"}

    return ask
