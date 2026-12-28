"""The third external set: published charts that neither version has seen, read by two versions of the program.

    python -m benchmark.external3 --fetch FOLDER [--archive FILE]    # download the pictures and check them
    python -m benchmark.external3 --live FOLDER --as new --workspace W1 --yes-use-my-claude-account
    python -m benchmark.external3 --live FOLDER --as old --program UNPACKED --workspace W2 --yes-use-my-claude-account
    python -m benchmark.external3 --compare                          # score the saved answers of both; no network

`UNPACKED` is a copy of version 0.2.2 (`git archive v0.2.2 | tar x -C UNPACKED`). Both versions go through
the runner of the second set. The lock covers the pictures, the answers, the scoring and both programs.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time
import urllib.request
import zipfile
from typing import Any
from unittest import mock

Json = dict[str, Any]
HERE = os.path.dirname(os.path.abspath(__file__))
SET = os.path.join(HERE, "external3_set.json")
LOCK = os.path.join(HERE, "external3.lock.json")
RESULTS = os.path.join(HERE, "results")
PICTURES = (
    "https://github.com/JonathanFerry/email-charts-to-structured-data/releases/download/"
    "v0.3.0/external3-pictures.zip"
)


def rules() -> str:
    """A checksum of all scoring used here: the locked rules of the first two sets, and the comparison."""
    from . import external2_score, external3_score, external_score

    h = hashlib.sha256()
    for module in (external_score, external2_score, external3_score):
        with open(str(module.__file__), "rb") as fh:
            h.update(fh.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def check_lock() -> Json:
    from . import external

    the_set, lock = external.load(SET), external.load(LOCK)
    if (external.checksum(the_set), rules()) != (lock["set_sha256"], lock["rules_sha256"]):
        raise SystemExit("The third external set or its scoring has changed since it was locked.")
    return the_set


def fetch(the_set: Json, folder: str, archive: str = "") -> None:
    """Download the pictures, or take a copy you already have, and check each one."""
    if archive:
        with open(archive, "rb") as fh:
            data = fh.read()
    else:
        with urllib.request.urlopen(PICTURES, timeout=300) as r:
            data = r.read()
    os.makedirs(folder, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for f in (f for p in the_set["pictures"] for f in p["panels"]):
            picture = z.read(f["file"])
            if hashlib.sha256(picture).hexdigest() != f["sha256"]:
                raise SystemExit(f"{f['file']} is not the picture that was locked")
            with open(os.path.join(folder, f["file"]), "wb") as out:
                out.write(picture)


def live(the_set: Json, pictures: str, folder: str, ask: Any = None) -> Json | None:
    """One run of whichever email_charts is imported, with what it cost."""
    from . import external, external2, run

    start = time.time()
    with mock.patch.object(external2, "rules", rules):
        got = external2.live(the_set, pictures, folder, ask)
    if got is None:
        return None
    calls = [
        r["call"] for r in external2.external_rows(folder, "partial.jsonl") if "requested" in r["call"]
    ]  # fmt: skip
    tokens: dict[str, int] = {}
    for c in calls:
        for k, v in (c.get("tokens") or {}).items():
            if isinstance(v, int):
                tokens[k] = tokens.get(k, 0) + v
    return {
        "commit": run._commit(),
        "code": run._code(),
        "seconds": round(time.time() - start),
        "requests": len(calls),
        "list_price_usd": round(sum(c.get("list_price_usd") or 0 for c in calls), 2),
        "tokens": tokens,
        "answered": run._answered(folder),
        "set": external.checksum(the_set),
        "rules": rules(),
        "answers": got[1],
    }


def results(the_set: Json, saved: Json) -> list[Json]:
    """What each run found, from its saved answers. A picture the program could not save counts as nothing found."""
    out = []
    for p in the_set["pictures"]:
        a = saved["answers"][p["id"]]
        out.append({"charts": a.get("result", {}).get("charts", []), "sorted": a["sorted"]})
    return out


def compared(the_set: Json, new: Json, old: Json) -> Json:
    from . import external3_score as score

    pictures = the_set["pictures"]
    a, b = results(the_set, new), results(the_set, old)
    out: Json = {}
    for name, saved, found in (("new", new, a), ("old", old, b)):
        summary = score.summarise(pictures, found)
        about = {k: v for k, v in saved.items() if k != "answers"}
        out[name] = {
            **about,
            "criteria": score.judged(summary),
            "errors": score.errors(pictures, found),
            "result": summary,
        }
    out["comparison"] = score.compare(pictures, a, b)
    out["accepted"] = score.accepted(out["new"]["result"], out["comparison"], out["new"]["errors"])
    return out


def path(side: str) -> str:
    return os.path.join(RESULTS, f"external3-{side}-answers.json")


def main() -> int:
    ap = argparse.ArgumentParser(description="Two versions of the program on the same new charts.")
    ap.add_argument("--fetch", metavar="FOLDER", help="download the pictures into this folder")
    ap.add_argument("--archive", default="", help="with --fetch: a copy you already have")
    ap.add_argument("--live", metavar="FOLDER", help="read the pictures in this folder with Claude")
    ap.add_argument("--as", choices=("new", "old"), dest="side", default="new")
    ap.add_argument("--program", default="", help="folder that holds the email_charts to test")
    ap.add_argument("--workspace", default="workspace-external3")
    ap.add_argument("--yes-use-my-claude-account", action="store_true", dest="agreed")
    ap.add_argument("--compare", action="store_true", help="score the saved answers of both runs")
    a = ap.parse_args()
    if a.program:  # before anything imports it
        sys.path.insert(0, os.path.abspath(a.program))
    from . import external, run

    the_set, lock = check_lock(), external.load(LOCK)
    if a.fetch:
        fetch(the_set, a.fetch, a.archive)
        print("All pictures are there and are the ones that were locked.")
    if a.live:
        n = len(the_set["pictures"])
        print(f"Live: {n} public pictures, {2 * n} to {6 * n} requests, and about {-(-n // 20)} to sort.")  # fmt: skip
        if not a.agreed:
            print("This uses your Claude plan. Add --yes-use-my-claude-account to go ahead.")
            return 2
        if run._code() != lock["programs"][a.side]:
            raise SystemExit(f"This is not the program that was locked as {a.side!r}.")
        from email_charts import reader

        reader.preflight(run.MODELS[0])
        got = live(the_set, a.live, os.path.abspath(a.workspace))
        if got is None:
            return 1
        with open(path(a.side), "w", encoding="utf-8") as fh:
            json.dump(got, fh, indent=1)
            fh.write("\n")
    if a.compare:
        out = compared(the_set, external.load(path("new")), external.load(path("old")))
        with open(os.path.join(RESULTS, "external3.json"), "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
            fh.write("\n")
        for side in ("old", "new"):
            print(f"\n=== {side}: {out[side]['commit']}")
            external.show(out[side]["result"])
        for name, ok in out["accepted"].items():
            print(f"  {'met    ' if ok else 'NOT MET'} {name}")
        return 0 if all(out["accepted"].values()) else run.EXIT_NOT_MET
    return 0


if __name__ == "__main__":
    sys.exit(main())
