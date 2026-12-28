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
from typing import Any

from . import footnotes, merge, numbers, reader, schema, store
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
TROUBLE = frozenset({FAILED, UNAVAILABLE, HALF})  # something went wrong; the next run tries again
OPEN = TROUBLE | {PENDING, WAITING}  # work for a later run

_FINAL = {
    "not_chart": NOT_CHART,
    "repeat": REPEAT,
    "excluded": EXCLUDED,
    "unsupported": UNSUPPORTED,
    "unreadable": UNREADABLE,
}
_LABELS = {*_FINAL, "chart", "unsure", "unavailable", "skipped"}
_NAME = re.compile(r"[0-9a-f]{64}\.[a-z0-9]+")
LAST_DATE = 253_402_300_799_999  # the end of the year 9999, in milliseconds


def _named(row: Json, key: str = "file") -> bool:
    """Image names are the content hash. Anything else could point outside the workspace."""
    return bool(_NAME.fullmatch(row[key]))


# Every check below lists what later steps rely on. A row that fails is reported with its line number, and
# `email-charts repair` can set it aside. A missing field raises KeyError, which counts as a failure.
def _format(r: Json) -> int:
    """The format of a row: 3 is today's. 2 is that of versions leading up to 0.2, some of which did not record
    which model answered. Rows from before 0.2 have no "schema" at all, which is 0 here."""
    if "schema" not in r:
        return 0
    if type(r["schema"]) is int and r["schema"] > schema.SCHEMA_VERSION:
        raise WorkspaceError("this workspace was used by a newer version of email-charts")
    if type(r["schema"]) is not int or r["schema"] not in (2, schema.SCHEMA_VERSION):
        raise ValueError("no such format")
    return int(r["schema"])


def _nameless(r: Json, holder: Json) -> bool:
    """Is this a row of the 0.2 previews that did not record which model was asked and which one answered? In
    today's format that is damage."""
    return _format(r) == 2 and "requested" not in holder


def _texts(r: Json, *keys: str) -> bool:
    return _all_text([r[k] for k in keys])


def _all_text(value: Any) -> bool:
    """Half of a character pair is no text: it can't be written or sent."""
    return isinstance(value, list) and all(
        isinstance(x, str) and x.encode() is not None for x in value
    )


def _count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _email_ok(r: Json) -> bool:
    return (
        _texts(r, "id", "from", "subject", "text", "html")
        and bool(r["id"])
        and type(r["date_ms"]) is int
        and (_format(r) < 3 or 0 <= r["date_ms"] <= LAST_DATE)  # `state` corrects the old ones
        and isinstance(r["images"], list)
        and all(_named(im) and im["sha256"] == im["file"].split(".")[0] for im in r["images"])
        and _count(r.get("linked_images", 0))
        and isinstance(r.get("unparsed", ""), str)
    )


def _sorted_ok(r: Json) -> bool:
    current = _format(r)
    if not _named(r) or r["label"] not in _LABELS or (current and r["label"] == "skipped"):
        return False
    if r["label"] == "repeat" or "of" in r:
        return r["label"] == "repeat" and _named(r, "of") and r["of"] != r["file"]
    if current and r["label"] in schema.LABELS:  # decided by Claude
        asked = () if _nameless(r, r) else ("requested",)  # there, "model" is the one asked for
        return _texts(r, "pixels", "model", *asked)
    return _texts({"pixels": "", "why": "", **r}, "pixels", "why")


_SECOND_LOOK = re.compile(r"(done|not needed)|(not done|not counted|failed): .*", re.S)


def _read_ok(r: Json) -> bool:
    current, res = _format(r), r["result"]
    if not (_named(r) and _texts(r, "email") and isinstance(res["charts"], list)):
        return False
    if not current:  # what `upgrade` needs
        return (
            "second_look" not in r
            and _texts({"model": "", **r}, "model")
            and all(map(_old_chart_ok, res["charts"]))
        )
    complete = (
        type(res["is_chart"]) is bool
        and res["is_chart"] == bool(res["charts"])
        and _texts(res, "sender_says")
        and _all_text(res.get("sender_says_readings", []))
        and res["presence"]["status"] in schema.STATUSES
        and all(type(x) is bool for x in res["presence"]["readings"])
        and _all_text(r["models"])
        and 1 <= len(r["models"]) == len(r["raw"])
        and all(map(_reading_ok, r["raw"]))
        and res["is_chart"] == any(got["is_chart"] for got in r["raw"])
        and isinstance(r["calls"], list)
        and _texts(r, "pipeline", "config", "prompt", "at", "second_look")
        and bool(_SECOND_LOOK.fullmatch(r["second_look"]))
        and all(map(_chart_ok, res["charts"]))
    )
    if not complete or _nameless(r, r):  # `upgrade` takes back what a nameless row confirmed
        return (
            complete
            and all(map(_nameless_call_ok, r["calls"]))
            and [c["model"] for c in r["calls"][: len(r["models"])]] == r["models"]
            and all(_has_evidence(x) for c in res["charts"] for x in c["levels"] if x["sure"])
        )
    return (
        (reader.different(r["models"]) or res["presence"]["status"] not in schema.CONFIRMED)
        and _all_text(r["requested"])
        and len(r["requested"]) == len(r["models"])
        and all(map(_call_ok, r["calls"]))
        and all(_proved(c, reader.different(r["models"])) for c in res["charts"])
        and [(c["requested"], c["model"]) for c in r["calls"][: len(r["models"])]]
        == list(zip(r["requested"], r["models"], strict=True))
        and all(_backed(x, c, r) for c in res["charts"] for x in c["levels"] if x["sure"])
        and (r["second_look"] == "done" or not _uses(res, schema.SECOND_LOOK))
    )


def _call_ok(c: Json) -> bool:
    return _texts({"claude_code": "", **c}, "requested", "model", "claude_code")


def _has_evidence(x: Json) -> bool:
    """Is what a confirmation rested on still there?"""
    last = _steps(x)[-1]
    if x["status"] == schema.CORROBORATED:
        return len(last["readings"]) == 2 and all(last["readings"])
    return bool(last["votes"]) and all(
        _texts(v, "model", "shown", "answer") and type(v["real"]) is bool for v in last["votes"]
    )


def _nameless_call_ok(c: Json) -> bool:
    return "requested" not in c and _texts({"claude_code": "", **c}, "model", "claude_code")


def _backed(x: Json, c: Json, r: Json) -> bool:
    """Does the rest of the row allow this confirmed number? It needs a chart both readings describe, a clear
    picture, and the number in the original readings."""
    raw = [[_pair(lv) for g in got["charts"] for lv in g["levels"]] for got in r["raw"]]
    if x["status"] == schema.CORROBORATED:
        found = all(
            _pair(s) in own for s, own in zip(x["evidence"][-1]["readings"], raw, strict=True)
        )
    elif "enlarged" in x["evidence"][-1]:
        mark = x["evidence"][-1]["enlarged"][0]["raised"]
        found = any(
            what == x["what"] and footnotes.reads(v, mark, x["value"])
            for own in raw
            for v, what in own
        )
    else:
        plain = [[(numbers.unmarked(v), what) for v, what in own] for own in raw]
        found = any(_pair(x) in own for own in plain)
    clear = not r["result"]["unclear"] and not numbers.why_not_a_number(x["value"], x["what"])
    return found and clear and bool(c["match"]["status"] == schema.CORROBORATED)


def _pair(x: Json) -> tuple[str, str]:
    return x["value"], x["what"]


def _uses(result: Json, status: str) -> bool:
    return any(x["status"] == status for c in result["charts"] for x in c["levels"])


def _old_chart_ok(c: Json) -> bool:
    lists = ("written_notes", "indicators", "uncertain")
    return (
        _texts({**dict.fromkeys(schema.METADATA, ""), **c}, *schema.METADATA)
        and all(_all_text(c.get(k, [])) for k in (*lists, "arithmetic"))
        and all(
            _texts({"what": "", **x}, "value", "what") and type(x.get("sure", False)) is bool
            for x in c.get("levels", [])
        )
    )


def _facts_ok(c: Json) -> bool:
    """What a reading and a finished chart have in common."""
    return (
        _texts(c, *schema.METADATA)
        and (not c["chart_date"] or schema.check_date(c["chart_date"]))
        and c["direction"] in schema.DIRECTIONS
        and all(_all_text(c[k]) for k in ("written_notes", "indicators", "uncertain"))
        and isinstance(c["levels"], list)
        and all(_texts(x, "value", "what") and bool(x["value"]) for x in c["levels"])
    )


def _reading_ok(got: Json) -> bool:
    return (
        type(got["is_chart"]) is bool
        and isinstance(got["charts"], list)
        and got["is_chart"] == bool(got["charts"])
        and _texts(got, "sender_says")
        and all(map(_facts_ok, got["charts"]))
    )


def _stated(c: Json) -> list[Json]:
    """Where a chart has a status, apart from its numbers."""
    return [c["metadata"][k] for k in schema.METADATA] + ([c["match"]] if "match" in c else [])


def _chart_ok(c: Json) -> bool:
    """A finished chart, whoever read it."""
    return (
        _facts_ok(c)
        and all(f["status"] in schema.STATUSES for f in _stated(c))
        and _all_text(c.get("arithmetic", []))
        and all(map(_level_ok, c["levels"]))
    )


def _level_ok(x: Json) -> bool:
    """The status must be the last one in the evidence."""
    if not all(
        isinstance(e, dict) and all(isinstance(v, dict) for v in e.get("votes", []))
        for e in x["evidence"]
    ):
        return False
    steps = _steps(x)
    return bool(
        _texts(x, "role")
        and x["status"] in schema.STATUSES
        and steps
        and steps[-1]["status"] == x["status"]
        and x["sure"] is schema.is_confirmed(x)
        and all(_said_ok(e.get("readings", [])) for e in steps)
    )


def _steps(x: Json) -> list[Json]:
    return [e for e in x["evidence"] if "status" in e]


def _proved(c: Json, distinct: bool) -> bool:
    """Does everything confirmed on a chart have its evidence? `distinct`: were the readings by two models
    known to be different?"""
    return (distinct or not any(f["status"] in schema.CONFIRMED for f in _stated(c))) and all(
        _level_proved(x, distinct) for x in c["levels"]
    )


def _level_proved(x: Json, distinct: bool) -> bool:
    steps = _steps(x)
    if x["status"] == schema.CORROBORATED:
        said = steps[-1]["readings"]
        return distinct and len(said) == 2 and all(said) and _same_label(x, *said)
    if x["status"] == schema.SECOND_LOOK and "enlarged" in steps[-1]:
        return distinct and footnotes.proved(x["value"], steps[-1]["enlarged"], steps[-1]["pixels"])
    if x["status"] == schema.SECOND_LOOK:
        votes = steps[-1]["votes"]
        real = [v for v in votes if v["real"] is True]
        yes = [v["model"] for v in real if v["answer"] == "yes" and v["shown"] == x["value"]]
        copies = [v for v in votes if v["real"] is False]
        return (
            distinct
            and len(yes) == len(real)
            and reader.different(yes)
            and all(sum(v["model"] == m for v in copies) >= 2 for m in yes)
            and all(v["answer"] == "no" for v in copies)
        )
    return True


def _same_label(x: Json, a: Json, b: Json) -> bool:
    """Do both readings give this value, on labels that can be the same?"""
    kinds = (numbers.role(s["what"], s["value"]) for s in (a, b))
    return (
        x["value"] in (numbers.unmarked(a["value"]), numbers.unmarked(b["value"]))
        and numbers.same_value(a["value"], b["value"])
        and numbers.same_role(*kinds)
    )


def _said_ok(said: Any) -> bool:
    return isinstance(said, list) and all(s is None or _texts(s, "value", "what") for s in said)


def _partial_ok(r: Json) -> bool:
    call = r["call"]
    if not (_named(r) and _texts(r, "asked", "prompt", "email")):
        return False
    if _nameless(r, call):
        if not _nameless_call_ok(call):
            return False
    elif not _call_ok(call) or call["requested"] != r["asked"]:
        return False
    if "answer" in r:  # one model's second look
        # raises if it can't be used
        (schema.raised if r["email"] == "enlarged labels" else schema.verdicts)(r["answer"], 10**6)
        return True
    return _reading_ok(r["reading"])


def _check_ok(r: Json) -> bool:
    if not _named(r) or not 0 <= r["same"] <= r["all"] or not _count(r["all"]):
        return False
    if not _format(r):
        return _count(r["same"])
    sure, all_sure = r["confirmed_same"], r["confirmed_all"]
    return (
        all(map(_count, (r["same"], sure, all_sure)))
        and r["all"] > 0
        and sure <= all_sure <= r["all"]
        and sure <= r["same"]
    )


def _problem_ok(r: Json) -> bool:
    _format(r)
    return _named(r) and r["stage"] in ("sort", "read") and _texts({"why": "", **r}, "why")


def _run_ok(r: Json) -> bool:
    _format(r)
    return _texts(r, "command") and _count(r.get("exit_code", 0))


CHECKS: dict[str, store.Check] = {
    "emails.jsonl": _email_ok,
    "sorted.jsonl": _sorted_ok,
    "reads.jsonl": _read_ok,
    "partial.jsonl": _partial_ok,
    "problems.jsonl": _problem_ok,
    "checks.jsonl": _check_ok,
    "runs.jsonl": _run_ok,
}


def rows(cfg: Config, name: str) -> list[Json]:
    return store.load(cfg.path(name), CHECKS[name])


def add(cfg: Config, name: str, row: Json) -> None:
    """Save a row, but never one that the next run would call damaged."""
    text = json.dumps({"schema": schema.SCHEMA_VERSION, **row}, ensure_ascii=False)
    row = json.loads(text.encode("utf-8", "replace"))  # exactly what will be read back
    if not store.passes(CHECKS[name], row):
        raise ValueError(f"a row for {name} is not in the expected form")
    store.append(cfg.path(name), row)


def prepare(cfg: Config) -> None:
    """Create the folders, closed to other accounts: they hold your emails."""
    os.makedirs(cfg.workspace, mode=0o700, exist_ok=True)
    os.makedirs(cfg.path("images"), mode=0o700, exist_ok=True)
    ours = os.path.exists(cfg.path("emails.jsonl")) or not os.path.exists(cfg.path(".gitignore"))
    if os.name == "posix" and ours and os.stat(cfg.workspace).st_mode & 0o077:
        os.chmod(cfg.workspace, 0o700)  # made by a version before 0.2, or by hand
    if not os.path.exists(cfg.path(".gitignore")):  # in case the folder is inside a repository
        store.write(cfg.path(".gitignore"), "*\n")


# --- Records from earlier versions ----------------------------------------------------------------
def upgrade(row: Json) -> Json:
    """An old reading in the current shape, in memory only: the file is never rewritten.

    The old rules could confirm a number too easily and did not record why, so what they confirmed
    becomes "legacy", never one of the current confirmed statuses.
    """
    if _format(row):
        return _without_names(row) if _nameless(row, row) else row
    known = ("file", "email", "model", "raw", "result")  # nothing else in an old row was checked
    row = copy.deepcopy({k: v for k, v in row.items() if k in known})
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


def _without_names(row: Json) -> Json:
    """A finished reading of a 0.2 preview, in memory only. Which model gave each answer was not recorded, only
    which one the session began with, so nothing shows that two different ones agreed. The names stay blank,
    and what was confirmed becomes "legacy"."""
    row = copy.deepcopy(row)
    row["models_recorded"] = row["models"]
    row["requested"] = row["models"] = [""] * len(row["raw"])
    row["calls"] = [_nameless_call(c, "") for c in row["calls"]]
    found = [f for c in row["result"]["charts"] for f in _stated(c)]
    for f in (row["result"]["presence"], *found):
        if f["status"] in schema.CONFIRMED:
            f["status"] = schema.LEGACY
    for c in row["result"]["charts"]:
        c.pop("cross_checked", None)
        for v in (v for x in c["levels"] for e in x["evidence"] for v in e.get("votes", [])):
            v.update(asked=v["model"], model="")  # it held the name that was asked for
    for x in (x for c in row["result"]["charts"] for x in c["levels"] if x["sure"]):
        why = "confirmed by a preview of 0.2 that did not record which model answered"
        merge.set_status(x, schema.LEGACY, why=why)
    return row


def by_weaker_rules(read: Json) -> bool:
    """Was this reading, after `upgrade`, made by an earlier version, or without the name of a model that
    answered? Then what it confirms can't be compared."""
    return read["second_look"] == "legacy" or not all(read["models"])


def _nameless_call(call: Json, asked: str) -> Json:
    return {**call, "requested": asked, "model": "", "recorded_model": call["model"]}


def upgrade_part(row: Json) -> Json:
    """A saved single answer. Without the name of the model that gave it, it is used and not asked for again, but
    it can't confirm anything."""
    if not _nameless(row, row["call"]):
        return row
    return {**row, "call": _nameless_call(row["call"], row["asked"])}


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
        origin = self.origin(name)
        label = self.sorted.get(origin, {}).get("label", "")  # "": its record is gone
        lost = ("", "repeat", "unavailable", "unreadable", "unsupported", "excluded")
        return label in lost and origin not in self.reads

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
    for e in emails:
        e["date_ms"] = min(max(e["date_ms"], 0), LAST_DATE)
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
