"""The external set: real charts published by the US National Center for Health Statistics (NCHS).

    python -m benchmark.external --fetch FOLDER [--archive FILE]     # download the pictures and check them
    python -m benchmark.external --live FOLDER --json RESULT --answers ANSWERS --yes-use-my-claude-account

The pictures are in the public domain, but are not kept in this repository, which holds no pictures at all. Their
addresses and checksums are in `external_set.json`. How the reference answers were made: `external_build.py`. How
they are scored: `external_score.py`. Set and scoring are locked by `external.lock.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import tarfile
import textwrap
import urllib.request
from typing import Any

from PIL import Image, ImageDraw

from . import external_score as score
from . import run

Json = dict[str, Any]
HERE = os.path.dirname(os.path.abspath(__file__))
SET = os.path.join(HERE, "external_set.json")
LOCK = os.path.join(HERE, "external.lock.json")
ARCHIVE = "https://ftp.ncbi.nlm.nih.gov/pub/litarch/68/bd/nchsdatabriefs_NBK605976.tar.gz"
GAP = 40


def load(path: str = SET) -> Json:
    with open(path, encoding="utf-8") as fh:
        return dict(json.load(fh))


def checksum(the_set: Json) -> str:
    """Of the pictures and their reference answers."""
    return hashlib.sha256(json.dumps(the_set["pictures"], sort_keys=True).encode()).hexdigest()


def rules() -> str:
    """Of the scoring rules and criteria."""
    with open(score.__file__, "rb") as fh:
        return hashlib.sha256(fh.read().replace(b"\r\n", b"\n")).hexdigest()


def check_lock() -> Json:
    the_set, lock = load(), load(LOCK)
    if (checksum(the_set), rules()) != (lock["set_sha256"], lock["rules_sha256"]):
        raise SystemExit("The external set or its scoring has changed since it was locked.")
    return the_set


def fetch(the_set: Json, folder: str, archive: str = "") -> None:
    """Take the pictures out of the archive. NCBI adds new briefs to it, so each picture has its own checksum."""
    want = {f["file"]: f["sha256"] for p in the_set["pictures"] for f in p["panels"]}
    if archive:
        with open(archive, "rb") as fh:
            data = fh.read()
    else:
        with urllib.request.urlopen(ARCHIVE, timeout=300) as r:
            data = r.read()
    os.makedirs(folder, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        for m in t:
            name = os.path.basename(m.name)
            if name in want and (fh := t.extractfile(m)):
                picture = fh.read()
                if hashlib.sha256(picture).hexdigest() != want[name]:
                    raise SystemExit(f"{name} is not the picture that was locked")
                with open(os.path.join(folder, name), "wb") as out:
                    out.write(picture)
                del want[name]
    if want:
        raise SystemExit(f"not in the archive: {', '.join(sorted(want))}")


def picture(p: Json, folder: str) -> bytes:
    """What is sent: the published file itself, or for two charts one page with both, one above the other. A chart whose
    file does not show its title gets the published title above it."""
    files = []
    for f in p["panels"]:
        with open(os.path.join(folder, f["file"]), "rb") as fh:
            data = fh.read()
        if hashlib.sha256(data).hexdigest() != f["sha256"]:
            raise SystemExit(f"{f['file']} is not the picture that was locked")
        files.append(data)
    if len(files) == 1:
        return files[0]
    parts = []
    for f, data in zip(p["panels"], files, strict=True):
        im = Image.open(io.BytesIO(data), formats=("JPEG",)).convert("RGB")
        if not f["shows_title"]:
            title = f"Figure {f['figure']}. {f['title']}".replace("\u2013", "-")
            lines = textwrap.wrap(title, im.width // 11)
            page = Image.new("RGB", (im.width, im.height + 28 * len(lines) + 12), "white")
            draw = ImageDraw.Draw(page)
            for n, line in enumerate(lines):
                draw.text((8, 6 + 28 * n), line, fill="black", font_size=20)
            page.paste(im, (0, page.height - im.height))
            im = page
        parts.append(im)
    size = max(i.width for i in parts), sum(i.height for i in parts) + GAP * (len(parts) - 1)
    page, y = Image.new("RGB", size, "white"), 0
    for im in parts:
        page.paste(im, (0, y))
        y += im.height + GAP
    out = io.BytesIO()
    page.save(out, "PNG")
    return out.getvalue()


def live(
    the_set: Json, pictures: str, folder: str, ask: Any = None, refused: Any = ()
) -> tuple[list[Json], Json] | None:
    """Send the pictures once through the unchanged pipeline: sorting, two readings, second look. Results in the order
    of the set, and every answer. None until every picture is done: leaving out failures would flatter the result.
    `refused` are pictures that the program can't finish: they stay in the result, with nothing found."""
    from email_charts import config, pipeline, reader, store, workspace

    cfg = config.Config(
        [], "", folder, read_model=run.MODELS[0], second_model=run.MODELS[1],
        parallel=6, send_to_claude=True,
    )  # fmt: skip
    workspace.prepare(cfg)
    drawn = [picture(p, pictures) for p in the_set["pictures"]]
    digests = [hashlib.sha256(d).hexdigest() for d in drawn]
    made = {"set": checksum(the_set), "rules": rules(), "pictures": digests, "code": run._code()}
    note = cfg.path("benchmark.json")
    if not os.path.exists(note):
        store.write(note, json.dumps(made))
    elif load(note) != made:
        raise SystemExit(f"{folder} holds a run with other pictures, rules or code. Use another.")
    names = {}
    have = {e["id"] for e in workspace.rows(cfg, "emails.jsonl")}
    for n, (p, data, digest) in enumerate(zip(the_set["pictures"], drawn, digests, strict=True)):
        kind = "png" if data.startswith(b"\x89PNG") else "jpeg"
        names[p["id"]] = f"{digest}.{kind}"
        store.write(cfg.path("images", names[p["id"]]), data)
        if p["id"] not in have:
            image = {"file": names[p["id"]], "sha256": digest, "name": "", "type": f"image/{kind}"}
            blank = dict.fromkeys(("from", "subject", "text", "html"), "")
            row = {"id": p["id"], "date_ms": n, **blank, "images": [image]}
            workspace.add(cfg, "emails.jsonl", row)
    pipeline.sort(cfg, ask)
    pipeline.read(cfg, limit=len(names), ask=ask)
    s = workspace.state(cfg)
    if waiting := sum(s.of(f) in workspace.OPEN and f not in refused for f in names.values()):
        print(f"{waiting} pictures are not finished. Run the same command again to go on.")
        return None
    results, answers = [], {}
    for name, f in names.items():
        r = s.reads.get(f)
        if f in refused:
            results.append({"charts": [], "sorted": s.sorted[f]["label"]})
        else:
            results.append(run._outcome(s, f))
        answers[name] = {"picture_sha256": f.split(".")[0], "sorted": s.sorted[f]["label"]}
        if r:
            answers[name] |= {
                "models": r["models"],
                "second_look": r["second_look"],
                "readings": r["raw"],
                "result": {"charts": r["result"]["charts"]},
            }
    for n, model in enumerate(run.MODELS):
        by = {reader.model_id(a["models"][n]) for a in answers.values() if "models" in a}
        if len(by) > 1:
            raise SystemExit(f"{model} was answered by more than one model: {', '.join(by)}")
    return results, answers


def show(summary: Json) -> None:
    def between(x: list[float] | None) -> str:
        return f"{100 * x[0]:.1f} to {100 * x[1]:.1f}%" if x else "no spread"

    for group in [g for g in summary if g not in ("counts", "by picture")]:
        print(f"\n{group}: {summary[group]['pictures']} pictures")
        for name, m in summary[group].items():
            if isinstance(m, dict) and m["of"]:
                print(
                    f"  {name:41}{m['good']:4} of {m['of']:4} {100 * m['share']:6.1f}%"
                    f"  by picture: {between(m['by_picture'])}"
                )


def main() -> int:
    ap = argparse.ArgumentParser(description="Real published charts with answers from their data.")
    ap.add_argument("--fetch", metavar="FOLDER", help="download the pictures into this folder")
    ap.add_argument("--archive", default="", help="with --fetch: a copy you already have")
    ap.add_argument("--live", metavar="FOLDER", help="read the pictures in this folder with Claude")
    ap.add_argument("--yes-use-my-claude-account", action="store_true", dest="agreed")
    ap.add_argument(
        "--workspace", default="workspace-external", help="where a run saves its answers"
    )
    ap.add_argument("--json", metavar="FILE", help="save the numbers")
    ap.add_argument("--answers", metavar="FILE", help="save every answer")
    a = ap.parse_args()
    the_set = check_lock()
    if a.fetch:
        fetch(the_set, a.fetch, a.archive)
        print("All pictures are there and are the ones that were locked.")
    if not a.live:
        return 0
    n = len(the_set["pictures"])
    print(
        f"Live: {n} public pictures, {2 * n} to {4 * n} requests, and about {-(-n // 20)} to sort."
    )
    if not a.agreed:
        print("This uses your Claude plan. Add --yes-use-my-claude-account to go ahead.")
        return 2
    from email_charts import reader

    reader.preflight(run.MODELS[0])
    commit, folder = run._commit(), os.path.abspath(a.workspace)
    got = live(the_set, a.live, folder)
    if got is None:
        return 1
    summary = score.summarise(the_set["pictures"], got[0])
    out = {
        "kind": "live readings of real published charts, scored against NCHS data",
        "commit": commit,
        "code": run._code(),
        "set": checksum(the_set),
        "rules": rules(),
        "answers": run._answered(folder),
        "criteria": score.judged(summary),
        "result": summary,
    }
    for path, what in ((a.json, out), (a.answers, got[1])):
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(what, fh, indent=1)
                fh.write("\n")
    show(summary)
    for name, c in out["criteria"].items():
        print(
            f"  {'met    ' if c['met'] else 'NOT MET'} {name}: {c['reached']:.1%}, needed {c['needed']:.1%}"
        )
    return 0 if all(c["met"] for c in out["criteria"].values()) else run.EXIT_NOT_MET


if __name__ == "__main__":
    sys.exit(main())
