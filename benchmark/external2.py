"""The second external set: published charts of several publishers, none of them used before.

    python -m benchmark.external2 --fetch FOLDER [--archive FILE]    # download the pictures and check them
    python -m benchmark.external2 --live FOLDER --json RESULT --answers ANSWERS --yes-use-my-claude-account

It works like `external`, and sends the pictures through the same code. The lock also covers the program itself:
`external2.lock.json` has the checksum of the code that was tested.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import urllib.request
import zipfile
from typing import Any
from unittest import mock

from PIL import Image

from . import external, external2_score, external_score, run

Json = dict[str, Any]
SET = os.path.join(external.HERE, "external2_set.json")
LOCK = os.path.join(external.HERE, "external2.lock.json")
PICTURES = (
    "https://github.com/JonathanFerry/email-charts-to-structured-data/releases/download/"
    "v0.2.2/external2-pictures.zip"
)


def rules() -> str:
    """Of the scoring: the locked rules of the first set, and what differs here."""
    h = hashlib.sha256()
    for module in (external_score, external2_score):
        with open(module.__file__, "rb") as fh:
            h.update(fh.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def check_lock() -> Json:
    the_set, lock = external.load(SET), external.load(LOCK)
    if (external.checksum(the_set), rules()) != (lock["set_sha256"], lock["rules_sha256"]):
        raise SystemExit("The second external set or its scoring has changed since it was locked.")
    return the_set


def fetch(the_set: Json, folder: str, archive: str = "") -> None:
    if archive:
        with open(archive, "rb") as fh:
            data = fh.read()
    else:
        with urllib.request.urlopen(PICTURES, timeout=300) as r:
            data = r.read()
    os.makedirs(folder, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for f in (f for p in the_set["pictures"] for f in p["panels"]):
            if f["file"] not in z.namelist():
                raise SystemExit(f"not in the archive: {f['file']}")
            picture = z.read(f["file"])
            if hashlib.sha256(picture).hexdigest() != f["sha256"]:
                raise SystemExit(f"{f['file']} is not the picture that was locked")
            with open(os.path.join(folder, f["file"]), "wb") as out:
                out.write(picture)


def picture(p: Json, folder: str) -> bytes:
    """What is sent: the published chart, or for two charts one page with both, one above the other."""
    files = []
    for f in p["panels"]:
        with open(os.path.join(folder, f["file"]), "rb") as fh:
            files.append(fh.read())
        if hashlib.sha256(files[-1]).hexdigest() != f["sha256"]:
            raise SystemExit(f"{f['file']} is not the picture that was locked")
    if len(files) == 1:
        return files[0]
    parts = [Image.open(io.BytesIO(d), formats=("PNG",)).convert("RGB") for d in files]
    size = max(i.width for i in parts), sum(i.height + external.GAP for i in parts) - external.GAP
    page, y = Image.new("RGB", size, "white"), 0
    for im in parts:
        page.paste(im, (0, y))
        y += im.height + external.GAP
    out = io.BytesIO()
    page.save(out, "PNG")
    return out.getvalue()


def live(
    the_set: Json, pictures: str, folder: str, ask: Any = None
) -> tuple[list[Json], Json] | None:
    """One run through the unchanged pipeline, as for the first set.

    The locked program can refuse to save its own result, and then stops the whole run. Here such a picture counts as
    one where the program found nothing, and the others are still read. Nothing the program decides is changed.
    """
    from email_charts import errors, workspace

    refused: set[str] = set()
    save = workspace.add

    def add(cfg: Any, name: str, row: Json) -> None:
        try:
            save(cfg, name, row)
        except ValueError as e:
            if name != "reads.jsonl":
                raise
            refused.add(row["file"])
            raise errors.ReaderError(str(e)) from None

    with (
        mock.patch.multiple(external, picture=picture, rules=rules),
        mock.patch.object(workspace, "add", add),
    ):
        got = external.live(the_set, pictures, folder, ask, refused)
    if got:
        saved: Json = {}
        for r in external_rows(folder, "partial.jsonl"):
            if "reading" in r:
                saved.setdefault(r["file"].split(".")[0], []).append(r)
        for a in got[1].values():
            if "result" not in a and (parts := saved.get(a["picture_sha256"])):
                a |= {
                    "models": [r["call"]["model"] for r in parts],
                    "readings": [r["reading"] for r in parts],
                    "not_saved": "the program refused to save its result",
                }
    return got


def external_rows(folder: str, name: str) -> list[Json]:
    with open(os.path.join(folder, name), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def main() -> int:
    ap = argparse.ArgumentParser(description="Published charts of several publishers.")
    ap.add_argument("--fetch", metavar="FOLDER", help="download the pictures into this folder")
    ap.add_argument("--archive", default="", help="with --fetch: a copy you already have")
    ap.add_argument("--live", metavar="FOLDER", help="read the pictures in this folder with Claude")
    ap.add_argument("--yes-use-my-claude-account", action="store_true", dest="agreed")
    ap.add_argument(
        "--workspace", default="workspace-external2", help="where a run saves its answers"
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
    summary = external2_score.summarise(the_set["pictures"], got[0])
    out = {
        "kind": "live readings of published charts from several publishers, scored against their data",
        "commit": commit,
        "code": run._code(),
        "code_is_the_locked_one": run._code() == external.load(LOCK)["code_sha256"],
        "set": external.checksum(the_set),
        "rules": rules(),
        "answers": run._answered(folder),
        "criteria": external2_score.judged(summary),
        "result": summary,
    }
    for path, what in ((a.json, out), (a.answers, got[1])):
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(what, fh, indent=1)
                fh.write("\n")
    external.show(summary)
    for name, c in out["criteria"].items():
        met = "met    " if c["met"] else "NOT MET"
        print(f"  {met} {name}: {c['reached']:.1%}, needed {c['needed']:.1%}")
    return 0 if all(c["met"] for c in out["criteria"].values()) else run.EXIT_NOT_MET


if __name__ == "__main__":
    sys.exit(main())
