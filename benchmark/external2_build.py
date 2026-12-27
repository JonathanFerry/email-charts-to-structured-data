"""Build the second external set and its reference answers. No AI model is involved at any point.

    python -m benchmark.external2_build SOURCES --owid      # once: download from Our World in Data
    python -m benchmark.external2_build SOURCES             # needs pdftotext and pdftoppm (Poppler)

SOURCES holds one folder for each archive in `ARCHIVES`, unpacked, and `owid` with the downloads. Each value that
counts as printed was found by a program in two places given by the publisher:

  AHRQ and NCHS: the text layer of the report's PDF, inside the figure, and the data of that figure: its data table,
  else its written description (AHRQ), else the tables of the same report (NCHS).
  Our World in Data: the text of the chart's SVG file, and the chart's CSV file.

A figure with any value that is not in both is left out, with the reason. Pictures are the published chart: the part
of the PDF page from the title of the figure to the end of its source, or the PNG file of Our World in Data.
"""

from __future__ import annotations

import collections
import csv
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Any, NamedTuple

from .external_build import MIN_LABELS, NUMBER, UNITS, YEAR, cells, in_table, periods, text, tidy
from .external_score import words

Json = dict[str, Any]
SEED = "email-charts external validation 2"
SAME = 0.8  # share of words two titles have in common
SET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "external2_set.json")
OLD = os.path.join(os.path.dirname(SET), "external_set.json")
NCBI = "https://ftp.ncbi.nlm.nih.gov/pub/litarch/"
ARCHIVES = {
    "hcup": ("2b/da/hcupsb_NBK52651.tar.gz", "AHRQ, HCUP Statistical Briefs"),
    "nvsr": ("94/32/nchsnvsr_NBK606162.tar.gz", "NCHS, National Vital Statistics Reports"),
    "estats": ("97/72/nchshes_NBK607759.tar.gz", "NCHS, Health E-Stats"),
    "nhsr": ("5a/f6/nchsnhsr_NBK606853.tar.gz", "NCHS, National Health Statistics Reports"),
    "vsrr": ("8e/e8/nchsvsrr_NBK610031.tar.gz", "NCHS, Vital Statistics Rapid Release"),
}
AHRQ = ["ahrq", "agency for healthcare research", "hcup", "healthcare cost and utilization"]
NCHS = ["nchs", "national center for health statistics", "national vital statistics system"]
NCHS += ["national health interview survey", "national health and nutrition examination survey"]
# How many pictures of each kind. A pair shows two figures of one report.
PLAN = (
    ("trend", "trend", ("hcup", "nvsr", "estats", "nhsr", "vsrr"), 3, 1),
    ("trend", "trend", ("owid",), 3, 1),
    ("two charts", "labelled", ("nvsr", "estats", "nhsr", "vsrr"), 2, 2),
    ("two charts", "labelled", ("hcup",), 4, 2),
    ("footnotes", "footnotes", ("nvsr", "estats", "nhsr", "vsrr"), 8, 1),
    ("labelled, AHRQ", "labelled", ("hcup",), 12, 1),
    ("labelled, Our World in Data", "labelled", ("owid",), 12, 1),
)
DPI, LONGEST = 150, 60
OWID = "https://ourworldindata.org/"
NOTE = re.compile(r"(Abbreviations?|Notes?|NOTES?|SOURCES?|Sources?)\b ?:|[*\u2020\u2021]")


class Line(NamedTuple):
    x: float
    y: float
    end: float
    said: str


def pages(pdf: str) -> list[list[Line]]:
    p = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True)
    out = []
    for page in re.split(r"<page ", p.stdout)[1:]:
        lines = []
        box = (
            r'<line xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="[-\d.]+" yMax="([-\d.]+)">(.*?)</line>'
        )
        for m in re.finditer(box, page, re.S):
            said = html.unescape(" ".join(re.findall(r">([^<]*)</word>", m[4])))
            lines.append(Line(float(m[1]), float(m[2]), float(m[3]), said))
        out.append(sorted(lines, key=lambda line: line.y))
    return out


def region(book: list[list[Line]], n: str) -> tuple[int, float, float, list[str]] | None:
    """Page, top and bottom of figure n with its title, notes and source, and the text of the chart itself."""
    for number, lines in enumerate(book, start=1):
        tops = [e for e in lines if re.match(rf"Figure {n}[.:] ", e.said)]
        if not tops:
            continue
        top = tops[0].y
        below = [e for e in lines if e.y > top]
        sources = [e for e in below if re.match(r"SOURCES?\b|Sources?\b ?:", e.said)]
        notes = [e.y for e in below if NOTE.match(e.said)]
        if not sources or any(
            e.y < sources[0].y and re.match(r"(Figure|Table) \d+[.:] ", e.said) for e in below
        ):
            return None
        bottom = sources[0].end
        for e in below:  # the source may go on for some lines
            if e.y > sources[0].y and e.y - bottom < 4:
                bottom = max(bottom, e.end)
        chart = [e.said for e in below if e.y < min(notes) and "<" not in e.said]
        return number, top, bottom, chart
    return None


def even(numbers: list[float]) -> bool:
    """Equal steps through zero, each number once: an axis."""
    if len(numbers) != len(set(numbers)):
        return False
    ns = sorted(numbers)
    steps = {round(b - a, 6) for a, b in zip(ns, ns[1:], strict=False)}
    return not ns or (0 in ns and len(steps) == 1)


def whole(chart: list[str], raised: set[str]) -> list[float]:
    """Whole numbers that stand alone: an axis, or values that can't be told from one."""
    out = []
    for line in chart:
        if not re.search("[A-Za-z]", line):
            for w in line.split():
                if (m := re.fullmatch(r"[-\u2212]?\$?(\d+)%?", w)) and w not in raised:
                    if not YEAR.fullmatch(m[1]):
                        out.append(float(tidy(re.sub("[$%]", "", w))))
    return out


def figure(series: str, report: str, fig: ET.Element, everything: Any, book: Any) -> Json:
    label = fig.find("label")
    m = re.search(r"\d+", text(label)) if label is not None else None
    out: Json = {"series": series, "report": report, "figure": int(m[0]) if m else 0}
    found = fig.find("caption/title")
    if m is None or found is None:
        return {**out, "why_not": "no number or no title"}
    for parent in list(found.iter()):  # a footnote may stand inside the title
        for note in [*parent.findall("fn"), *parent.findall("xref")]:
            after = note.tail
            note.clear()
            note.tail = after
    out["title"] = re.sub(r"\s*(NOTES?|SOURCES?):.*", "", text(found, sup=False))
    where = region(book, m[0])
    if where is None:
        return {**out, "why_not": "figure not found as one piece in the text of the PDF"}
    page, top, bottom, chart = where
    out |= {"page": page, "top": round(top, 1), "bottom": round(bottom, 1)}
    if not YEAR.search(out["title"]):
        return {**out, "why_not": "no year in the title"}
    raised = {text(s) for s in fig.iter("sup") if re.fullmatch(r"\d", text(s))}
    alone = whole(chart, raised)
    if not even(alone) or re.search(r"= ?\d{1,3}(?![\d,.])", " ".join(chart)):  # N=300
        return {**out, "why_not": "whole numbers that are not one axis"}
    labels = collections.Counter(
        tidy(n) for line in chart for n in NUMBER.findall(line) if n not in UNITS
    )
    out |= {
        "sources": AHRQ if series == "hcup" else NCHS,
        "licence": "public domain",
    }
    if not labels:
        span = re.search(r"((?:19|20)\d\d)[-\u2013]((?:19|20)\d\d)", out["title"])
        if not alone or not span or int(span[2]) - int(span[1]) < 5:
            return {**out, "why_not": "no value with a decimal or thousands, and no trend"}
        return {
            **out,
            "kind": "trend",
            "labels": [],
            "first_year": [span[1]],
            "last_year": [span[2]],
        }
    table, alt = fig.find(".//table"), fig.find("alt-text")
    if table is not None:
        known, out["answers"] = in_table([["", *r] for r in cells(table)]), "data table"
    elif series == "hcup" and alt is not None:
        known = collections.Counter(map(tidy, NUMBER.findall(text(alt))))
        out["answers"] = "written description"
    else:
        known, out["answers"] = everything, "tables of the report"
    if labels - known:
        return {**out, "why_not": "the PDF shows a number that the published data does not have"}
    if not MIN_LABELS <= sum(labels.values()) <= LONGEST:
        return {**out, "why_not": f"not {MIN_LABELS} to {LONGEST} printed values"}
    distinct = sorted({float(n.replace(",", "")) for n in labels})
    if 0 in distinct and len(distinct) > 3 and even(distinct):
        return {**out, "why_not": "the numbers are an axis"}
    first, last = periods(out["title"], [], False)
    # A raised footnote number stands beside a value: the defect of 0.2.1.
    marked = any(
        re.search(r"(^|[ ,\u2013-])[1-9]$", a) or re.fullmatch(r"[1-9]([,\u2013-][1-9])*", a)
        for line in chart if NUMBER.search(line)
        for a in [line[: NUMBER.search(line).start()].strip()]  # type: ignore[union-attr]
    )  # fmt: skip
    return {
        **out,
        "kind": "footnotes" if raised and marked else "labelled",
        "labels": sorted(labels.elements(), key=lambda v: (float(v.replace(",", "")), v)),
        "first_year": first,
        "last_year": last,
    }


def report(series: str, path: str) -> list[Json]:
    name = os.path.basename(path)[:-5]
    root = ET.parse(path).getroot()  # noqa: S314 - from NCBI, and Python's parser loads nothing
    figures = list(root.iter("fig"))
    if not figures or not os.path.exists(path[:-5] + ".pdf"):
        return []
    said = " ".join(text(e) for t in ("copyright-statement", "license") for e in root.iter(t))
    # Every NCHS report says it itself. AHRQ's say nothing, which is public domain by license.txt of the archive.
    if ("in the public domain" not in said) if series != "hcup" else said:
        return [{"series": series, "report": name, "figure": 0, "why_not": "licence not clear"}]
    everything: Any = collections.Counter()
    for t in root.iter("table"):
        everything += in_table([["", *r] for r in cells(t)])
    book = pages(path[:-5] + ".pdf")
    out = {(f := figure(series, name, e, everything, book))["figure"]: f for e in figures}
    return list(out.values())


def get(url: str, path: str) -> bytes:
    """Download once. A refusal is kept as an empty file."""
    if not os.path.exists(path):
        try:
            # Only addresses that start with OWID, a constant.
            ask = urllib.request.Request(url, headers={"User-Agent": "chart-reading-benchmark"})  # noqa: S310
            with urllib.request.urlopen(ask, timeout=60) as r:  # noqa: S310
                data = r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (403, 404):
                raise
            data = b""
        with open(path, "wb") as fh:
            fh.write(data)
        time.sleep(0.1)
    with open(path, "rb") as fh:
        return fh.read()


def owid_download(folder: str, most: int = 1800) -> None:
    """The charts to look at follow from the seed. Pictures, data and text of those that open as bars or lines."""
    os.makedirs(folder, exist_ok=True)
    sitemap = get(OWID + "sitemap.xml", os.path.join(folder, "sitemap.xml")).decode()
    names = sorted(set(re.findall(r"/grapher/([\w-]+)<", sitemap)), key=lambda s: rank("owid", s))

    def one(name: str) -> None:
        base = os.path.join(folder, name)
        config = json.loads(get(f"{OWID}grapher/{name}.config.json", base + ".json") or b"{}")
        if opens_as(config):
            for kind in ("svg", "png", "csv?csvType=filtered"):
                get(f"{OWID}grapher/{name}.{kind}", f"{base}.{kind[:3]}")

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, names[:most]))


def opens_as(config: Json) -> str:
    """The kind of chart a reader sees first."""
    tab, kinds = config.get("tab"), config.get("chartTypes", ["LineChart", "DiscreteBar"])
    if not config or tab in ("map", "table") or not kinds:
        return ""
    if tab == "discrete-bar" or (tab in (None, "chart") and kinds[0] == "DiscreteBar"):
        return "labelled"
    return "trend" if tab in (None, "chart", "line") and kinds[0] == "LineChart" else ""


def printed(value: str, places: int) -> float:
    return round(float(value), places)


def owid(folder: str, name: str) -> Json:
    out: Json = {"series": "owid", "report": name, "figure": 1}
    base = os.path.join(folder, name)
    with open(base + ".json", "rb") as fh:
        config = json.loads(fh.read() or b"{}")
    kind = opens_as(config)
    if not kind:
        return {**out, "why_not": "does not open as bars or lines"}
    said = {}
    for ext in ("svg", "png", "csv"):
        with open(f"{base}.{ext}", "rb") as fh:
            said[ext] = fh.read()
    if not all(said.values()):
        return {**out, "why_not": "the data may not be passed on, or a file is missing"}
    svg = said["svg"].decode()
    texts = [
        html.unescape(re.sub("<[^>]+>", "", t)).strip()
        for t in re.findall(r"<text[^>]*>(.*?)</text>", svg, re.S)
    ]
    if not any(t.endswith("CC BY") for t in texts):
        return {**out, "why_not": "no CC BY stamp"}
    out |= {"title": config["title"], "licence": "CC BY 4.0", "answers": "CSV file"}
    rows = list(csv.DictReader(io.StringIO(said["csv"].decode("utf-8-sig"))))
    if not rows or not {"Entity", "Year"} <= set(rows[0]):
        return {**out, "why_not": "no years in the data"}
    values = [
        c for c in rows[0] if c not in ("Entity", "Code", "Year", "World region according to OWID")
    ]
    years = sorted({int(r["Year"]) for r in rows})
    given = [s.strip() for t in texts if t.startswith("Data source:") for s in
             re.split(r"[;,()]|\d{4}", t[12:]) if len(s.strip()) > 3]  # fmt: skip
    # Each of several joint sources will do, but not a stump such as the "Food" of "Food and Agriculture".
    given += [s for g in given for s in re.split(r" and (?=[A-Z])", g) if 8 <= len(s) < len(g)]
    out |= {
        "sources": ["our world in data", "ourworldindata", "owid", *(s.lower() for s in given)],
        "first_year": [str(years[0])],
        "last_year": [str(years[-1])],
    }
    if kind == "trend":
        shown = [t for t in texts if YEAR.fullmatch(t)]
        if years[-1] - years[0] < 5 or not {str(years[0]), str(years[-1])} <= set(shown):
            return {**out, "why_not": "the ends of the time axis are not printed"}
        return {**out, "kind": "trend", "labels": []}
    if len(values) != 1 or len(years) != 1:
        return {**out, "why_not": "bars of several measures or years"}
    if not texts[0].endswith(f" {years[0]}"):
        return {**out, "why_not": "the year is not printed beside the title"}
    got = []
    unit = r"(?:%|\u00b0C| ?[a-z\u00b2\u00b3\u2082/ ]{1,25})?"
    for t in texts:
        if m := re.fullmatch(rf"([-\u2212+]?)[$\u00a3\u20ac]?(\d[\d,]*(?:\.\d+)?){unit}", t):
            if YEAR.fullmatch(t):
                continue
            if re.search("thousand|million|billion|trillion", t):
                return {**out, "why_not": "values are given in words"}
            got.append(tidy(m[1]).strip("+") + m[2])
    left = [r[values[0]] for r in rows if r[values[0]]]
    if len(got) != len(left) or not MIN_LABELS <= len(got) <= LONGEST:
        return {**out, "why_not": "not one printed value for each row of the data"}
    for g in got:  # each printed value is a value of the data, rounded as printed
        number = float(g.replace(",", ""))
        places = len(g.partition(".")[2])
        near = [v for v in left if abs(float(v) - number) <= 0.5000001 * 10**-places]
        if not near:  # three digits are shown of large numbers
            near = [v for v in left if "," in g and float(f"{float(v):.3g}") == number]
        if not near:
            return {**out, "why_not": "the picture shows a number that the data does not have"}
        left.remove(min(near, key=lambda v: abs(float(v) - number)))
    order = sorted(got, key=lambda v: (float(v.replace(",", "")), v))
    return {**out, "kind": "labelled", "labels": order}


def rank(report: str, n: object) -> str:
    return hashlib.sha256(f"{SEED}/{report}/{n}".encode()).hexdigest()


def alike(a: Json, b: Json) -> float:
    x, y = words(a["title"]), words(b["title"])
    return len(x & y) / len(x | y)


def choose(candidates: list[Json]) -> list[Json]:
    """Which figures are used: by the seed, never by how a chart looks. Each report is used for one picture only.
    Reports in the order of the seed; for a page with two charts, the two figures with the most similar titles."""
    by: dict[tuple[str, str], list[Json]] = {}
    for f in candidates:
        if "why_not" not in f:
            by.setdefault((f["series"], f["report"]), []).append(f)
    with open(OLD, encoding="utf-8") as fh:
        seen = [f for p in json.load(fh)["pictures"] for f in p["panels"]]
    used, out = set(), []
    for category, kind, series, pictures, each in PLAN:
        for key in sorted(by, key=lambda k: rank(*k)):
            fit = [f for f in by[key] if f["kind"] == kind or (each == 2 and f["kind"] != "trend")]
            fit.sort(key=lambda f: rank(f["report"], f["figure"]))
            if key[0] not in series or key in used or len(fit) < each or not pictures:
                continue
            if each == 2:
                pairs = [(a, b) for i, a in enumerate(fit) for b in fit[i + 1 :]]
                fit = sorted(max(pairs, key=lambda p: alike(*p)), key=lambda f: f["figure"])
            fit = fit[:each]
            if any(alike(f, s) >= SAME for f in fit for s in seen):
                continue  # as good as the same chart, here or in the first external set
            seen += fit
            pictures -= 1
            used.add(key)
            panels = [{k: v for k, v in f.items() if k not in ("kind", "series")} for f in fit]
            name = key[1] + "".join(f"f{f['figure']}" for f in panels if key[0] != "owid")
            out.append({"id": name, "category": category, "series": key[0], "panels": panels})
        if pictures:
            raise SystemExit(f"{pictures} too few for {category} from {', '.join(series)}")
    return out


def draw(folder: str, p: Json) -> None:
    """Put the picture file of each panel into SOURCES/pictures and note its checksum."""
    for f in p["panels"]:
        f["file"] = f"{f['report']}f{f['figure']}.png"
        path = os.path.join(folder, "pictures", f["file"])
        if p["series"] == "owid":
            with open(os.path.join(folder, "owid", f["report"] + ".png"), "rb") as fh:
                data = fh.read()
        else:
            scale = DPI / 72
            y, high = int((f["top"] - 6) * scale), int((f["bottom"] - f["top"] + 12) * scale)
            pdf = find(folder, p["series"], f["report"] + ".pdf")
            page = ["-f", str(f["page"]), "-l", str(f["page"]), "-singlefile"]
            cut = ["-x", "0", "-y", str(y), "-W", str(int(8.5 * DPI)), "-H", str(high)]
            data = subprocess.run(
                ["pdftoppm", "-r", str(DPI), "-png", *page, *cut, pdf],
                capture_output=True, check=True,
            ).stdout  # fmt: skip
        with open(path, "wb") as fh:
            fh.write(data)
        f["sha256"] = hashlib.sha256(data).hexdigest()


def find(folder: str, series: str, name: str) -> str:
    inner = os.path.join(folder, series)
    return os.path.join(inner, next(d for d in os.listdir(inner) if d[0] != "."), name)


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    folder = sys.argv[1]
    if "--owid" in sys.argv:
        owid_download(os.path.join(folder, "owid"))
        return 0
    jobs = []
    for series in ARCHIVES:
        inner = os.path.dirname(find(folder, series, "x"))
        jobs += [(series, os.path.join(inner, n)) for n in os.listdir(inner) if n.endswith(".nxml")]
    with ThreadPoolExecutor(8) as ex:
        candidates = [f for fs in ex.map(lambda j: report(*j), sorted(jobs)) for f in fs]
    web = os.path.join(folder, "owid")
    candidates += [owid(web, n[:-5]) for n in sorted(os.listdir(web)) if n.endswith(".json")]
    pictures = choose(candidates)
    os.makedirs(os.path.join(folder, "pictures"), exist_ok=True)
    for p in pictures:
        draw(folder, p)
    out = {
        "seed": SEED,
        "archives": {s: {"url": NCBI + a, "publisher": who} for s, (a, who) in ARCHIVES.items()},
        "pictures": pictures,
        "candidates": [
            {k: f[k] for k in ("series", "report", "figure", "kind", "why_not") if k in f}
            | ({"title": f["title"]} if "why_not" not in f else {})
            for f in candidates
        ],
    }
    for s in ARCHIVES:
        with open(os.path.join(folder, s + ".tar.gz"), "rb") as fh:
            out["archives"][s]["sha256"] = hashlib.sha256(fh.read()).hexdigest()
    with open(SET, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=True)
        fh.write("\n")
    for s in (*ARCHIVES, "owid"):
        mine = [f for f in candidates if f["series"] == s]
        print(s, collections.Counter(f.get("why_not", f.get("kind")) for f in mine).most_common())
    return 0


if __name__ == "__main__":
    sys.exit(main())
