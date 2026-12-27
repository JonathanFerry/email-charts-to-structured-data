"""Build the reference answers for the external set. No AI model is involved at any point.

    python -m benchmark.external_build ARCHIVE.tar.gz      # needs pdftotext (Poppler)

The charts are figures of NCHS Data Briefs, from the open-access archive of the NCBI Bookshelf. Each number that
counts as printed on a chart was found by a program in two places published by NCHS: the text layer of the brief's
PDF, inside the figure, and the brief's data table for that figure, in the XML. If the two disagree about a single
number, the figure is left out and the reason is recorded. Which figures are used follows from `choose`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .external import ARCHIVE, LOCK, SET, checksum

Json = dict[str, Any]
SEED = "email-charts external validation 1"
TREND, LABELLED, PAIRS = 8, 28, 7  # pictures of each kind; a pair shows two figures of one brief
MIN_LABELS = 3
NUMBER = re.compile(
    r"(?<![\d.,])[-\u2212]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+)(?![\d,]*\.?\d)"
    r"|(?<![\w.,\u2013-])[-\u2212]\d+(?=%|$)"  # a change, such as -8%
)
UNITS = {"1,000", "10,000", "100,000", "1,000,000"}  # "per 1,000 women", in a title of an axis
LICENCE = "All material appearing in this report is in the public domain and may be reproduced"
YEAR = re.compile(r"(?:19|20)\d\d")


def text(e: ET.Element, sup: bool = True) -> str:
    """The text of an element. Footnote numbers are superscripts: without `sup` they are left out, so that
    a footnote 1 on 58.2 does not read 158.2."""

    def parts(x: ET.Element) -> str:
        inner = (x.text or "") + "".join(parts(c) + (c.tail or "") for c in x)
        return inner if sup or x.tag != "sup" else ""

    return re.sub(r"\s+", " ", parts(e)).strip()


def tidy(number: str) -> str:
    return number.replace("\u2212", "-")


def cells(table: ET.Element) -> list[list[str]]:
    return [[text(c, sup=False) for c in r if c.tag in ("td", "th")] for r in table.iter("tr")]


def in_table(rows: list[list[str]]) -> Counter[str]:
    """Every number in the data table, as printed there. Counts in full are also given in millions."""
    out: Counter[str] = Counter()
    for row in rows:
        for cell in row[1:]:
            for n in map(tidy, NUMBER.findall(cell)):
                out[n] += 1
                if "." not in n and n.count(",") == 2:
                    out[f"{int(n.replace(',', '')) / 1e6:.3f}"] += 1
    return out


def pages(pdf: str) -> list[list[tuple[float, str]]]:
    """Lines of text with their height on the page, for every page."""
    p = subprocess.run(
        ["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True
    )
    out = []
    for page in re.split(r"<page ", p.stdout)[1:]:
        lines = []
        for m in re.finditer(r"<line [^>]*>(.*?)</line>", page, re.S):
            words = re.findall(r'yMin="([\d.]+)"[^>]*>(.*?)</word>', m[1])
            said = " ".join(w for _, w in words).replace("&lt;", "<").replace("&amp;", "&")
            lines.append((min(float(y) for y, _ in words), said))
        out.append(lines)
    return out


def in_figure(book: list[list[tuple[float, str]]], n: int) -> list[str] | None:
    """The lines of text inside figure n: below its title, above its notes."""
    for lines in book:
        tops = [y for y, t in lines if re.match(rf"Figure {n}\. ", t)]
        if tops:
            ends = [y for y, t in lines if re.match(r"(NOTES?|SOURCES?):", t) and y > tops[0]]
            if not ends:
                return None
            # Footnotes such as "(p < 0.05)" stand between the chart and the notes.
            return [t for y, t in lines if tops[0] < y < min(ends) and "<" not in t]
    return None


def periods(title: str, rows: list[list[str]], trend: bool) -> tuple[list[str], list[str]]:
    """The years that are right for the start and for the end of the data."""
    if trend:
        dated = [y for r in rows if r and (y := YEAR.findall(r[0]))]
        return sorted(set(dated[0])), sorted(set(dated[-1]))
    said = title.rsplit(": ", 1)[-1]
    years = sorted(set(YEAR.findall(said) or YEAR.findall(title)))
    if re.search(r"\d (and|to|through) ", said):  # two times are compared
        return years[:1], years[-1:]
    return years, years


def figure(brief: str, n: int, fig: ET.Element, tables: Json, book: Any, folder: str) -> Json:
    out: Json = {"brief": brief, "figure": n}
    found = fig.find("caption/title")
    caption = found if found is not None else fig.find("caption")
    title = text(caption, sup=False) if caption is not None else ""
    out["title"] = re.sub(r"\s*(NOTES?|SOURCE):.*", "", title)
    out["title"] = re.sub(r"^Table \d+\. ", "", out["title"])
    table = tables.get(n)
    if table is None:
        return {**out, "why_not": "no data table"}
    rows = cells(table)
    region = in_figure(book, n)
    if region is None:
        return {**out, "why_not": "figure not found in the text of the PDF"}
    labels: Counter[str] = Counter(
        tidy(m) for line in region for m in NUMBER.findall(line) if m not in UNITS
    )
    known = in_table(rows)
    years = [
        bool(YEAR.search(r[0])) for r in rows if r and r[0] and re.search(r"\d", " ".join(r[1:]))
    ]
    trend = len(years) >= 3 and sum(years) >= len(years) - 1
    if labels - known:
        return {**out, "why_not": "the PDF shows a number that the data table does not have"}
    if not labels and not (trend and known):
        return {**out, "why_not": "no value with a decimal or thousands is printed"}
    if labels and sum(labels.values()) < MIN_LABELS:
        return {**out, "why_not": f"fewer than {MIN_LABELS} printed values"}
    if not YEAR.search(title):
        return {**out, "why_not": "no year in the title"}
    file = f"{fig.find('.//graphic').get('{http://www.w3.org/1999/xlink}href')}.jpg"  # type: ignore[union-attr]
    path = os.path.join(folder, file)
    if not os.path.exists(path):
        return {**out, "why_not": "no picture file"}
    with open(path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    first, last = periods(title, rows, trend)
    source = re.search(r"SOURCES?: (.*)", text(table)) or re.search(r"SOURCES?: (.*)", text(fig))
    return {
        **out,
        "kind": "labelled" if labels else "trend",
        "file": file,
        "sha256": digest,
        "labels": sorted(labels.elements(), key=lambda v: (float(v.replace(",", "")), v)),
        "first_year": first,
        "last_year": last,
        # The instruction to the readers: up, down or flat for one line over time, otherwise blank.
        "one_line": trend and max(map(len, rows)) == 2,
        # Pictures of briefs before 536 don't show their title, seen by looking at them.
        "shows_title": int(brief[2:]) >= 536,
        "source": re.sub(r"\.? *$", "", source[1]) if source else "",
    }


def brief(folder: str, name: str) -> list[Json]:
    # Python's parser loads nothing from outside, and the file comes from NCBI.
    root = ET.parse(os.path.join(folder, name + ".nxml")).getroot()  # noqa: S314
    pdf = os.path.join(folder, name + ".pdf")
    if not os.path.exists(pdf):
        return [{"brief": name, "figure": 0, "why_not": "no PDF in the archive"}]
    said = [text(p) for p in root.iter("copyright-statement")]
    if not any(s.startswith(LICENCE) for s in said):  # the brief's own, not only the series'
        return [{"brief": name, "figure": 0, "why_not": "no public domain statement"}]
    tables = {}
    for t in root.iter("table-wrap"):
        label = t.find("label")
        if label is not None and (m := re.search(r"Figure (\d+)", text(label))):
            tables[int(m[1])] = t
    book = pages(pdf)
    return [
        figure(name, n, f, tables, book, folder) for n, f in enumerate(root.iter("fig"), start=1)
    ]


def rank(f: Json) -> str:
    return hashlib.sha256(f"{SEED}/{f['brief']}/{f['figure']}".encode()).hexdigest()


def choose(candidates: list[Json]) -> list[Json]:
    """Which figures are used. Only the seed and the lists of usable figures decide, never how a chart looks.

    Newest briefs first, so that the readers are least likely to know them. Every brief is used for one picture
    only, so pictures are independent of each other: first the trends, the rarest kind, then charts with printed
    values, then pairs.
    """
    by: dict[str, list[Json]] = {}
    for f in candidates:
        if "why_not" not in f:
            by.setdefault(f["brief"], []).append(f)
    newest, used, out = sorted(by, reverse=True), set(), []
    for category, kind, pictures, each in (
        ("trend", "trend", TREND, 1),
        ("labelled", "labelled", LABELLED, 1),
        ("two charts", "labelled", PAIRS, 2),
    ):
        for b in newest:
            fit = sorted((f for f in by[b] if f["kind"] == kind), key=rank)[:each]
            if b not in used and len(fit) == each and pictures:
                pictures -= 1
                used.add(b)
                out.append(
                    {
                        "id": b + "".join(f"f{f['figure']}" for f in fit),
                        "category": category,
                        "panels": [{k: v for k, v in f.items() if k != "kind"} for f in fit],
                    }
                )
        if pictures:
            raise SystemExit(f"not enough briefs with a {category} figure")
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    with open(sys.argv[1], "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    with tempfile.TemporaryDirectory() as d:
        with tarfile.open(sys.argv[1]) as t:
            t.extractall(d, filter="data")
        folder = os.path.join(d, os.listdir(d)[0])
        names = sorted(n[:-5] for n in os.listdir(folder) if re.fullmatch(r"db\d+\.nxml", n))
        with ThreadPoolExecutor(8) as ex:
            candidates = [f for fs in ex.map(lambda n: brief(folder, n), names) for f in fs]
    out = {
        "archive": {"url": ARCHIVE, "sha256": digest},
        "seed": SEED,
        "pictures": choose(candidates),
        # Every figure in the archive, with the reason if it could not be used.
        "candidates": [
            {k: f[k] for k in ("brief", "figure", "kind", "why_not") if k in f}
            | ({"labels": len(f["labels"])} if "labels" in f else {})
            for f in candidates
        ],
    }
    with open(SET, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=True)
        fh.write("\n")
    print(Counter(f.get("why_not", f.get("kind")) for f in candidates))
    print(
        f"{len(out['pictures'])} pictures. Checksum {checksum(out)}; {os.path.basename(LOCK)} has to match."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
