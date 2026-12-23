"""What is in the workspace folder: its files, whose it is, and the state every image is in."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
from collections import Counter
from dataclasses import dataclass, field

from . import merge, schema, store
from .config import Config
from .errors import WorkspaceError
from .schema import Json

# Image states. Each image is in exactly one, so the counts in the report always add up.
PENDING = "waiting to be sorted"
UNAVAILABLE = "file missing or locked, will be tried again"
WAITING = "waiting to be read"
FAILED = "failed, will be tried again"
CHART = "chart, read"
NO_CHART = "read, no chart in it"
NOT_CHART = "sorted as not a chart"
REPEAT = "repeat of another image"
EXCLUDED = "too small or too large to be a chart"
UNSUPPORTED = "format not supported"
UNREADABLE = "damaged"
STATES = (
    *(CHART, NO_CHART, NOT_CHART, REPEAT, EXCLUDED, UNSUPPORTED, UNREADABLE),
    *(PENDING, WAITING, FAILED, UNAVAILABLE),
)
OPEN = frozenset({PENDING, WAITING, FAILED, UNAVAILABLE})  # work for a later run

_FINAL = {
    "not_chart": NOT_CHART,
    "repeat": REPEAT,
    "excluded": EXCLUDED,
    "unsupported": UNSUPPORTED,
    "unreadable": UNREADABLE,
}
_LABELS = {*_FINAL, "chart", "unsure", "unavailable", "skipped"}
_NAME = re.compile(r"[0-9a-f]{64}\.[a-z0-9]+")


def _named(row: Json, key: str = "file") -> bool:
    """Image names are the content hash. Anything else could point outside the workspace."""
    return bool(_NAME.fullmatch(row[key]))


def _email_ok(r: Json) -> bool:
    return (
        isinstance(r["id"], str)
        and type(r["date_ms"]) is int
        and all(isinstance(r[k], str) for k in ("from", "subject", "text", "html"))
        and all(_named(im) for im in r["images"])
    )


CHECKS: dict[str, store.Check] = {
    "emails.jsonl": _email_ok,
    "sorted.jsonl": lambda r: _named(r) and r["label"] in _LABELS,
    "reads.jsonl": lambda r: _named(r) and isinstance(r["result"]["charts"], list),
    "partial.jsonl": lambda r: _named(r) and isinstance(r["reading"]["charts"], list),
    "problems.jsonl": lambda r: _named(r) and isinstance(r["stage"], str),
    "checks.jsonl": lambda r: _named(r) and type(r["same"]) is int and type(r["all"]) is int,
    "runs.jsonl": lambda r: isinstance(r["command"], str),
}


def rows(cfg: Config, name: str) -> list[Json]:
    return store.load(cfg.path(name), CHECKS[name])


def add(cfg: Config, name: str, row: Json) -> None:
    store.append(cfg.path(name), {"schema": schema.SCHEMA_VERSION, **row})


def prepare(cfg: Config) -> None:
    """Create the folders, closed to other accounts: they hold your emails."""
    os.makedirs(cfg.workspace, mode=0o700, exist_ok=True)
    os.makedirs(cfg.path("images"), mode=0o700, exist_ok=True)


# --- Records from versions before 0.2 -------------------------------------------------------------
def upgrade(row: Json) -> Json:
    """An old reading in the current shape, in memory only: the file is never rewritten.

    The old rules could confirm a number too easily and did not record why, so what they confirmed
    becomes "legacy", never one of the current confirmed statuses.
    """
    if row.get("schema"):
        return row
    row = copy.deepcopy(row)
    result = row["result"]
    result.setdefault("is_chart", bool(result["charts"]))
    result.setdefault("sender_says", "")
    result["presence"] = {"status": schema.LEGACY, "readings": []}
    for c in result["charts"]:
        for k in schema.METADATA:
            c.setdefault(k, "")
        for k in ("written_notes", "indicators", "uncertain", "levels"):
            c.setdefault(k, [])
        c["metadata"] = {k: {"status": schema.LEGACY, "readings": []} for k in schema.METADATA}
        c["levels"] = [
            merge.observation(
                {"value": x["value"], "what": x.get("what", "")},
                schema.LEGACY if x.get("sure", False) else schema.UNCONFIRMED,
                why="recorded by a version before 0.2",
            )
            for x in c["levels"]
        ]
    row.update(schema=1, models=[row["model"]] if row.get("model") else [], second_look="legacy")
    return row


# --- State ----------------------------------------------------------------------------------------
@dataclass
class State:
    emails: list[Json]
    sorted: dict[str, Json]
    reads: dict[str, Json]
    problems: Counter[str]
    first: dict[str, Json] = field(default_factory=dict)  # image -> the first email it came in

    def of(self, name: str) -> str:
        """The state of one image."""
        if name in self.reads:
            return CHART if self.reads[name]["result"]["is_chart"] else NO_CHART
        label = self.sorted.get(name, {}).get("label", "")
        if label in _FINAL:
            return _FINAL[label]
        if self.problems[name]:
            return FAILED
        if label == "unavailable":
            return UNAVAILABLE
        return WAITING if label in ("chart", "unsure") else PENDING

    def counts(self) -> dict[str, int]:
        got = Counter(self.of(f) for f in self.first)
        return {s: got[s] for s in STATES}

    def unsorted(self) -> list[str]:
        """Images without a lasting label. The old "skipped" is looked at again: its rule was wrong."""
        again = ("unavailable", "skipped", "")
        return [f for f in self.first if self.sorted.get(f, {}).get("label", "") in again]

    def unread(self) -> list[str]:
        """Newest first, but images that failed before go last, so they can't block the rest."""
        todo = [
            f
            for f, r in self.sorted.items()
            if r["label"] in ("chart", "unsure") and f in self.first and f not in self.reads
        ]
        return sorted(todo, key=lambda f: (self.problems[f], -self.first[f]["date_ms"], f))


def state(cfg: Config) -> State:
    emails = list({e["id"]: e for e in rows(cfg, "emails.jsonl")}.values())
    s = State(
        emails=sorted(emails, key=lambda e: (e["date_ms"], e["id"])),
        sorted={r["file"]: r for r in rows(cfg, "sorted.jsonl")},
        reads={r["file"]: upgrade(r) for r in rows(cfg, "reads.jsonl")},
        problems=Counter(),
    )
    for e in s.emails:
        for im in e["images"]:
            s.first.setdefault(im["file"], e)
    unsorted = set(s.unsorted())
    for r in rows(cfg, "problems.jsonl"):  # a problem counts until that stage succeeds
        if r["file"] in unsorted if r["stage"] == "sort" else r["file"] not in s.reads:
            s.problems[r["file"]] += 1
    return s


# --- Whose workspace this is ----------------------------------------------------------------------
def identity(cfg: Config) -> Json:
    try:
        with open(cfg.path("workspace.json"), encoding="utf-8") as fh:
            got = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise WorkspaceError(f"workspace.json cannot be read: {type(e).__name__}") from e
    if not isinstance(got, dict) or not isinstance(got.get("schema"), int):
        raise WorkspaceError("workspace.json is damaged")
    if got["schema"] > schema.SCHEMA_VERSION:
        raise WorkspaceError("this workspace was made by a newer version of email-charts")
    return got


def claim(cfg: Config, address: str) -> str:
    """Tie the workspace to one Gmail account and note the search used. Returns a remark, or "".

    Only a salted code of the address is kept, enough to notice a different account.
    """
    old = identity(cfg)
    salt = old.get("salt") or secrets.token_hex(16)
    code = hashlib.sha256(f"{salt}:{address.strip().lower()}".encode()).hexdigest()
    if old.get("account") not in (None, code):
        raise WorkspaceError(
            "this workspace holds email from a different Gmail account. Use another workspace "
            "folder for this account, or sign in with the first one."
        )
    new = {"schema": schema.SCHEMA_VERSION, "salt": salt, "account": code, "query": cfg.query}
    if new != old:
        store.write(cfg.path("workspace.json"), json.dumps(new, indent=1) + "\n")
    if old.get("query") not in (None, cfg.query):
        return "The senders or start date changed. Emails already saved stay in the results."
    return ""
