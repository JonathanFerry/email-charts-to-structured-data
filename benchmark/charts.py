"""Made-up chart pictures whose every label is known, because this file drew it.

The truth comes from the drawing instructions, not from a person or a model reading the picture. Each
category makes one thing hard. `dev` is for trying things out; `holdout` is for the final measurement only
and is locked by a checksum in holdout.lock.json.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import random
from dataclasses import asdict, dataclass, field

from PIL import Image, ImageDraw, ImageFilter

PER_CATEGORY = {"dev": 6, "holdout": 20}
# The first holdout set was run during a code review, before the rules were final. The results of the second
# one were known when the rules were changed after the second audit. So both were replaced.
SEEDS = {"holdout": "holdout-3"}
CATEGORIES = (
    *(
        "plain",
        "two panels",
        "same number twice",
        "same symbol twice",
        "ladder",
        "two ladders",
        "signs",
        "cursor readout",
    ),
    *("small", "wide", "blurry", "compressed", "covered digits", "screenshot", "not a chart"),
)
HERE = os.path.dirname(os.path.abspath(__file__))
TIMEFRAMES = ("Daily", "Weekly", "Monthly", "60 min")
SHARES = (0, 23.6, 38.2, 50, 61.8, 78.6, 100)


@dataclass
class Label:
    value: str
    role: str  # line, last price, cursor, ladder
    y: float  # height in the panel, 0 = bottom
    covered: bool = False


@dataclass
class Panel:
    symbol: str
    timeframe: str
    date: str
    first_year: str
    last_year: str
    direction: str
    labels: list[Label] = field(default_factory=list)


@dataclass
class Item:
    id: str
    category: str
    is_chart: bool
    panels: list[Panel]


def _panel(rng: random.Random) -> Panel:
    first = rng.randint(2015, 2023)
    last = rng.randint(first + 1, 2025)
    return Panel(
        "".join(rng.choice("BCDFGHJKLMNPQRSTVWXZ") for _ in range(4)),
        rng.choice(TIMEFRAMES),
        f"{last}-{rng.randint(1, 12):02}-{rng.randint(1, 28):02}",
        str(first),
        str(last),
        rng.choice(("up", "down")),
        [],
    )


def _lines(rng: random.Random, p: Panel, lo: float, hi: float, n: int) -> None:
    for k in range(n):
        y = (k + rng.uniform(0.25, 0.75)) / n
        p.labels.append(Label(f"{lo + y * (hi - lo):,.2f}", "last price" if k == 0 else "line", y))


def _ladder(p: Panel, lo: float, hi: float, bottom: float, top: float) -> None:
    for s in SHARES:
        y = bottom + (top - bottom) * (1 - s / 100)
        p.labels.append(Label(f"{s:.2f}% ({lo + y * (hi - lo):,.2f})", "ladder", y))


def _gap(others: list[float], bottom: float, top: float) -> float:
    return min(abs(bottom + (top - bottom) * (1 - s / 100) - y) for s in SHARES for y in others)


def item(split: str, category: str, n: int) -> Item:
    rng = random.Random(f"{SEEDS.get(split, split)}/{category}/{n}")
    if category == "not a chart":
        return Item(f"{split}-{category}-{n}".replace(" ", "_"), category, False, [])
    panels = []
    for _ in range(
        2 if category in ("two panels", "same number twice", "same symbol twice") else 1
    ):
        lo = round(rng.uniform(20, 3000), 2)
        hi = lo * rng.uniform(1.2, 1.8)
        if category == "signs":
            lo, hi = -rng.uniform(20, 90), rng.uniform(20, 90)
        p = _panel(rng)
        if category in ("ladder", "covered digits"):
            _ladder(p, lo, hi, 0.05, 0.95)
        elif category == "two ladders":
            _ladder(p, lo, hi, 0.03, 0.95)
            first = [x.y for x in p.labels]
            while True:  # overprinted labels have no right answer
                bottom, top = rng.uniform(0, 0.3), rng.uniform(0.6, 1)
                if _gap(first, bottom, top) >= 0.028:
                    break
            _ladder(p, lo, hi, bottom, top)
        else:
            _lines(rng, p, lo, hi, 5 if category == "signs" else rng.randint(3, 5))
        if category == "cursor readout":
            ys = sorted(x.y for x in p.labels)
            y = (ys[0] + ys[1]) / 2
            p.labels.append(Label(f"{lo + y * (hi - lo):,.2f}", "cursor", y))
        if category == "covered digits":
            for x in rng.sample(p.labels, 2):
                x.covered = True
        panels.append(p)
    if category == "same symbol twice":  # one market, two bar sizes
        panels[1].symbol = panels[0].symbol
        bars = [b for b in TIMEFRAMES if b != panels[0].timeframe]
        panels[1].timeframe = rng.choice(bars)
    if category == "same number twice":
        panels[1].labels[-1].value = panels[0].labels[-1].value
    return Item(f"{split}-{category}-{n}".replace(" ", "_"), category, True, panels)


def items(split: str) -> list[Item]:
    return [item(split, c, n) for c in CATEGORIES for n in range(PER_CATEGORY[split])]


def checksum(split: str) -> str:
    """Of the truth, not the pixels: fonts differ a little between Pillow versions."""
    text = json.dumps([asdict(i) for i in items(split)], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def locked() -> str:
    with open(os.path.join(HERE, "holdout.lock.json"), encoding="utf-8") as fh:
        return str(json.load(fh)["truth_sha256"])


PREFIX = {"last price": "Last ", "cursor": "Cursor: "}  # printed in front of the number


# --- Drawing ----------------------------------------------------------------------------------------
def _draw_panel(
    d: ImageDraw.ImageDraw, p: Panel, box: tuple[int, int, int, int], font: int
) -> None:
    x0, y0, x1, y1 = box
    rng = random.Random(p.symbol + p.timeframe)
    d.rectangle(box, outline="gray")
    d.text((x0 + 6, y0 + 3), f"{p.symbol}  {p.timeframe}  {p.date}", fill="black", font_size=font)
    top, bottom = y0 + 2 * font, y1 - 2 * font

    def at(y: float) -> int:
        return round(bottom - y * (bottom - top))

    n, start, end = 60, 0.15, 0.85
    if p.direction == "down":
        start, end = end, start
    ys = [start + (end - start) * k / (n - 1) + rng.uniform(-0.06, 0.06) for k in range(n)]
    width = (x1 - x0) * 0.7
    d.line([(x0 + 8 + width * k / (n - 1), at(y)) for k, y in enumerate(ys)], fill="navy", width=2)
    d.text((x0 + 8, y1 - font - 4), p.first_year, fill="black", font_size=font)
    d.text((x0 + 8 + width - 2 * font, y1 - font - 4), p.last_year, fill="black", font_size=font)
    for x in p.labels:
        y = at(x.y)
        colour = {"last price": "red", "cursor": "black", "ladder": "purple"}.get(x.role, "green")
        d.line([(x0 + 8, y), (x0 + 8 + width, y)], fill=colour, width=1)
        prefix = PREFIX.get(x.role, "")
        left = x0 + 14 + width + (0 if x.role != "cursor" else font)
        d.text((left, y - font / 2), prefix + x.value, fill=colour, font_size=font)
        if x.covered:
            w = d.textlength(x.value, font_size=font)
            d.rectangle(
                (left + w * 0.62, y - font / 2, left + w * 0.8, y + font / 2 + 2), fill="gray"
            )


def render(it: Item) -> bytes:
    """The picture as a file."""
    rng = random.Random(it.id)
    size = {"wide": (2000, 230), "small": (420, 300)}.get(it.category, (1000, 640))
    font = {"wide": 15, "small": 10}.get(it.category, 16)
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    if not it.is_chart:
        for k in range(10):
            words = " ".join(
                rng.choice(("alpha", "beta", "gamma", "12.50", "delta")) for _ in range(9)
            )
            d.text((30, 30 + 50 * k), words, fill="black", font_size=20)
    for k, p in enumerate(it.panels):
        h = size[1] // len(it.panels)
        _draw_panel(d, p, (4, 4 + k * h, size[0] - 4, (k + 1) * h - 4), font)
    if it.category == "screenshot":
        page = Image.new("RGB", (1300, 900), (235, 238, 242))
        ImageDraw.Draw(page).text(
            (40, 30), "A post about markets, with 3 replies", fill="black", font_size=24
        )
        page.paste(im, (150, 120))
        im = page
    if it.category == "blurry":
        im = im.resize((500, 320)).filter(ImageFilter.GaussianBlur(0.8))
    out = io.BytesIO()
    if it.category == "compressed":
        im.save(out, "JPEG", quality=18)
    else:
        im.save(out, "PNG")
    return out.getvalue()
