"""Run the benchmark.

    python -m benchmark.run                          # simulated readers, dev set, no network
    python -m benchmark.run --split holdout --compare bdb8981    # this version and an older one
    python -m benchmark.run --live --yes-use-my-claude-account   # real readings; costs usage

Live runs send only the made-up pictures. They are never part of the tests or CI.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import charts, score, simulate

MODELS = ("opus", "sonnet")
TARGET = 0.975  # confirmed numbers right; fixed before the first version was tested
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


def live(it: charts.Item) -> dict[str, Any]:
    from email_charts import config, pipeline

    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "images"))
        with open(os.path.join(d, "images", "x.png"), "wb") as fh:
            fh.write(charts.render(it))
        cfg = config.Config([], "", d, read_model=MODELS[0], second_model=MODELS[1])
        email = {"id": "benchmark", "subject": "", "text": "", "html": ""}
        got = pipeline._read(cfg, pipeline.Runner(1), "x.png", email, pipeline.reader.ask, {})
        if got.stop:
            raise got.stop
        return dict(got.row["result"])


def _role_of(what: str, value: str) -> str:
    from . import roles

    return roles.role(what, value)


def run(split: str, reader: Any, parallel: int = 1, limit: int | None = None) -> dict[str, Any]:
    todo = charts.items(split)
    if limit:  # the same share of every category
        todo = [i for i in todo if int(i.id.rsplit("-", 1)[1]) < limit]
    with ThreadPoolExecutor(parallel) as pool:
        results = list(pool.map(reader, todo))
    graded: list[tuple[charts.Item, Counter[str]]] = [
        (i, score.grade(i, r, _role_of)) for i, r in zip(todo, results, strict=True)
    ]
    return score.summarise(graded)


def older(ref: str, split: str) -> dict[str, Any]:
    """The same simulation with the rules of an earlier commit, in a separate process."""
    if not ref.replace("-", "").replace(".", "").isalnum() or ref.startswith("-"):
        raise SystemExit("not a commit or tag")
    files = subprocess.run(
        ["git", "archive", ref, "email_charts"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    with tempfile.TemporaryDirectory() as d:
        tarfile.open(fileobj=io.BytesIO(files)).extractall(d, filter="data")
        code = (
            "import sys, json; sys.path[:0] = sys.argv[1:3]; from benchmark import run; "
            "import email_charts; assert email_charts.__file__.startswith(sys.argv[1]); "
            "print(json.dumps(run.run(sys.argv[3], run.simulated)))"
        )
        p = subprocess.run(
            [sys.executable, "-c", code, os.path.realpath(d), ROOT, split],
            capture_output=True, text=True, check=True, cwd=d,
        )  # fmt: skip
    return dict(json.loads(p.stdout))


def show(name: str, m: dict[str, Any]) -> None:
    print(f"\n{name}")
    for k, v in m["all"].items():
        if isinstance(v, dict) and v["of"]:
            print(f"  {k:34}{v['good']:5} of {v['of']:5}  {100 * v['share']:5.1f}%"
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
    ap.add_argument("--json", metavar="FILE", help="also save the numbers")
    a = ap.parse_args()
    if charts.checksum("holdout") != charts.locked():
        print("The holdout set has changed since it was locked.", file=sys.stderr)
        return 1
    n = len(charts.CATEGORIES) * min(a.limit or 10**6, charts.PER_CATEGORY[a.split])
    out: dict[str, Any] = {"split": a.split, "holdout": charts.locked()}
    if a.live:
        print(f"Live: {n} made-up pictures, 2 to 4 requests each to {' and '.join(MODELS)}.")
        if not a.agreed:
            print("This uses your Claude plan. Add --yes-use-my-claude-account to go ahead.")
            return 2
        from email_charts import reader

        reader.preflight(MODELS[0])
        out["kind"] = "live readings, automatic grading against the drawing instructions"
        out["this version"] = run(a.split, live, 3, a.limit)
    else:
        print(
            "SIMULATED readers with made-up mistakes. This is not a measure of how well Claude reads."
        )
        out["kind"] = "simulation"
        out["this version"] = run(a.split, simulated, 1, a.limit)
        if a.compare:
            out[a.compare] = older(a.compare, a.split)
            show(f"Version {a.compare}, {a.split} set", out[a.compare])
    show(f"This version, {a.split} set", out["this version"])
    if a.live:
        got = out["this version"]["all"]["confirmed numbers right"]
        met = got["share"] is not None and got["share"] >= TARGET
        print(f"\nTarget {100 * TARGET}%: {'met' if met else 'not met'}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
