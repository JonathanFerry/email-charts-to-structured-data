"""Keep raised footnote numbers out of values, also where both readings make the same mistake.

A raised 1 before 61.4 can be read as 161.4, by both models. Asking them about 161.4 again would not help, and that
61.4 is a proper number too proves nothing. So the evidence starts with the pixels: `find` looks for small raised
characters right before a number, without AI. Only those labels are cut out, enlarged and read again by both models,
which are not told what was read before. A value is changed only if both give the same mark and the same number, and
the number has as many digits as there are full-size characters in the pixels. Whatever stays open is not confirmed.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from typing import Any, NamedTuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import images, merge, numbers, reader, schema
from .schema import CORROBORATED, DISPUTED, SECOND_LOOK, UNCONFIRMED, Json

Box = tuple[int, int, int, int]
MOST_PIXELS, MOST_BLOBS, MOST_LABELS = 4_000_000, 30_000, 60
INK = (45, 90)  # how much darker or lighter than its surroundings, of 255
CELL = 32


# --- The pixels -------------------------------------------------------------------------------------
class Raised(NamedTuple):
    """A number with small raised characters right before it."""

    box: Box
    marks: int  # raised characters, commas and dashes between them included
    digits: int  # full-size characters
    decimals: int
    height: int


Layout = tuple[int, int]  # digits, and how many of them are decimals


def _blobs(ink: Image.Image) -> list[Box]:
    """Boxes around connected ink."""
    w, h = ink.size
    data = ink.tobytes()
    parent: list[int] = []
    box: list[list[int]] = []

    def root(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    above: list[tuple[int, int, int]] = []
    for y in range(h):
        row, now, k = data[y * w : (y + 1) * w], [], 0
        x = row.find(255)
        while x >= 0:
            end = row.find(0, x)
            end = w if end < 0 else end
            while k < len(above) and above[k][1] < x:
                k += 1
            mine = -1
            for a, _, n in above[k:]:
                if a > end:
                    break
                n = root(n)
                if mine < 0:
                    mine = n
                elif n != mine:
                    p, q = box[mine], box[n]
                    parent[n] = mine
                    box[mine] = [min(p[0], q[0]), min(p[1], q[1]), max(p[2], q[2]), max(p[3], q[3])]
            if mine < 0:
                mine = len(parent)
                parent.append(mine)
                box.append([x, y, end, y + 1])
            b = box[mine]
            b[0], b[2], b[3] = min(b[0], x), max(b[2], end), y + 1
            now.append((x, end, mine))
            x = row.find(255, end)
        above = now
    return [(b[0], b[1], b[2], b[3]) for n, b in enumerate(box) if parent[n] == n]


class _Page:
    """Blobs by place, and the numbers they form."""

    def __init__(self, blobs: list[Box]) -> None:
        self.blobs = [b for b in blobs if b[2] - b[0] <= 80 and b[3] - b[1] <= 80]
        self.at: dict[tuple[int, int], list[Box]] = defaultdict(list)
        for b in self.blobs:
            for y in range(b[1] // CELL, (b[3] - 1) // CELL + 1):
                self.at[b[0] // CELL, y].append(b)

    def near(self, x0: float, x1: float, y0: float, y1: float) -> set[Box]:
        """Blobs that begin between x0 and x1 and touch the band from y0 to y1."""
        return {
            b
            for cx in range(int(x0) // CELL, int(x1) // CELL + 1)
            for cy in range(int(y0) // CELL, int(y1) // CELL + 1)
            for b in self.at.get((cx, cy), ())
            if x0 <= b[0] <= x1 and b[3] > y0 and b[1] < y1
        }

    def run(self, first: Box) -> tuple[list[Box], list[Box]]:
        """The full-size characters from this one on, of one height on one line, and the points between them."""
        tall = first[3] - first[1]
        full, points, edge = [first], [], first[2]
        while len(full) <= 9:
            next_ = self.near(edge - 1, edge + 0.35 * tall, first[1] - 1, first[3] + 0.3 * tall)
            same = [
                b
                for b in next_
                if b not in full
                and abs(b[3] - first[3]) <= max(1, 0.1 * tall)
                and abs(b[1] - first[1]) <= max(1, 0.12 * tall)
            ]
            low = [
                b
                for b in next_
                if b not in points
                and b[3] - b[1] <= 0.45 * tall
                and b[2] - b[0] <= 0.3 * tall
                and abs((b[1] + b[3]) / 2 - first[3]) <= 0.25 * tall
            ]
            if low and (not same or min(low)[0] < min(same)[0]):
                points.append(min(low))
                edge = min(low)[2]
            elif same:
                full.append(min(same))
                edge = max(edge, min(same)[2])
            else:
                break
        return full, points

    def alone(self, parts: list[Box], tall: int, top: int, bottom: int) -> bool:
        """Is there a gap on both sides, as around a label and not inside a word?"""
        x0, x1 = min(b[0] for b in parts), max(b[2] for b in parts)
        return not any(
            b not in parts and b[2] > x0 - 0.4 * tall and b[3] - b[1] >= 0.3 * tall
            for b in self.near(x0 - 1.5 * tall, x1 + 0.45 * tall, top, bottom)
        )

    def raised(self) -> list[Raised]:
        out, used = [], set()
        for m in sorted(self.blobs, reverse=True):  # the mark next to the number comes first
            high = m[3] - m[1]
            if not 4 <= high <= 40 or m[2] - m[0] > 0.9 * high + 1 or m in used:
                continue
            for b in sorted(self.near(m[2] - 1, m[2] + 0.55 * high, m[1], m[3] + high)):
                tall = b[3] - b[1]
                if not (
                    tall >= 7
                    and 0.4 * tall <= high <= 0.82 * tall
                    and b[3] - m[3] >= 0.22 * tall
                    and b[1] + 0.15 * tall < m[3]
                    and m[1] <= b[1] + 0.3 * tall
                    and b[2] - b[0] <= 1.2 * tall
                ):
                    continue
                full, points = self.run(b)
                marks = self._marks(m, b)
                parts = [*marks, *full, *points]
                digits, decimals = _layout(full, points)
                if len(points) > 1 or digits > 8 or digits == 1 or (points and not decimals):
                    break
                if self.alone(parts, tall, b[1], b[3]):
                    used.update(marks)
                    box = (
                        min(p[0] for p in parts),
                        min(p[1] for p in parts),
                        max(p[2] for p in parts),
                        max(p[3] for p in parts),
                    )
                    out.append(Raised(box, len(marks), digits, decimals, tall))
                break
        return sorted(out, key=lambda r: (r.box[1], r.box[0]))

    def _marks(self, last: Box, b: Box) -> list[Box]:
        """All raised characters before a number, as in 1,2 or 3-5."""
        tall, out = b[3] - b[1], [last]
        while len(out) < 7:
            x0 = min(m[0] for m in out)
            more = [
                m
                for m in self.near(x0 - 1.2 * tall, x0, last[1] - 2, last[3] + 0.25 * tall)
                if m not in out
                and -1 <= x0 - m[2] <= 0.3 * tall
                and b[3] - m[3] >= 0.12 * tall
                and m[3] - m[1] <= 0.82 * tall
            ]
            if not more:
                break
            out.append(max(more, key=lambda m: m[2]))
        return out

    def plain(self) -> set[Layout]:
        """The layouts of numbers that stand alone and have no raised character: 161.4 is (4, 1)."""
        out = set()
        for b in self.blobs:
            tall = b[3] - b[1]
            if tall >= 7 and b[2] - b[0] <= 1.2 * tall:
                full, points = self.run(b)
                if len(points) <= 1 and self.alone([*full, *points], tall, b[1], b[3]):
                    out.add(_layout(full, points))
        return out


def _layout(full: list[Box], points: list[Box]) -> Layout:
    return len(full), sum(b[0] > points[0][0] for b in full) if points else 0


def find(im: Image.Image) -> tuple[list[Raised], set[Layout]]:
    """Numbers with raised characters before them, and the layouts of the numbers without. In both, dark on light
    and light on dark."""
    grey = im.convert("L")
    around = grey.filter(ImageFilter.BoxBlur(12))
    found: dict[tuple[int, int], Raised] = {}
    pages = []
    # The higher step parts characters that blur has joined, the lower one keeps thin ones whole.
    for ink in INK:
        for a, b in ((around, grey), (grey, around)):
            dark = ImageChops.subtract(a, b).point([255 * (v > ink) for v in range(256)])
            blobs = _blobs(dark)
            if len(blobs) <= MOST_BLOBS:  # else a photo, or noise made to waste time
                pages.append(_Page(blobs))
                for r in pages[-1].raised():
                    old = next((k for k in found if _touch(found[k].box, r.box)), None)
                    if old is None:
                        found[r.box[:2]] = r
                    elif found[old].digits < r.digits:
                        del found[old]
                        found[r.box[:2]] = r
    layouts = set().union(*(p.plain() for p in pages)) if found else set()
    return [found[k] for k in sorted(found, key=lambda k: (k[1], k[0]))], layouts


def _touch(p: Box, q: Box) -> bool:
    return p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]


# --- The question -----------------------------------------------------------------------------------
ANSWERS = reader.obj(
    items=reader.arr(reader.obj(number={"type": "integer"}, raised=reader.S, value=reader.S))
)
PROMPT = (
    "The picture is a sheet of {n} numbered boxes. Each shows one label, cut out of a chart and enlarged. A label may "
    "begin with small raised characters, which are footnote marks and not part of the number after them. For every box "
    "from 1 to {n} give:\n"
    "- raised: the small raised characters before the number, written as ordinary ones, such as 1 or 2,3. "
    '"" if there are none.\n'
    "- value: the full-size characters after them, exactly as printed, digit for digit.\n"
    "Judge by size and height only, not by which number would make sense. Write ? for a character you can't read. "
    'If a box shows no number, value is "".'
)


def sheet(im: Image.Image, labels: list[Raised], cols: int = 5) -> Image.Image:
    """The labels alone, enlarged to one height and numbered."""
    cell = 300, 110
    out = Image.new("RGB", (cols * cell[0], -(-len(labels) // cols) * cell[1]), (60, 60, 60))
    draw = ImageDraw.Draw(out)
    for n, label in enumerate(labels):
        x, y = n % cols * cell[0], n // cols * cell[1]
        x0, y0, x1, y1 = label.box
        side = round(0.35 * label.height) + 1  # nothing else stands this close
        cut = im.crop((max(0, x0 - side), max(0, y0 - side), min(im.width, x1 + side), min(im.height, y1 + side)))  # fmt: skip
        f = min(44 / label.height, (cell[0] - 6) / cut.width, (cell[1] - 26) / cut.height)
        size = max(1, round(cut.width * f)), max(1, round(cut.height * f))
        out.paste(cut.resize(size, Image.Resampling.LANCZOS), (x + 3, y + 23))
        draw.text((x + 4, y + 3), f"#{n + 1}", fill="yellow", font_size=16)
    return out


def _digits(text: str) -> str:
    return re.sub(r"[^0-9]", "", text)


def layout(value: str) -> Layout:
    t = numbers.plain(value)
    return len(_digits(t)), len(_digits(t.partition(".")[2]))


def reads(said: str, raised: str, value: str) -> bool:
    """Can this be what a reader made of `value` with `raised` before it: the value, or both run together?"""
    t, v = numbers.plain(said), numbers.plain(value)
    front = t.removesuffix(v)
    return t.endswith(v) and (
        not front or (_digits(front) == _digits(raised) and not re.search(r"[^\s0-9,-]", front))
    )


_NUMBER = re.compile(r"[-+\u2212]?[$\u00a3\u20ac]?[0-9][0-9,]*(\.[0-9]+)?\s?%?")


def proved(value: str, enlarged: list[Json], pixels: Json) -> bool:
    """Do both answers and the pixels give this value, with a footnote mark before it?"""
    marks = {_digits(e["raised"]) for e in enlarged}
    return (
        len(enlarged) == 2
        and reader.different([e["model"] for e in enlarged])
        and all(numbers.plain(e["value"]) == numbers.plain(value) for e in enlarged)
        and len(marks) == 1
        and 0 < len(min(marks)) <= pixels["raised"]
        and layout(value) == (pixels["digits"], pixels["decimals"])
        and _NUMBER.fullmatch(value) is not None
        and not numbers.why_not_a_number(value)
    )


# --- What it changes --------------------------------------------------------------------------------
def _said(level: Json) -> list[Json | None]:
    """What each reading gave for this number, from the step that compared them."""
    given = level["evidence"][0].get("readings") or []
    return list(given) if len(given) == 2 else [None, None]


def _doubt(level: Json, status: str, why: str) -> None:
    merge.set_status(level, status, about="footnote", why=why)


_LEADING = re.compile(r"^\s*[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]")
OPEN = "a raised footnote mark stands before a number of this shape, and which is which could not be settled"
UNSEEN = (
    "readings found footnote marks that the pixels don't show, so the first digit could be one too"
)


def _sizes(label: Raised) -> set[Layout]:
    """The layouts a value would have with the marks taken for digits of it."""
    return {(label.digits + n, label.decimals) for n in range(1, label.marks + 1)}


def settle(
    result: Json,
    im: Image.Image,
    models: tuple[str, ...],
    look: Callable[..., tuple[Any, Json]],
) -> list[Json]:
    """Take footnote marks out of the numbers, in place, and withdraw what stays in doubt. Returns the calls made.

    If a call fails, the doubt is recorded before the failure goes on: a number that may contain a footnote is then
    not confirmed.
    """
    charts = [c for c in result["charts"] if c.get("match", {}).get("status") == CORROBORATED]
    if result.get("unclear") or not any(c["levels"] for c in charts):
        return []
    if (scale := (MOST_PIXELS / (im.width * im.height)) ** 0.5) < 1:
        im = im.resize((round(im.width * scale), round(im.height * scale)))
    found, plain = find(im)
    shapes = {layout(s["value"]) for c in charts for x in c["levels"] for s in _said(x) if s}
    doubtful = [r for r in found if _sizes(r) & shapes]
    asked, rest = doubtful[:MOST_LABELS], doubtful[MOST_LABELS:]
    calls: list[Json] = []
    answers: list[tuple[str, dict[int, Json]]] = []
    try:
        if asked:
            page = images.b64png(sheet(im, asked))
            for model in models:
                got, facts = look(model, [page], PROMPT.format(n=len(asked)), ANSWERS)
                calls.append(facts)
                answers.append((str(facts.get("model") or ""), schema.raised(got, len(asked))))
    finally:
        settled = [_settle(charts, r, n, answers, plain) for n, r in enumerate(asked, 1)]
        still = [r for r, done in zip(asked, settled, strict=True) if not done] + rest
        for c in charts:
            _withdraw(c, still)
            _unseen(c, found)
    return calls


def _settle(
    charts: list[Json],
    label: Raised,
    n: int,
    answers: list[tuple[str, dict[int, Json]]],
    plain: set[Layout],
) -> bool:
    """Use what both models read in one enlarged label. False if that leaves a doubt."""
    given = [{"model": model, **a[n]} for model, a in answers if n in a]
    if len(given) == 2 and reader.different([g["model"] for g in given]):
        if not any(_digits(g["raised"]) for g in given):
            return bool(given[0]["value"] == given[1]["value"])  # no footnote number after all
    if not given:
        return False
    value, raised = numbers.unmarked(given[0]["value"]).strip(), given[0]["raised"]
    pixels = {"raised": label.marks, "digits": label.digits, "decimals": label.decimals}
    if not proved(value, given, pixels):
        return False

    fits = [
        (c, x)
        for c in charts
        for x in c["levels"]
        if "enlarged" not in x["evidence"][-1]
        and not numbers.why_not_a_number(value, x["what"])
        and all(s is None or reads(s["value"], raised, value) for s in _said(x))
        and any(_said(x))
    ]
    joined = [(c, x) for c, x in fits if numbers.plain(x["value"]) != numbers.plain(value)]
    right = [x for _, x in fits if numbers.plain(x["value"]) == numbers.plain(value)]
    if any(schema.is_confirmed(x) for x in right):
        # Read rightly to begin with. A number such as 161.4 is then another label, if a reading gave this one its mark.
        if not joined or any(s and _LEADING.match(s["value"]) for x in right for s in _said(x)):
            return True
        fits = joined
    if len({id(c) for c, _ in fits}) > 1 or (joined and _sizes(label) & plain):
        for _, x in fits:  # on which chart? Or is there a real number of that shape as well?
            if schema.is_confirmed(x):
                _doubt(x, DISPUTED, OPEN)
        return True
    if not fits:  # nobody listed it, unless a number of that shape was made of it in some other way
        return bool(_sizes(label) & plain)
    whole = [(c, x) for c, x in fits if all(_said(x))]
    chart, level = (whole or fits)[0]
    side = _said(level).index(None) if None in _said(level) else -1
    if side >= 0:  # each reading has it, but written so differently that they did not match
        other = next((x for _, x in fits if _said(x)[side] and not _said(x)[1 - side]), None)
        if other is not None:
            chart["levels"].remove(other)
            level["evidence"].append({"joined_with": other["evidence"]})
    was = level["value"]
    level["value"] = value
    merge.set_status(
        level,
        SECOND_LOOK,
        why="both models read it in an enlarged copy, with the raised footnote mark apart",
        enlarged=given,
        pixels=pixels,
    )
    if was != value:
        chart["uncertain"].append(f"{was}: read again as {value} with footnote mark {raised}")
    return True


def _withdraw(chart: Json, still: list[Raised]) -> None:
    sizes = set().union(*map(_sizes, still)) if still else set()
    for x in chart["levels"]:
        if schema.is_confirmed(x) and layout(x["value"]) in sizes:
            _doubt(x, DISPUTED, OPEN)


def _unseen(chart: Json, found: list[Raised]) -> None:
    """Readings that write footnote marks where the pixels show none say that the search missed some. Then a number
    neither reading gave a mark, but which begins with one of those digits, could contain it."""
    marked = [
        x
        for x in chart["levels"]
        if any(s and _LEADING.match(s["value"]) for s in _said(x))
    ]  # fmt: skip
    if len(marked) <= sum((r.digits, r.decimals) in {layout(x["value"]) for x in marked} for r in found):  # fmt: skip
        return
    seen = set()
    for x in marked:
        for s in filter(None, _said(x)):
            front = s["value"].strip().removesuffix(numbers.unmarked(s["value"]).strip())
            seen |= {str(unicodedata.digit(ch)) for ch in front if ch.isdigit()}
    for x in chart["levels"]:
        t = numbers.plain(x["value"])
        if (
            schema.is_confirmed(x)
            and x not in marked
            and "enlarged" not in x["evidence"][-1]
            and t[:1] in seen
            and re.match(r"(0\.|[1-9][0-9]*(\.|$))", t[1:])
        ):
            _doubt(x, UNCONFIRMED, UNSEEN)
