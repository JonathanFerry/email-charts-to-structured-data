"""Check percentage ladders (Fibonacci levels such as "61.80% (138.20)") with arithmetic instead of AI.

Every price on one ladder is start + share x range, so a misread digit stands out and a hidden one can be
worked out. Only confirmed labels (two models agree) may define a ladder, and it takes at least four of
them. What arithmetic adds is marked as inferred, never as read:

- a hidden or doubtful label gets a value only if exactly one fits, with at most one digit read differently;
- a confirmed label that contradicts its ladder is marked disputed and keeps the value that was read;
- a label whose percentage the ladder already has may belong to a second ladder, so it is left alone.

Prices are compared as decimals, so rounding is the only difference allowed: 1.5 units of the last printed
digit, plus 0.01 percentage points of the range for the rounding of the percentage itself.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import NamedTuple

from .merge import set_status
from .numbers import plain
from .schema import DISPUTED, INFERRED, Json, is_confirmed

LABEL = re.compile(
    r"^\s*(-?[0-9?]+(?:\.[0-9?]+)?)\s*(%?)\s*\(\s*(-?\$?[0-9?][0-9?,]*(?:\.[0-9?]+)?)\s*\)\s*$"
)
USUAL = tuple(
    map(
        Decimal,
        "0 12.5 14.6 20 21.4 23.6 25 33.33 38.2 50 60 61.8 66.66 70.7 75 76.4 78.6 80 87.5 88.6 100 "
        "127.2 138.2 141.4 150 161.8 200 261.8 361.8 423.6".split(),
    )
)
ANCHORS = 4
MOST_PRICES = 10_000


@dataclass
class Label:
    share: str
    pct: str
    price: str

    @property
    def known(self) -> bool:
        return "?" not in self.share + self.price

    @property
    def places(self) -> int:
        return len(self.price.partition(".")[2])

    @property
    def unit(self) -> int:
        return 100 if self.pct else 1


class Line(NamedTuple):
    base: Decimal
    slope: Decimal
    tolerance: Decimal
    shares: frozenset[Decimal]
    rows: frozenset[int]

    def price(self, share: Decimal) -> Decimal:
        return self.base + self.slope * share

    def reach(self, places: int) -> Decimal:
        """How far rounding can move a printed price from the computed one."""
        return self.tolerance + Decimal(3) / 2 / Decimal(10**places)

    def prices(self, share: str, places: int) -> list[str]:
        """Every price that could be printed for this percentage, or none if that is too many to tell."""
        unit, exact = Decimal(1) / 10**places, self.price(Decimal(share))
        low = ((exact - self.reach(places)) / unit).to_integral_value(ROUND_CEILING)
        high = ((exact + self.reach(places)) / unit).to_integral_value(ROUND_FLOOR)
        if high - low > MOST_PRICES:
            return []
        return [f"{(low + k) * unit:.{places}f}" for k in range(int(high - low) + 1)]

    def fits(self, label: Label) -> bool:
        return bool(
            abs(self.price(Decimal(label.share)) - Decimal(label.price)) <= self.reach(label.places)
        )


def parse(value: str) -> Label | None:
    m = LABEL.match(value)
    if not m or (not m[2] and "." not in m[1] and m[1] not in ("0", "1", "2")):
        return None
    return Label(m[1], m[2], m[3].replace(",", "").replace("$", ""))


def _through(p: Label, q: Label) -> Line | None:
    x1, y1, x2, y2 = (Decimal(t) for t in (p.share, p.price, q.share, q.price))
    if x1 == x2 or y1 == y2:
        return None
    slope = (y2 - y1) / (x2 - x1)
    return Line(
        y1 - slope * x1, slope, abs(slope) * p.unit / 10000, frozenset((x1, x2)), frozenset()
    )


MOST_LABELS = 80  # labels compared pair by pair; no real chart has more, and a hostile one could take for ever


def lines(anchors: list[tuple[int, Label]]) -> list[Line]:
    """Ladders that at least four confirmed labels support, best supported first. A label is used once."""
    found: list[Line] = []
    left = list(anchors[:MOST_LABELS])
    while len(left) >= ANCHORS:
        best: tuple[int, list[tuple[int, Label]]] | None = None
        for n, (_, p) in enumerate(left):
            for _, q in left[n + 1 :]:
                line = _through(p, q)
                if line is None:
                    continue
                on = [(k, r) for k, r in left if line.fits(r)]
                count = len({Decimal(r.share) for _, r in on})
                if count >= ANCHORS and (best is None or count > best[0]):
                    best = (count, on)
        if best is None:
            break
        on = best[1]
        ends = [f(on, key=lambda kr: Decimal(kr[1].share))[1] for f in (min, max)]
        line = _through(*ends)  # through the two labels furthest apart: least rounding error
        if line is None:
            break
        rows = frozenset(k for k, _ in on)
        found.append(line._replace(shares=frozenset(Decimal(r.share) for _, r in on), rows=rows))
        left = [(k, r) for k, r in left if k not in rows]
    return found


def _misread(seen: str, true: str) -> int | None:
    """How many visible characters differ; hidden ones (?) match anything. None if the lengths differ."""
    if len(seen) != len(true):
        return None
    return sum(a not in (b, "?") for a, b in zip(seen, true, strict=True))


def _candidates(label: Label, found: list[Line]) -> set[tuple[str, str]]:
    """The (share, price) pairs that explain what was read: every visible digit fits, or all but one.

    Every price that rounding allows is tried, so a hidden last digit usually has several answers."""
    seen = sum(ch.isdigit() for ch in label.price)
    if seen < 2 or seen + sum(ch.isdigit() for ch in label.share) < 4:
        return set()
    places = len(label.share.partition(".")[2])
    scale = 1 if label.pct else 100
    shares = {f"{u / scale:.{places}f}" for u in USUAL}
    if "?" not in label.share and label.share in shares:
        shares.add(label.share)
    options: dict[int, set[tuple[str, str]]] = {}
    for line in found:
        for share in shares:
            if Decimal(share) in line.shares:
                continue  # the ladder already has this label
            a = _misread(label.share, share)
            if a is None:
                continue
            for price in line.prices(share, label.places):
                b = _misread(label.price, price)
                if b is not None and a + b <= 1:
                    options.setdefault(a + b, set()).add((share, price))
    return options[min(options)] if options else set()


def _written(share: str, price: str, like: str) -> str:
    """The worked-out numbers, laid out like the label that was read."""
    m = LABEL.match(like)
    if m is None:  # pragma: no cover - only called for values that parsed
        raise ValueError(like)
    out = f"{Decimal(price):,}" if "," in m[3] else price
    a, b = m.span(1), m.span(3)
    return (
        like[: a[0]] + share + like[a[1] : b[0]] + ("$" if "$" in m[3] else "") + out + like[b[1] :]
    )


def apply(levels: list[Json]) -> list[str]:
    """Check one chart's labels in place. Returns notes for the reader of the report."""
    notes = []
    for pct in ("%", ""):
        rows = [(k, r) for k, x in enumerate(levels) if (r := parse(x["value"])) and r.pct == pct]
        found = lines([(k, r) for k, r in rows if r.known and is_confirmed(levels[k])])
        if not found:
            continue
        used = frozenset().union(*(f.rows for f in found))
        for k, r in rows:
            if k not in used:
                notes += _judge(levels[k], r, found)
    return notes


def _was_read(value: str, level: Json) -> bool:
    """Where the two readings differ, arithmetic may choose between them but not overrule both."""
    said = [plain(r["value"]) for r in level["evidence"][0].get("readings") or [] if r]
    if len(said) < 2 or not len(said[0]) == len(said[1]) == len(plain(value)):
        return True
    return all(
        p == q or v in (p, q) or "?" in (p, q) for v, p, q in zip(plain(value), *said, strict=True)
    )


def _judge(level: Json, label: Label, found: list[Line]) -> list[str]:
    value = level["value"]
    if label.known:
        if any(f.fits(label) for f in found):
            level["evidence"].append({"arithmetic": "fits the ladder the confirmed labels define"})
            return []
        if any(Decimal(label.share) in f.shares for f in found):
            level["evidence"].append({"arithmetic": "repeats a percentage: maybe a second ladder"})
            return [f"{value} repeats a percentage of another ladder"]
    answers = _candidates(label, found)
    worked_out = _written(*next(iter(answers)), value) if len(answers) == 1 else ""
    if worked_out and not _was_read(worked_out, level):
        worked_out = ""
    if is_confirmed(level):
        extra = {"suggested": worked_out} if worked_out else {}
        set_status(level, DISPUTED, about="arithmetic", why="contradicts the other levels", **extra)
        return [
            f"{value} contradicts the other levels"
            + (f", which suggest {worked_out}" if worked_out else "")
        ]
    if worked_out:
        level["value"] = worked_out
        set_status(level, INFERRED, why="worked out from the other levels", read_as=value)
        return [f"{worked_out} worked out from the other levels; read as {value}"]
    if label.known:
        set_status(level, DISPUTED, about="arithmetic", why="contradicts the other levels")
        return [f"{value} does not fit the other levels; may be misread or from another ladder"]
    return []
