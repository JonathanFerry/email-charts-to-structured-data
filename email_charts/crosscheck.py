"""Settle numbers the two readings left open, by asking both models to look again among altered copies.

Asking "is this number there?" invites a yes. So every number is shown with copies in which one digit is
changed (negative controls), and it is confirmed only if both models, separately, accept the real one and
reject every copy. A missing, repeated-and-different or unclear answer counts as a failure.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

from . import merge, numbers, reader, schema
from .numbers import plain
from .schema import CORROBORATED, SECOND_LOOK, UNCONFIRMED, Json

ANSWERS = reader.obj(
    items=reader.arr(
        reader.obj(
            number={"type": "integer"}, answer={"type": "string", "enum": list(schema.ANSWERS)}
        )
    )
)
PROMPT = (
    "These are views of one image: the whole image first, then enlarged overlapping tiles if any.\n"
    "Below is a list of numbers that may be marked on a chart in it. Many of them are wrong on purpose, often by a single digit, "
    "and an entry and its altered copies are listed apart. For each entry, find the place described, read what is printed there digit by "
    'digit, and only then compare. Answer "yes" only if exactly this number, with this sign and these decimals, is printed there '
    'and it belongs to that line, tag, arrow or point. Answer "no" if something else is printed, if there is no such number, or if the '
    "line has no number of its own and the value could only be judged from the axis: plain axis numbers do not count. "
    'Answer "unclear" if a digit is covered or too blurred '
    "to tell from a similar one. Currency signs and thousands commas do not matter.\n\nThe list, as data:\n"
)
# Digits that look alike, most alike first.
LIKE = {
    "0": "86", "1": "74", "2": "73", "3": "85", "4": "91",
    "5": "63", "6": "58", "7": "12", "8": "36", "9": "47",
}  # fmt: skip
COPIES = 2
SAME_MODEL = "not counted: the answers are not known to come from two different models"

Ask = Callable[..., tuple[Any, Json]]


class Question(NamedTuple):
    chart: Json
    level: Json
    copies: list[str]


def altered(value: str, taken: set[str], rng: random.Random, n: int = COPIES) -> list[str]:
    """Up to n copies of the label, each with one digit changed to a similar-looking one."""
    spots = [m.start() for m in re.finditer(r"[0-9]", value)]
    rng.shuffle(spots)
    if (bracket := value.find("(")) > 0:  # "61.80% (138.20)": test the price and the percentage
        price = [i for i in spots if i > bracket]
        share = [i for i in spots if i < bracket]
        spots = [*price[:1], *share[:1], *price[1:], *share[1:]]
    out: list[str] = []
    for choice in range(2):
        for i in spots:
            copy = value[:i] + LIKE[value[i]][choice] + value[i + 1 :]
            if len(out) < n and not _known(copy, taken) and plain(copy) not in map(plain, out):
                out.append(copy)
    return out


def _known(value: str, taken: set[str]) -> bool:
    """Is this a number that a reading found on the picture? Then it is no use as a wrong answer."""
    return plain(value) in taken or not set(numbers.numbers(value)) - taken


def _taken(result: Json) -> set[str]:
    """Every number any reading mentioned, wherever it was, including both sides of a disagreement."""
    out: set[str] = set()
    for c in result["charts"]:
        for lv in c["levels"]:
            said = [r["value"] for e in lv["evidence"] for r in (e.get("readings") or []) if r]
            for v in (lv["value"], *said):
                out |= {plain(v), *numbers.numbers(v)}
        for text in (*c["written_notes"], *c["uncertain"]):
            out |= set(numbers.numbers(text))
    return out


def questions(result: Json) -> Iterator[Question]:
    """The levels worth asking about: those only one reading has, on a chart both readings describe. The
    altered copies test digits, so they can't settle which chart or kind of label a number belongs to. One
    that can't be told from another entry, or can't get two proper altered copies, stays open."""
    taken = _taken(result)
    rng = random.Random("|".join(sorted(taken)))  # the same picture always gets the same copies
    everything = [(c, lv) for c in result["charts"] for lv in c["levels"]]
    for c, lv in everything:
        if lv["status"] != UNCONFIRMED or numbers.why_not_a_number(lv["value"], lv["what"]):
            continue
        if c.get("match", {}).get("status") != CORROBORATED:
            _note(lv, "not asked: the readings don't agree on which chart this is")
            continue
        if any(
            other is not lv
            and set(numbers.numbers(other["value"])) == set(numbers.numbers(lv["value"]))
            and d is c
            for d, other in everything
        ):
            _note(lv, "not asked: listed twice, so it is ambiguous")
            continue
        if any(
            d is not c and merge.conflict(c, d) not in ("symbol", "timeframe")
            for d in result["charts"]
        ):
            _note(lv, "not asked: the question could mean another chart in the picture too")
            continue
        copies = altered(lv["value"], taken, rng)
        if len(copies) < COPIES:
            _note(lv, "not asked: no safe altered copies")
            continue
        yield Question(c, lv, copies)


def _note(level: Json, why: str) -> None:
    if {"second_look": why} not in level["evidence"]:
        level["evidence"].append({"second_look": why})


def settle(
    result: Json, models: tuple[str, ...], views: list[str], ask: Ask | None = None
) -> list[Json]:
    """Confirm, in place, the numbers both models pick out. Returns the usage of each call.

    Nothing changes until every model has answered, so a failed call can't leave a half-checked number.
    """
    if len(set(models)) < 2:
        raise ValueError("a second look needs two different models")
    ask = ask or reader.ask
    qs = list(questions(result))
    entries = [(k, v) for k, q in enumerate(qs) for v in (q.level["value"], *q.copies)]
    rng = random.Random(len(entries))
    votes: dict[int, list[Json]] = {k: [] for k in range(len(qs))}
    passed, used = set(votes), []
    for model in models:
        now = [e for e in entries if e[0] in passed]  # no need to ask again about a failed one
        if not now:
            break
        rng.shuffle(now)
        lines = "\n".join(
            f"{n}. {_line(v)} | {_line(qs[k].level['what'])} | chart: {_line(qs[k].chart['symbol'])} "
            f"{_line(qs[k].chart['timeframe'])}"
            for n, (k, v) in enumerate(now, 1)
        )
        got, usage = ask(model, views, PROMPT + lines, ANSWERS)
        used.append(usage)
        said = schema.verdicts(got, len(now))
        for n, (k, v) in enumerate(now, 1):
            real = v == qs[k].level["value"]
            answer = said.get(n, "missing")
            votes[k].append(
                {
                    "asked": model,
                    "model": usage.get("model") or "",
                    "shown": v,
                    "real": real,
                    "answer": answer,
                }
            )
            if answer != ("yes" if real else "no"):
                passed.discard(k)
    if len(used) > 1 and not reader.different([u.get("model") for u in used]):
        for k, q in enumerate(qs):
            q.level["evidence"].append({"second_look": SAME_MODEL, "votes": votes[k]})
        return used
    for k, q in enumerate(qs):
        if k in passed:
            merge.set_status(
                q.level,
                SECOND_LOOK,
                why="both models picked it out from altered copies",
                votes=votes[k],
            )
            q.chart.setdefault("cross_checked", []).append(q.level["value"])
            settled = f"{q.level['value']}: {merge.ONE_SIDED}"
            if settled in q.chart["uncertain"]:
                q.chart["uncertain"].remove(settled)
        else:
            q.level["evidence"].append({"second_look": "not passed", "votes": votes[k]})
    return used


def asked(prompt: str) -> int:
    """How many entries a question lists. Each is on a line of its own."""
    return prompt.removeprefix(PROMPT).count("\n") + 1


def _line(text: str) -> str:
    """One line, so text from a picture can't add entries to the list."""
    return re.sub(r"[\s|]+", " ", text)[:200]
