"""Build the third external set and its reference answers. No AI model is involved at any point.

    python -m benchmark.external3_build SOURCES --owid      # once: download from Our World in Data
    python -m benchmark.external3_build SOURCES             # needs pdftotext and pdftoppm (Poppler)

SOURCES holds one folder for each archive in `ARCHIVES`, unpacked, and `owid` with the downloads. The answers are made
by the unchanged functions of `external2_build`: each value was found by a program in two places given by the publisher.

What is new: no report used in either earlier set, and no chart that was even a candidate from Our World in Data; more
charts with raised footnote numbers; and every second picture from a PDF at 100 instead of 150 dots per inch, because
charts in emails are often smaller.
"""

from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import external2_build as old

Json = dict[str, Any]
SEED = "email-charts external validation 3"
HERE = os.path.dirname(os.path.abspath(__file__))
SET = os.path.join(HERE, "external3_set.json")
EARLIER = [os.path.join(HERE, n) for n in ("external_set.json", "external2_set.json")]
ARCHIVES = {
    **old.ARCHIVES,
    "db": ("68/bd/nchsdatabriefs_NBK605976.tar.gz", "NCHS, Data Briefs"),
}
NCHS = ("db", "nvsr", "estats", "nhsr", "vsrr")
# Left out before any model saw a picture of this set. The last three were chosen by the seed at first; one look at
# each picture beside its answers, before the lock, showed that the answers are not those of the chart. Answers were
# never edited: the seed chose other reports instead.
EXCLUDED = {
    "db508": "its titles were used to develop the title rules of 0.2.2",
    "db505": "the answers are numbers from the text beside figure 1, which prints none",
    "db516": "two of the answers are numbers from the text beside figure 1",
    "nvsr73-07": "figure 1 is a map, and the answers are the ends of the ranges in its legend",
}
PLAN = (  # category, kind, series, pictures, charts in each
    ("footnotes", "footnotes", NCHS, 12, 1),
    ("two charts", "labelled", NCHS, 5, 2),
    ("two charts", "labelled", ("hcup",), 6, 2),
    ("labelled, NCHS", "labelled", NCHS, 6, 1),
    ("labelled, AHRQ", "labelled", ("hcup",), 12, 1),
    ("labelled, Our World in Data", "labelled", ("owid",), 8, 1),
    ("trend", "trend", NCHS, 5, 1),
)
DPI = (150, 100)


def rank(report: str, n: object) -> str:
    return hashlib.sha256(f"{SEED}/{report}/{n}".encode()).hexdigest()


def earlier() -> tuple[set[str], list[Json], set[str]]:
    """Reports used before, the charts used before, and all charts of Our World in Data looked at before."""
    used, charts, web = set(), [], set()
    for path in EARLIER:
        with open(path, encoding="utf-8") as fh:
            the_set = json.load(fh)
        for f in (f for p in the_set["pictures"] for f in p["panels"]):
            used.add(str(f.get("report", f.get("brief"))))
            charts.append(f)
        web |= {c["report"] for c in the_set["candidates"] if c.get("series") == "owid"}
    return used, charts, web


def owid_download(folder: str, most: int = 2000) -> None:
    os.makedirs(folder, exist_ok=True)
    sitemap = old.get(old.OWID + "sitemap.xml", os.path.join(folder, "sitemap.xml")).decode()
    names = set(re.findall(r"/grapher/([\w-]+)<", sitemap)) - earlier()[2]

    def one(name: str) -> None:
        base = os.path.join(folder, name)
        url = f"{old.OWID}grapher/{name}"
        if old.opens_as(json.loads(old.get(url + ".config.json", base + ".json") or b"{}")) == "labelled":  # fmt: skip
            for kind in ("svg", "png", "csv?csvType=filtered"):
                old.get(f"{url}.{kind}", f"{base}.{kind[:3]}")

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, sorted(names, key=lambda n: rank("owid", n))[:most]))


def owid(folder: str, name: str) -> Json:
    if os.path.exists(os.path.join(folder, name + ".svg")):
        return old.owid(folder, name)
    with open(os.path.join(folder, name + ".json"), "rb") as fh:
        line = old.opens_as(json.loads(fh.read() or b"{}")) == "trend"
    why = "opens as lines; this set needs bars only" if line else "does not open as bars or lines"
    return {"series": "owid", "report": name, "figure": 1, "why_not": why}


def choose(candidates: list[Json]) -> list[Json]:
    """The rules of the second set: by the seed, never by how a chart looks; each report for one picture only; for two
    charts, the two figures of a report with the most similar titles."""
    used, seen, _ = earlier()
    used |= set(EXCLUDED)
    by: dict[tuple[str, str], list[Json]] = {}
    for f in candidates:
        if "why_not" not in f and f["report"] not in used:
            by.setdefault((f["series"], f["report"]), []).append(f)
    out = []
    for category, kind, series, pictures, each in PLAN:
        for key in sorted(by, key=lambda k: rank(*k)):
            fit = [f for f in by[key] if f["kind"] == kind or (each == 2 and f["kind"] != "trend")]
            fit.sort(key=lambda f: rank(f["report"], f["figure"]))
            if key[0] not in series or key[1] in used or len(fit) < each or not pictures:
                continue
            if each == 2:
                pairs = [(a, b) for i, a in enumerate(fit) for b in fit[i + 1 :]]
                fit = sorted(max(pairs, key=lambda p: old.alike(*p)), key=lambda f: f["figure"])
            fit = fit[:each]
            if any(old.alike(f, s) >= old.SAME for f in fit for s in seen):
                continue
            seen += fit
            pictures -= 1
            used.add(key[1])
            panels = [{k: v for k, v in f.items() if k not in ("kind", "series")} for f in fit]
            name = key[1] + "".join(f"f{f['figure']}" for f in panels if key[0] != "owid")
            out.append({"id": name, "category": category, "series": key[0], "panels": panels})
        if pictures:
            raise SystemExit(f"{pictures} too few for {category} from {', '.join(series)}")
    return out


def draw(folder: str, p: Json, dpi: int) -> None:
    """Put the picture file of each panel into SOURCES/pictures and note its checksum."""
    for f in p["panels"]:
        f["file"] = f"{f['report']}f{f['figure']}.png"
        if p["series"] == "owid":
            with open(os.path.join(folder, "owid", f["report"] + ".png"), "rb") as fh:
                data = fh.read()
        else:
            f["dpi"], scale = dpi, dpi / 72
            y, high = int((f["top"] - 6) * scale), int((f["bottom"] - f["top"] + 12) * scale)
            pdf = old.find(folder, p["series"], f["report"] + ".pdf")
            page = ["-f", str(f["page"]), "-l", str(f["page"]), "-singlefile"]
            cut = ["-x", "0", "-y", str(y), "-W", str(int(8.5 * dpi)), "-H", str(high)]
            data = subprocess.run(
                ["pdftoppm", "-r", str(dpi), "-png", *page, *cut, pdf],
                capture_output=True, check=True,
            ).stdout  # fmt: skip
        with open(os.path.join(folder, "pictures", f["file"]), "wb") as fh:
            fh.write(data)
        f["sha256"] = hashlib.sha256(data).hexdigest()


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    folder = sys.argv[1]
    web = os.path.join(folder, "owid")
    if "--owid" in sys.argv:
        owid_download(web)
        return 0
    jobs = []
    for series in ARCHIVES:
        inner = os.path.dirname(old.find(folder, series, "x"))
        jobs += [(series, os.path.join(inner, n)) for n in os.listdir(inner) if n.endswith(".nxml")]
    with ThreadPoolExecutor(8) as ex:
        candidates = [f for fs in ex.map(lambda j: old.report(*j), sorted(jobs)) for f in fs]
    candidates += [owid(web, n[:-5]) for n in sorted(os.listdir(web)) if n.endswith(".json")]
    pictures = choose(candidates)
    os.makedirs(os.path.join(folder, "pictures"), exist_ok=True)
    paper = 0
    for p in pictures:
        draw(folder, p, DPI[paper % 2])
        paper += p["series"] != "owid"
    out = {
        "seed": SEED,
        "archives": {s: {"url": old.NCBI + a, "publisher": w} for s, (a, w) in ARCHIVES.items()},
        "excluded": EXCLUDED,
        "pictures": pictures,
        "candidates": [
            {k: f[k] for k in ("series", "report", "figure", "kind", "why_not") if k in f}
            | ({"title": f["title"]} if "why_not" not in f else {})
            for f in candidates
        ],
    }
    for s in ARCHIVES:
        with open(os.path.join(folder, s + ".tar.gz"), "rb") as fh:
            out["archives"][s]["sha256"] = hashlib.file_digest(fh, "sha256").hexdigest()
    with open(SET, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=True)
        fh.write("\n")
    for s in (*ARCHIVES, "owid"):
        mine = [f for f in candidates if f["series"] == s]
        print(s, collections.Counter(f.get("why_not", f.get("kind")) for f in mine).most_common())
    print(collections.Counter(p["category"] for p in pictures), sum(len(f["labels"]) for p in pictures for f in p["panels"]))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
