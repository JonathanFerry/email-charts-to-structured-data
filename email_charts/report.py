"""Write the results: one Markdown file per month, a summary, and JSON for programs."""

from __future__ import annotations

import collections
import datetime
import hashlib
import json
import os
import re
import unicodedata
from typing import Any

from . import __version__, mailtext, schema, store, workspace
from .config import Config
from .schema import Json


def clean(s: object) -> str:
    """Text from emails and pictures is not trusted: nothing in it may become a link, an image, HTML or a
    new line in the Markdown. Addresses are written the way security reports do: https[:]//, www[.]"""
    text = "".join(" " if unicodedata.category(ch)[0] in "CZ" else ch for ch in str(s))
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(?i)\b(https?|ftp|file|javascript|data|mailto|xmpp|tel):", r"\1[:]", text)
    text = re.sub(r"(?i)\bwww\.", "www[.]", text)
    text = re.sub(r"(?<=[\w-])\.(?=[^\W\d_]{2})", "[.]", text)  # any site name, in any script
    text = re.sub(r"(?<=[\w.+-])@(?=\w)", "[@]", text)
    text = text.replace("&", "&amp;")
    return re.sub(r"([\\`*_\[\]<>|#!~])", r"\\\1", text)


_GROUPS = (
    ("Confirmed numbers", (schema.CORROBORATED, schema.SECOND_LOOK)),
    ("Worked out by arithmetic, not read", (schema.INFERRED,)),
    ("Disputed numbers", (schema.DISPUTED,)),
    ("Unconfirmed numbers", (schema.UNCONFIRMED,)),
    ("Numbers read once, unchecked", (schema.OBSERVED,)),
    ("Confirmed by an older version's weaker rules", (schema.LEGACY,)),
)
_ENDS = {
    "up": "ends higher than it starts",
    "down": "ends lower than it starts",
    "flat": "ends about where it starts",
}
EXCERPT = 300


def _export(e: Json, name: str, read: Json, n: int, c: Json) -> Json:
    """One line of charts.jsonl. See docs/output.md."""
    res, first = read["result"], read["email"] == e["id"]
    sha, chart = name.split(".")[0], f"{name[:16]}-{n}"
    levels = [{"id": f"{chart}.{k}", **x} for k, x in enumerate(c["levels"], start=1)]
    return {
        "schema": schema.SCHEMA_VERSION,
        "chart_id": chart,
        "email_id": e["id"],
        "email_time_utc": _when(e).isoformat(),
        "email_subject": e["subject"],
        "image": name,
        "image_sha256": sha,
        "repeat": not first,
        **c,
        "levels": levels,
        "sender_says": res["sender_says"] if first else "",
        "sender_says_readings": res.get("sender_says_readings", []) if first else [],
        "email_text_excerpt": "" if first else _excerpt(e),
        "presence": res["presence"],
        "provenance": {
            "read_with_email": read["email"],
            "models": read["models"],
            "models_requested": read.get("requested", []),
            "models_recorded_before": read.get("models_recorded", []),
            "claude_code": sorted(
                {k["claude_code"] for k in read.get("calls", []) if k.get("claude_code")}
            ),
            "pipeline": read.get("pipeline", "before 0.2"),
            "config": read.get("config", ""),
            "prompt": read.get("prompt", ""),
            "read_at": read.get("at", ""),
            "second_look": read["second_look"],
            "original_readings": f"reads.jsonl, file {name}, raw",
        },
    }


def _when(e: Json) -> datetime.datetime:
    return datetime.datetime.fromtimestamp(e["date_ms"] / 1000, datetime.timezone.utc)


def _excerpt(e: Json) -> str:
    return " ".join(mailtext.of(e)[: 20 * EXCERPT].split())[:EXCERPT]


def _markdown(row: Json) -> list[str]:
    bars = f" ({clean(row['timeframe'])})" if row["timeframe"] else ""
    out = [f"### {clean(row['symbol']) or 'Chart'}{bars}\n"]
    a, b = row["first_year"], row["last_year"]
    years = a if a == b else f"{a}–{b}" if a and b else f"from {a}" if a else f"to {b}"

    def line(label: str, text: str) -> None:
        if text:  # always after a label, so the text can't start a list, a rule or a heading
            out.append(f"- **{label}:** {text}")

    line("Shows", clean(row["shows"]))
    line("Covers", clean(years))
    line("Direction", _ENDS.get(row["direction"], ""))
    line("Chart date", clean(row["chart_date"]))
    line("Source", clean(row["source"]))
    line("Sender says", clean(row["sender_says"]))
    for label, group in _GROUPS:
        found = [x for x in row["levels"] if x["status"] in group]
        line(label, "; ".join(f"{clean(x['value'])} ({clean(x['what'])})" for x in found))
    for label, key in (
        ("Notes on the chart", "written_notes"),
        ("Indicators", "indicators"),
        ("Unclear", "uncertain"),
        ("Arithmetic", "arithmetic"),
    ):
        line(label, "; ".join(map(clean, row.get(key) or [])))
    if row["repeat"]:
        line("Sent before", "read with an earlier email; this email's own text was not analysed")
        line("This email's text begins", clean(row["email_text_excerpt"]))
    out.append(f"- **Chart ID:** {row['chart_id']}\n")
    return out


def _drop_stale(folder: str, keep: set[str]) -> None:
    """Remove month files from an earlier run that no longer have any charts. Only files that this tool
    wrote: the name and the first line must both match."""
    for f in os.listdir(folder):
        if f in keep or not (m := re.fullmatch(r"(\d{4}-\d{2})\.md", f)):
            continue
        with open(os.path.join(folder, f), encoding="utf-8", errors="replace") as fh:
            ours = fh.readline().rstrip("\n") == f"# Charts received in {m[1]}"
        if ours:
            os.unlink(os.path.join(folder, f))


def build(cfg: Config, run: Json | None = None) -> Json:
    """Write everything again from the saved records. Returns the run summary, also in run.json."""
    s = workspace.state(cfg)
    folder = cfg.path("results")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    months: dict[str, list[str]] = collections.defaultdict(list)
    rows: list[Json] = []
    for e in reversed(s.emails):
        part: list[str] = []
        seen: set[str] = set()
        for im in e["images"]:
            name = s.origin(im["file"])
            if name in seen or name not in s.reads:
                continue
            seen.add(name)
            for n, c in enumerate(s.reads[name]["result"]["charts"], start=1):
                rows.append(_export(e, name, s.reads[name], n, c))
                part += _markdown(rows[-1])
        if part:
            when = _when(e)
            title = f"## {when:%Y-%m-%d %H:%M} UTC: {clean(e['subject']) or '(no subject)'}\n"
            months[when.strftime("%Y-%m")] += [title, *part]

    files = {
        f"{m}.md": f"# Charts received in {m}\n\n" + "\n".join(p) + "\n" for m, p in months.items()
    }
    files["charts.jsonl"] = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    summary = _summary(cfg, s, rows, run or {})
    files["SUMMARY.md"] = _summary_page(summary, sorted(months, reverse=True), rows)
    for f, text in files.items():
        store.write(os.path.join(folder, f), text)
    _drop_stale(folder, set(files))
    summary["files"] = {
        f: hashlib.sha256(t.encode("utf-8", "replace")).hexdigest()
        for f, t in sorted(files.items())
    }
    # Last, so its checksums match only when every other file is in place.
    store.write(os.path.join(folder, "run.json"), json.dumps(summary, indent=1) + "\n")
    return summary


def _summary(cfg: Config, s: workspace.State, rows: list[Json], run: Json) -> Json:
    once = {x["id"]: x["status"] for r in rows for x in r["levels"]}
    status = collections.Counter(once.values())
    images = s.counts()
    return {
        "schema": schema.SCHEMA_VERSION,
        "email_charts": __version__,
        "written_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "config": cfg.identity,
        "models": {
            "sort": cfg.sort_model,
            "read": [m for m in (cfg.read_model, cfg.second_model) if m],
        },
        "run": run,
        "emails": len(s.emails),
        "emails_too_malformed_to_read": sum(bool(e.get("unparsed")) for e in s.emails),
        "images": {"total": sum(images.values()), **images},
        "unfinished": sum(n for k, n in images.items() if k in workspace.OPEN),
        "unfinished_after_a_problem": sum(images[k] for k in workspace.TROUBLE),
        "linked_images_not_downloaded": sum(e.get("linked_images", 0) for e in s.emails),
        "chart_entries": len(rows),
        "charts": len({r["chart_id"] for r in rows}),
        "numbers": {k: status[k] for k in schema.STATUSES},
        "second_looks_failed": sum(r["second_look"].startswith("failed") for r in s.reads.values()),
    }


def unfinished(d: Json) -> str:
    """How many images are not done, and whether that is because of a problem or only not their turn yet."""
    bad, n = d["unfinished_after_a_problem"], d["unfinished"]
    return f"{n} ({bad} after a problem, {n - bad} not started yet)" if n else "0"


def _summary_page(d: Json, months: list[str], rows: list[Json]) -> str:
    symbols = collections.Counter(r["symbol"] for r in rows)
    total, sure = sum(d["numbers"].values()), sum(d["numbers"][k] for k in schema.CONFIRMED)

    def listed(counts: dict[str, Any]) -> list[str]:
        return [f"- {k[0].upper()}{k[1:]}: {v}" for k, v in counts.items() if v]

    return "\n".join(
        [
            "# Charts from email\n",
            f"- Emails: {d['emails']}",
            f"- Different charts: {d['charts']}",
            f"- Numbers on them: {total}, of which confirmed: {sure}",
            f"- Images still to finish: {unfinished(d)}",
            f"- Emails too malformed to read: {d['emails_too_malformed_to_read']}",
            f"- Images on the web or written into the HTML, not read: {d['linked_images_not_downloaded']}",
            "\n## Every image\n",
            *listed(d["images"]),
            "\n## Every number\n",
            *listed(d["numbers"]),
            "\n## By month\n",
            *(f"- [{m}]({m}.md)" for m in months),
            "\n## Most common\n",
            *(f"- {clean(k) or '(unnamed)'}: {n}" for k, n in symbols.most_common(20)),
            "",
        ]
    )
