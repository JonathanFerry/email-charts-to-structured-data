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
HALF = "chart, read, second look still to be done"
NO_CHART = "read, no chart in it"
NOT_CHART = "sorted as not a chart"
REPEAT = "repeat of another image"
EXCLUDED = "too small or too large to be a chart"
UNSUPPORTED = "format not supported"
UNREADABLE = "damaged"
STATES = (
    *(CHART, NO_CHART, NOT_CHART, REPEAT, EXCLUDED, UNSUPPORTED, UNREADABLE),
    *(PENDING, WAITING, FAILED, UNAVAILABLE, HALF),
)
OPEN = frozenset({PENDING, WAITING, FAILED, UNAVAILABLE, HALF})  # work for a later run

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


def _read_ok(r: Json) -> bool:
    """Everything the results need. Rows from before 0.2 have less in them; `upgrade` fills that in."""
    current = bool(r.get("schema"))
    res = r["result"]
    if not (_named(r) and isinstance(r["email"], str) and isinstance(res["charts"], list)):
        return False
    if current and not (
        type(res["is_chart"]) is bool
        and isinstance(res["sender_says"], str)
        and isinstance(res["presence"], dict)
        and isinstance(r["models"], list)
        and isinstance(r["second_look"], str)
    ):
        return False
    return _charts_ok(res["charts"], current)


def _charts_ok(charts: list[Json], current: bool) -> bool:
    for c in charts:
        if current and not all(isinstance(c[k], str) for k in schema.METADATA):
            return False
        for x in c["levels"] if current else c.get("levels", []):
            if not isinstance(x["value"], str) or not isinstance(x.get("what", ""), str):
                return False
            if current and (x["status"] not in schema.STATUSES or not x["evidence"]):
                return False
    return True


def _partial_ok(r: Json) -> bool:
    if "answer" in r:  # one model's second look
        named = _named(r) and all(isinstance(r[k], str) for k in ("asked", "prompt", "email"))
        return named and isinstance(r["answer"], dict) and isinstance(r["call"], dict)
    got = r["reading"]
    return (
        _named(r)
        and all(isinstance(r[k], str) for k in ("asked", "model", "prompt", "email"))
        and isinstance(r["call"], dict)
        and type(got["is_chart"]) is bool
        and isinstance(got["sender_says"], str)
        and all(isinstance(c[k], str) for c in got["charts"] for k in schema.METADATA)
        and all(
            isinstance(x["value"], str) and isinstance(x["what"], str)
            for c in got["charts"]
            for x in c["levels"]
        )
    )


def _check_ok(r: Json) -> bool:
    counts = (
        ("same", "all", "confirmed_same", "confirmed_all") if r.get("schema") else ("same", "all")
    )
    return _named(r) and all(type(r[k]) is int for k in counts)


CHECKS: dict[str, store.Check] = {
    "emails.jsonl": _email_ok,
    "sorted.jsonl": lambda r: _named(r) and r["label"] in _LABELS,
    "reads.jsonl": _read_ok,
    "partial.jsonl": _partial_ok,
    "problems.jsonl": lambda r: _named(r) and isinstance(r["stage"], str),
    "checks.jsonl": _check_ok,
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
    ours = os.path.exists(cfg.path("emails.jsonl")) or not os.path.exists(cfg.path(".gitignore"))
    if os.name == "posix" and ours and os.stat(cfg.workspace).st_mode & 0o077:
        os.chmod(cfg.workspace, 0o700)  # made by a version before 0.2, or by hand
    if not os.path.exists(cfg.path(".gitignore")):  # in case the folder is inside a repository
        store.write(cfg.path(".gitignore"), "*\n")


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

    @property
    def done(self) -> set[str]:
        """Images with nothing left to do: read, and the second look didn't fail."""
        return {f for f, r in self.reads.items() if not r["second_look"].startswith("failed")}

    def origin(self, name: str) -> str:
        """The image this one repeats, or itself. A repeat can point to another repeat."""
        seen = {name}
        while (nxt := self.sorted.get(name, {}).get("of", name)) not in seen:
            seen.add(nxt)
            name = nxt
        return name

    def _lost(self, name: str) -> bool:
        """Is this a repeat of an image that turned out to be unusable?"""
        label = self.sorted.get(self.origin(name), {}).get("label", "")
        return label in ("repeat", "unavailable", "unreadable", "unsupported", "excluded")

    def of(self, name: str) -> str:
        """The state of one image."""
        if name in self.reads:
            if name not in self.done:
                return HALF
            return CHART if self.reads[name]["result"]["is_chart"] else NO_CHART
        label = self.sorted.get(name, {}).get("label", "")
        if label == "repeat" and self._lost(name):
            return FAILED if self.problems[name] else PENDING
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
        labels = {f: self.sorted.get(f, {}).get("label", "") for f in self.first}
        return [f for f, k in labels.items() if k in again or (k == "repeat" and self._lost(f))]

    def unread(self) -> list[str]:
        """Newest first, but images that failed before go last, so they can't block the rest."""
        done = self.done
        todo = [
            f
            for f, r in self.sorted.items()
            if r["label"] in ("chart", "unsure") and f in self.first and f not in done
        ]
        return sorted(todo, key=lambda f: (self.problems[f], -self.first[f]["date_ms"], f))


def state(cfg: Config) -> State:
    identity(cfg)  # refuses a workspace from a newer version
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
    unsorted, done = set(s.unsorted()), s.done
    for r in rows(cfg, "problems.jsonl"):  # a problem counts until that stage succeeds
        if r["file"] in unsorted if r["stage"] == "sort" else r["file"] not in done:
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
        raise WorkspaceError(
            f"workspace.json is damaged ({type(e).__name__}); `email-charts repair` sets it aside"
        ) from e
    if not isinstance(got, dict) or not isinstance(got.get("schema"), int):
        raise WorkspaceError("workspace.json is damaged; `email-charts repair` sets it aside")
    if got["schema"] > schema.SCHEMA_VERSION:
        raise WorkspaceError("this workspace was made by a newer version of email-charts")
    if not all(isinstance(got.get(k), str) and got[k] for k in ("account", "salt")):
        raise WorkspaceError("workspace.json is damaged; `email-charts repair` sets it aside")
    return got


def repair_identity(cfg: Config) -> bool:
    """Set a damaged workspace.json aside. The next fetch checks the account against the saved emails."""
    try:
        identity(cfg)
        return False
    except WorkspaceError as e:
        if "newer version" in str(e):
            raise
    os.replace(cfg.path("workspace.json"), cfg.path("workspace.json.recovered"))
    return True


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
