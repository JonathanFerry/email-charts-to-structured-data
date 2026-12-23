"""The whole pipeline, offline: made-up emails, drawn charts, and scripted stand-ins for Gmail and Claude.

    python examples/demo.py               # runs in a temporary folder
    python examples/demo.py --keep out    # leaves the workspace in ./out to look at

Everything between the two stand-ins is the real program. The stand-ins' answers were written by hand to
show each kind of outcome, so this demonstrates the software, not how accurately Claude reads charts.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from benchmark.charts import Item, Label, Panel, render
from email_charts import __main__ as cli
from email_charts import errors, fetch, reader
from tests.support import Claude, Gmail, chart, mail, reading

PRICES = {0: 480, 23.6: 432.8, 38.2: 403.6, 50: 380, 61.8: 356.4, 100: 280}
LADDER = {s: f"{s:.2f}% ({p:.2f})" for s, p in PRICES.items()}


def picture(symbol: str, labels: list[Label]) -> bytes:
    panel = Panel(symbol, "Daily", "2026-01-05", "2024", "2026", "up", labels)
    return render(Item(symbol, "plain", True, [panel]))


def heights(low: float, high: float, *values: tuple[str, str, float]) -> list[Label]:
    return [Label(v, role, (at - low) / (high - low)) for v, role, at in values]


LADDER_CHART = picture(
    "DEMO",
    heights(260, 500, *((LADDER[s], "ladder", p) for s, p in PRICES.items()),
            ("455.10", "last price", 455.1), ("311.75", "line", 311.75)),
)  # fmt: skip
SECOND_CHART = picture(
    "SMPL", heights(10, 20, ("12.50", "line", 12.5), ("17.25", "last price", 17.25))
)
NO_CHART = render(Item("page", "not a chart", False, []))


def levels(*skip: float) -> list[tuple[str, str]]:
    return [(LADDER[s], "ladder level") for s in PRICES if s not in skip]


FIRST = reading(
    chart("DEMO", *levels(61.8), ("61.80% (3?6.40)", "ladder level"), ("455.10", "last price"),
          ("311.75", "line"), chart_date="2026-01-05", first_year="2024", last_year="2026"),
    sender_says="The sender expects a pullback to the 38.2% level.",
)  # fmt: skip
SECOND = reading(
    chart("DEMO", *levels(61.8), ("61.80% (3?6.40)", "tag"), ("455.10", "cursor readout"),
          chart_date="2026-01-05", first_year="2024", last_year="2026"),
)  # fmt: skip
OTHER = reading(chart("SMPL", ("12.50", "line"), ("17.25", "last price"), chart_date="2026-01-05"))

MAILBOX = {
    "1": mail("Levels to watch", LADDER_CHART, text="I expect a pullback to the 38.2% level."),
    "2": mail(
        "Reminder", LADDER_CHART, text="Same chart as before. I now think it breaks out instead."
    ),
    "3": mail("Meeting notes", NO_CHART),
    "4": mail("Another one", SECOND_CHART),
}


class Scripted:
    """Stands in for Claude: knows which picture it is shown by its size-independent fingerprint."""

    def __init__(self) -> None:
        self.down = True  # the second chart fails until this is switched off
        self.requests = 0
        self.known: dict[str, str] = {}

    def __call__(self, model, imgs, text, answer, timeout=0):  # type: ignore[no-untyped-def]
        self.requests += 1
        if answer is reader.SORT:
            labels = ("chart", "not_chart", "chart")
            return {"items": [{"number": n, "label": x} for n, x in enumerate(labels, 1)]}, {}
        if answer is reader.READ and "Another one" in text:
            if self.down:
                raise errors.ReaderError("Claude Code reported a problem: overloaded")
            return OTHER, {"model": f"mock-{model}-1"}
        script = Claude({"opus": FIRST, "sonnet": SECOND}, real=["311.75"])
        got, _ = script(model, imgs, text, answer)
        return got, {"model": f"mock-{model}-1"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Offline demonstration with made-up data.")
    ap.add_argument("--keep", metavar="FOLDER", help="leave the workspace here")
    a = ap.parse_args()
    print("DEMO: made-up emails and scripted answers. No Gmail, no Claude, no accuracy claim.")
    with tempfile.TemporaryDirectory() as d:
        folder = os.path.abspath(a.keep) if a.keep else d
        os.makedirs(folder, exist_ok=True)
        return show(folder)


def show(folder: str) -> int:
    conf, ws = os.path.join(folder, "config.toml"), os.path.join(folder, "workspace")
    with open(conf, "w", encoding="utf-8") as fh:
        fh.write('senders = ["news@example.com"]\nafter = "2026/01/01"\n')
        fh.write("[reader]\nsend_to_claude = true\nparallel = 1\n")
    claude, gmail = Scripted(), Gmail(MAILBOX)

    def run(*args: str) -> tuple[int, list[str]]:
        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            mock.patch.object(fetch, "service", lambda: gmail),
            mock.patch.object(reader, "ask", claude),
            mock.patch.object(reader, "preflight", lambda m: "mock"),
            mock.patch("email_charts.pipeline.BACKOFF", 0),
        ):
            code = cli.main([*args, "--config", conf])
        lines = [x for x in out.getvalue().splitlines() if not x.startswith("Results:")]
        return code, lines

    def results(name: str) -> str:
        with open(os.path.join(ws, "results", name), encoding="utf-8") as fh:
            return fh.read()

    def heading(text: str) -> None:
        print(f"\n--- {text}")

    heading("1. First run: 4 emails, one picture sent twice, and Claude fails on one chart")
    code, said = run()
    print(*said, f"exit code {code} (some items failed), {claude.requests} requests", sep="\n")

    heading("2. Second run: only the failed chart is read again")
    claude.down, before = False, claude.requests
    code, said = run()
    print(*said, f"exit code {code} (done), {claude.requests - before} requests", sep="\n")

    heading("3. How sure each number is, and why")
    rows = [json.loads(x) for x in results("charts.jsonl").splitlines()]
    first = next(r for r in rows if r["symbol"] == "DEMO" and not r["repeat"])
    for x in first["levels"]:
        why = next(e["why"] for e in reversed(x["evidence"]) if "why" in e)
        print(f"{x['value']:17} {x['status']:13} {why}")

    heading("4. The evidence behind one second look: altered copies that had to be rejected")
    looked = next(x for x in first["levels"] if x["status"] == "second_look")
    for v in looked["evidence"][-1]["votes"]:
        print(f"{v['model']:7} {v['shown']:7} {'real' if v['real'] else 'altered':8} {v['answer']}")

    heading("5. The same chart in a later email keeps that email's own words")
    again = next(r for r in rows if r["repeat"])
    print(f"{again['email_subject']}: {again['email_text_excerpt']}")
    print(f"same chart ID: {again['chart_id'] == first['chart_id']}")

    heading("6. Where a number came from")
    p = first["provenance"]
    print(f"observation {first['levels'][0]['id']}, email {first['email_id']}")
    print(f"models {', '.join(p['models'])}; pipeline {p['pipeline']}; settings {p['config']}")

    heading("7. Validation summary (run.json)")
    s = json.loads(results("run.json"))
    print("images: " + "; ".join(f"{k}: {v}" for k, v in s["images"].items() if v))
    print("numbers: " + "; ".join(f"{k}: {v}" for k, v in s["numbers"].items() if v))
    print(f"unfinished: {s['unfinished']}; files with checksums: {len(s['files'])}")

    heading("8. The Markdown report (first chart)")
    print(results("2026-01.md").split("UTC: Levels to watch\n\n")[1].split("\n## ")[0].strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
