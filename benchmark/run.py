"""Run the benchmark.

    python -m benchmark.run                          # simulated readers, dev set, no network
    python -m benchmark.run --split holdout --compare bdb8981    # this version and an older one
    python -m benchmark.run --live --yes-use-my-claude-account   # real readings; costs usage

Live runs send only the made-up pictures. They are never part of the tests or CI.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from dataclasses import asdict
from typing import Any

from . import charts, score, simulate

MODELS = ("opus", "sonnet")
# What a live run has to reach on the holdout set, all of it. The first was fixed before the first version was
# tested; the others before the third holdout set was used. Without them, confirming little would be enough.
CRITERIA = {
    "confirmed numbers right": 0.975,
    "labels confirmed right": 0.75,
    "labels listed right": 0.90,
    "facts given that are right": 0.95,
    "true facts given right": 0.90,
    "panels found": 0.95,
    "pictures with a chart noticed": 0.95,
    "pictures said to have a chart that do": 0.95,
}
EXIT_NOT_MET = 3  # a finished live run that misses a criterion
ROOT = os.path.dirname(charts.HERE)


def simulated(it: charts.Item) -> dict[str, Any]:
    """Combine two made-up readings with whichever version of email_charts is installed or on the path."""
    from email_charts import crosscheck, pipeline

    result = pipeline.combine(*(simulate.read(it, m) for m in MODELS))
    unclear = (
        result["unclear"] if "unclear" in result else pipeline.too_blurry(result)
    )  # before 0.2
    if not unclear:
        crosscheck.settle(result, MODELS, [], simulate.second_look(it))
    return dict(result)


def _code() -> str:
    """A checksum of the whole program, prompts and rules included."""
    from email_charts import pipeline

    here = os.path.dirname(pipeline.__file__)
    h = hashlib.sha256()
    for name in sorted(n for n in os.listdir(here) if n.endswith(".py")):
        with open(os.path.join(here, name), "rb") as fh:
            h.update(name.encode() + b"\0" + fh.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def live(todo: list[charts.Item], folder: str, ask: Any = None) -> list[dict[str, Any]] | None:
    """Send the pictures through the real pipeline: sorting, two readings, second look.

    Every answer is saved in `folder` as it comes, so a stopped run goes on where it was. None until every
    picture is done: leaving out the ones that failed would flatter the result.
    """
    from email_charts import config, pipeline, reader, store, workspace

    cfg = config.Config(
        [],
        "",
        folder,
        read_model=MODELS[0],
        second_model=MODELS[1],
        parallel=6,
        send_to_claude=True,
    )
    workspace.prepare(cfg)
    truth = json.dumps([asdict(i) for i in todo], sort_keys=True)
    drawn = [charts.render(i) for i in todo]
    made = {
        "pictures": hashlib.sha256(truth.encode()).hexdigest(),
        "models": MODELS,
        "drawn": hashlib.sha256(b"".join(hashlib.sha256(d).digest() for d in drawn)).hexdigest(),
        "code": _code(),
    }
    note = cfg.path("benchmark.json")
    if os.path.exists(note):
        with open(note, encoding="utf-8") as fh:
            if json.load(fh) != json.loads(json.dumps(made)):
                raise SystemExit(
                    f"{folder} holds a run with other pictures, models or code. Use another --folder: "
                    "old answers must not count as a result of this version."
                )
    else:
        store.write(note, json.dumps(made))
    names = {}
    have = {e["id"] for e in workspace.rows(cfg, "emails.jsonl")}
    for n, (it, data) in enumerate(zip(todo, drawn, strict=True)):
        digest = hashlib.sha256(data).hexdigest()
        names[it.id] = f"{digest}.png"
        store.write(cfg.path("images", names[it.id]), data)
        if it.id in have:
            continue
        image = {"file": names[it.id], "sha256": digest, "name": "", "type": "image/png"}
        blank = dict.fromkeys(("from", "subject", "text", "html"), "")
        workspace.add(cfg, "emails.jsonl", {"id": it.id, "date_ms": n, **blank, "images": [image]})
    pipeline.sort(cfg, ask)
    pipeline.read(cfg, limit=len(todo), ask=ask)
    s = workspace.state(cfg)
    if waiting := sum(s.of(f) in workspace.OPEN for f in names.values()):
        print(f"{waiting} pictures are not finished. Run the same command again to go on.")
        return None
    for n, model in enumerate(MODELS):
        by = {reader.model_id(s.reads[f]["models"][n]) for f in names.values() if f in s.reads}
        if len(by) > 1:
            raise SystemExit(
                f"{model} was answered by more than one model: {', '.join(sorted(by))}"
            )
    return [_outcome(s, f) for f in names.values()]


def _commit() -> str:
    """The commit this runs from, "-changed" if files differ from it, "" outside a repository."""

    def git(*args: str) -> str:
        try:
            p = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
        except OSError:  # no git here
            return ""
        return p.stdout.strip() if not p.returncode else ""

    changed = git("status", "--porcelain", "--untracked-files=no")
    return git("rev-parse", "HEAD") + ("-changed" if changed else "")


def _answered(folder: str) -> dict[str, Any]:
    """Who answered, how often, and which program asked: from the records of a finished live run."""
    from email_charts import config, workspace

    s = workspace.state(config.Config([], "", folder, send_to_claude=True))
    calls = [c for r in s.reads.values() for c in r["calls"]]
    sorts = Counter(
        f"{r['requested']} -> {r['model']}" for r in s.sorted.values() if "requested" in r
    )
    return {
        "requests by model asked for -> model that answered": dict(
            Counter(f"{c['requested']} -> {c['model']}" for c in calls)
        ),
        "pictures sorted by": dict(sorts),
        "second look": dict(Counter(r["second_look"] for r in s.reads.values())),
        "claude_code": sorted({c.get("claude_code", "") for c in calls}),
        "read": sorted(r["at"] for r in s.reads.values())[:: max(1, len(s.reads) - 1)],
    }


def _outcome(s: Any, name: str) -> dict[str, Any]:
    """What the pipeline made of one picture. A repeat has the result of the image it repeats."""
    first = s.origin(name)
    got = s.reads[first]["result"] if first in s.reads else {"is_chart": False, "charts": []}
    repeats = s.sorted[first]["label"] if first != name else ""
    return {**got, "sorted": s.sorted[name]["label"], "repeats": repeats}


def _role_of(what: str, value: str) -> str:
    from . import roles

    return roles.role(what, value)


def chosen(split: str, limit: int | None = None) -> list[charts.Item]:
    """The set, or the same share of every category."""
    return [i for i in charts.items(split) if not limit or int(i.id.rsplit("-", 1)[1]) < limit]


def graded(todo: list[charts.Item], results: list[dict[str, Any]]) -> dict[str, Any]:
    return score.summarise(
        [(i, score.grade(i, r, _role_of)) for i, r in zip(todo, results, strict=True)]
    )


def run(split: str, limit: int | None = None) -> dict[str, Any]:
    todo = chosen(split, limit)
    return graded(todo, [simulated(i) for i in todo])


def older(ref: str, split: str, limit: int | None = None) -> dict[str, Any]:
    """The same simulation with the rules of an earlier commit, in a separate process."""
    if not ref.replace("-", "").replace(".", "").isalnum() or ref.startswith("-"):
        raise SystemExit("not a commit or tag")
    got = subprocess.run(["git", "archive", ref, "email_charts"], cwd=ROOT, capture_output=True)
    if got.returncode:
        raise SystemExit(f"there is no commit or tag {ref} here")
    files = got.stdout
    with tempfile.TemporaryDirectory() as d:
        tarfile.open(fileobj=io.BytesIO(files)).extractall(d, filter="data")
        code = (
            "import sys, json; sys.path[:0] = sys.argv[1:3]; from benchmark import run; "
            "import email_charts; assert email_charts.__file__.startswith(sys.argv[1]); "
            "print(json.dumps(run.run(sys.argv[3], int(sys.argv[4]) or None)))"
        )
        p = subprocess.run(
            [sys.executable, "-c", code, os.path.realpath(d), ROOT, split, str(limit or 0)],
            capture_output=True, text=True, check=True, cwd=d,
        )  # fmt: skip
    return dict(json.loads(p.stdout))


def judged(m: dict[str, Any]) -> dict[str, tuple[float, float, bool]]:
    """Each criterion: what is needed, what was reached, and whether that is enough."""
    shares = {k: m["all"][k]["good"] / (m["all"][k]["of"] or 1) for k in CRITERIA}  # not rounded
    return {k: (least, shares[k], shares[k] >= least) for k, least in CRITERIA.items()}


def show(name: str, m: dict[str, Any]) -> None:
    print(f"\n{name}")
    for k, v in m["all"].items():
        if isinstance(v, dict) and v["of"]:
            print(f"  {k:42}{v['good']:5} of {v['of']:5}  {100 * v['share']:5.1f}%"
                  f"  (95%: {100 * v['low']:.1f} to {100 * v['high']:.1f})")  # fmt: skip
    print(f"  {'by category':22}{'confirmed right':>18}{'labels confirmed':>20}")
    for c in charts.CATEGORIES[:-1]:
        a, b = m[c]["confirmed numbers right"], m[c]["labels confirmed right"]
        print(f"  {c:22}{a['good']:7} of {a['of']:4}{b['good']:9} of {b['of']:4}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Benchmark on made-up charts with known answers.")
    ap.add_argument("--split", choices=list(charts.PER_CATEGORY), default="dev")
    ap.add_argument(
        "--compare", metavar="COMMIT", help="also run an older version's rules (simulated only)"
    )
    ap.add_argument("--live", action="store_true", help="real readings through Claude Code")
    ap.add_argument("--yes-use-my-claude-account", action="store_true", dest="agreed")
    ap.add_argument("--limit", type=int, help="pictures per category")
    ap.add_argument(
        "--folder", default="workspace-benchmark", help="where a live run saves its answers"
    )
    ap.add_argument("--json", metavar="FILE", help="also save the numbers")
    a = ap.parse_args()
    if a.limit is not None and a.limit < 1:
        ap.error("--limit must be 1 or more")
    if a.live and a.compare:
        ap.error("--compare works with simulated readers only")
    if charts.checksum("holdout") != charts.locked():
        print("The holdout set has changed since it was locked.", file=sys.stderr)
        return 1
    n = len(charts.CATEGORIES) * min(a.limit or 10**6, charts.PER_CATEGORY[a.split])
    out: dict[str, Any] = {
        "split": a.split,
        "pictures": n,
        "holdout": charts.locked(),
    }
    if a.live:
        print(
            f"Live: {n} made-up pictures: {2 * n} to {4 * n} requests to {' and '.join(MODELS)}, and about "
            f"{-(-n // 20)} small ones to sort them. Failed ones are tried again."
        )
        if not a.agreed:
            print("This uses your Claude plan. Add --yes-use-my-claude-account to go ahead.")
            return 2
        from email_charts import reader

        reader.preflight(MODELS[0])
        out |= {"commit": _commit(), "code": _code()}
        out["kind"] = "live readings, automatic grading against the drawing instructions"
        todo = chosen(a.split, a.limit)
        results = live(todo, os.path.abspath(a.folder))
        if results is None:
            return 1
        out["this version"] = graded(todo, results)
        out["answers"] = _answered(os.path.abspath(a.folder))
    else:
        print(
            "SIMULATED readers with made-up mistakes. This is not a measure of how well Claude reads."
        )
        out |= {"kind": "simulation", "commit": _commit(), "code": _code()}
        out["this version"] = run(a.split, a.limit)
        if a.compare:
            out[a.compare] = older(a.compare, a.split, a.limit)
            show(f"Version {a.compare}, {a.split} set", out[a.compare])
    show(f"This version, {a.split} set", out["this version"])
    if a.live:
        out["criteria"] = judged(out["this version"])
        full = a.split == "holdout" and not a.limit
        print(
            "\nFixed beforehand, all needed:"
            if full
            else "\nFor orientation only: the criteria are for the whole holdout set"
        )
        for name, (least, share, met) in out["criteria"].items():
            print(f"  {'met    ' if met else 'NOT MET'} {name}: {share:.1%}, at least {least:.1%}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
    if a.live and full and not all(met for _, _, met in out["criteria"].values()):
        return EXIT_NOT_MET
    return 0


if __name__ == "__main__":
    sys.exit(main())
