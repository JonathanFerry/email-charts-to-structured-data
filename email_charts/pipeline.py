"""The steps between fetching and reporting: sort, read, reconcile, and re-check a sample."""

from __future__ import annotations

import datetime
import hashlib
import random
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, TypeVar

from . import (
    __version__,
    crosscheck,
    footnotes,
    images,
    ladder,
    mailtext,
    merge,
    numbers,
    reader,
    schema,
    workspace,
)
from .config import Config
from .errors import ReaderError, ServiceError, StopRun
from .reader import Ask
from .schema import Json, is_confirmed

T = TypeVar("T")
SHEET = 20
TRIES = 3
BACKOFF = 2.0  # seconds before the second try; four times longer before the third
IN_A_ROW = 5  # this many failed items in a row means the service is in trouble


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


class Runner:
    """Runs requests in parallel, retries passing failures, and stops everything when it should."""

    def __init__(self, parallel: int) -> None:
        self.parallel = parallel
        self.stopping = threading.Event()
        self.why: StopRun | None = None

    def call(self, request: Callable[[], T]) -> T:
        """Try up to three times, waiting longer each time, with some randomness."""
        for n in range(1, TRIES + 1):
            try:
                return request()
            except ReaderError:
                wait = BACKOFF * 4 ** (n - 1) * random.uniform(0.5, 1.5)
                if n == TRIES or self.stopping.is_set() or self.stopping.wait(wait):
                    raise
        raise AssertionError("unreachable")  # pragma: no cover

    def each(
        self,
        work: Callable[[T], None],
        items: Iterable[T],
        suspect: Callable[[T], bool] = lambda _: False,
    ) -> Iterator[tuple[T, str]]:
        """Do the work for every item; yield each item with its problem, or "".

        Items that failed in earlier runs (`suspect`) say nothing about the service if they fail again.
        `work` saves its own result, so whatever was finished or under way when a run stops is kept.
        """

        def guarded(item: T) -> None:
            if self.why:  # another worker just found that nothing will work: send nothing more
                raise self.why
            try:
                work(item)
            except StopRun as e:
                self.why = e
                self.stopping.set()
                raise

        in_a_row = 0
        with ThreadPoolExecutor(self.parallel) as pool:
            jobs = {pool.submit(guarded, i): i for i in items}
            try:
                for job in as_completed(jobs):
                    try:
                        job.result()
                        in_a_row = 0
                        yield jobs[job], ""
                    except (ReaderError, images.ImageProblem) as e:
                        in_a_row += isinstance(e, ReaderError) and not suspect(jobs[job])
                        yield jobs[job], str(e)
                        if in_a_row >= IN_A_ROW:
                            raise ServiceError(
                                f"{in_a_row} requests in a row failed, the last one because: {e}"
                            ) from None
            except BaseException:
                self.stopping.set()
                for job in jobs:
                    job.cancel()
                raise


def _by(model: str, facts: Json) -> Json:
    """Facts about a call, with the model that was asked for and the one that answered ("" if unknown)."""
    return {**facts, "requested": model, "model": str(facts.get("model") or "")}


def _open(cfg: Config, name: str) -> Any:
    return images.open_rgb(cfg.path("images", name), name.split(".")[0])


def _problem(cfg: Config, name: str, stage: str, why: str) -> None:
    workspace.add(cfg, "problems.jsonl", {"file": name, "stage": stage, "why": why, "at": _now()})


# --- Sort -----------------------------------------------------------------------------------------
@dataclass
class Batchable:
    label: str  # "" = has to be sorted by Claude
    file: str
    pixels: str = ""
    of: str = ""
    why: str = ""


def triage(cfg: Config, s: workspace.State) -> Iterator[Batchable]:
    """What can be decided about new images without AI."""
    known = {
        r["pixels"]: r["file"]
        for r in s.sorted.values()
        if r.get("pixels") and r["file"] in s.first
    }
    for name in s.unsorted():
        try:
            im = _open(cfg, name)
        except images.ImageProblem as e:
            yield Batchable(e.label, name, why=str(e))
            continue
        if images.too_small(im.size):
            yield Batchable("excluded", name, why="too small to be a chart")
            continue
        pixels = images.fingerprint(im)
        if pixels in known:
            yield Batchable("repeat", name, of=known[pixels])
            continue
        known[pixels] = name
        yield Batchable("", name, pixels)


def sort(cfg: Config, ask: Ask | None = None) -> int:
    """Give every new image a label. Returns how many images still have none because of a failure."""
    ask = ask or reader.ask
    s = workspace.state(cfg)
    queue: list[Batchable] = []
    failed = 0
    for t in triage(cfg, s):
        if not t.label:
            queue.append(t)
            continue
        if t.label == "unavailable":
            failed += 1
            print(
                f"  image {t.file[:12]} can't be used now: {t.why}. The next fetch tries to get it again"
            )
        extra = {"of": t.of} if t.of else {"why": t.why}
        if s.sorted.get(t.file, {}).get("label") != "unavailable" or t.label != "unavailable":
            workspace.add(cfg, "sorted.jsonl", {"file": t.file, "label": t.label, **extra})
    run = Runner(cfg.parallel)

    def one(batch: list[Batchable]) -> None:
        sheet = images.b64png(images.sheet([_open(cfg, t.file) for t in batch]))
        labels, facts = run.call(lambda: reader.sort_sheet(cfg.sort_model, sheet, len(batch), ask))
        who = _by(cfg.sort_model, facts)
        by = {k: who[k] for k in ("requested", "model")}
        for t, label in zip(batch, labels, strict=True):
            row = {"file": t.file, "label": label, "pixels": t.pixels, **by}
            workspace.add(cfg, "sorted.jsonl", row)

    # One picture can make a whole sheet fail. So what failed before goes on smaller sheets, then alone.
    sheets = []
    for size, tried in ((SHEET, 0), (5, 1), (1, 2)):
        part = [t for t in queue if min(2, s.problems[t.file]) == tried]
        sheets += [part[i : i + size] for i in range(0, len(part), size)]
    for batch, why in run.each(one, sheets, lambda b: s.problems[b[0].file] > 1):
        if why:
            failed += len(batch)
            print(f"  a sheet of {len(batch)} images failed and will be tried again: {why}")
            for t in batch:
                _problem(cfg, t.file, "sort", why)
    return failed


# --- Read -----------------------------------------------------------------------------------------
def too_blurry(result: Json) -> bool:
    """Do the readings clash on a third or more of a picture's numbers, and on at least three?

    Then the ones they agree on are often wrong too. The share is of the numbers both readings give, equal or
    not. It is judged before any arithmetic, which could hide a clash by filling in the digits.
    """
    counts = [_compared(c) for c in result["charts"]]
    clash, equal = sum(c for c, _ in counts), sum(e for _, e in counts)
    return clash >= 3 and 3 * clash >= clash + equal


def _compared(chart: Json) -> tuple[int, int]:
    """On how many labels of one chart do the readings clash, and on how many are they equal?

    They clash where both show a digit and it differs, and where each has a number that the other one
    lacks, at the same place between the numbers both have: two of those are one clash, not two. A number
    only one reading lists is an omission, and a digit one of them could not read is no clash.
    """
    clash = equal = 0
    lone: tuple[list[float], list[float]] = ([], [])
    both: list[float] = []
    for x in chart["levels"]:
        said = x["evidence"][0].get("readings") or []
        given = [r for r in said if r and numbers.is_printed(r["value"], r["what"])]
        sizes = [s for r in given if (s := _size(r["value"])) is not None]
        if len(said) != 2 or not sizes:
            continue
        if None in said:
            lone[int(said[0] is None)].append(sizes[0])
            continue
        both.append(sizes[0])
        if x["evidence"][0].get("about") == "digits":
            a, b = (numbers.plain(r["value"]) for r in said)
            clash += any(p != q and "?" not in (p, q) for p, q in zip(a, b, strict=False))
        else:
            equal += 1
    place = [Counter(sum(b < v for b in both) for v in side) for side in lone]
    return clash + (place[0] & place[1]).total(), equal


def _size(value: str) -> float | None:
    """The price in a label, for its place among the others; hidden digits count as 5."""
    found = numbers.numbers(value.replace("?", "5"))
    return float(found[-1]) if found else None


def combine(one: Json, two: Json | None = None, distinct: bool = True) -> Json:
    """Reconcile the readings of one picture. No AI is involved, so the same readings always give the
    same result."""
    result = merge.readings(one, two, distinct) if two else merge.single(one)
    result["unclear"] = too_blurry(result)
    for c in result["charts"]:
        if result["unclear"]:
            for x in c["levels"]:
                if is_confirmed(x):
                    merge.set_status(x, schema.UNCONFIRMED, why="the picture is too unclear")
            c["uncertain"].insert(
                0,
                "picture too unclear: the two readings disagree on many numbers, so none is confirmed",
            )
        c["arithmetic"] = [] if result["unclear"] else ladder.apply(c["levels"])
    return result


@dataclass
class Reading:
    """Everything known about one picture after reading it, and what went wrong after both readings."""

    row: Json
    stop: StopRun | ReaderError | None = None


def _read(
    cfg: Config, run: Runner, name: str, e: Json, ask: Ask, saved: dict[Any, Json] | None
) -> Reading:
    views = [images.b64png(x) for x in images.views(_open(cfg, name))]
    subject, text = (e["subject"], mailtext.of(e)) if cfg.send_email_text else ("", "")

    def ask_one(model: str) -> Json:
        if saved and (old := saved.get(_key(cfg, name, model, e["id"]))):
            return old
        got, facts = run.call(lambda: reader.read_chart(model, views, subject, text, ask))
        part = {"asked": model, "reading": got, "call": _by(model, facts)}
        if saved is not None:  # on disk at once: whatever happens next, it is not paid for twice
            key = _key(cfg, name, model, e["id"])
            saved[key] = part
            row = {"file": name, "prompt": key[2], "email": key[3], **part}
            workspace.add(cfg, "partial.jsonl", row)
        return part

    def look(model: str, imgs: list[str], prompt: str, schema_: Json, timeout: int = 0) -> Any:
        """One model's second look: retried by itself and saved, like a reading."""
        kind, check = (
            ("enlarged labels", schema.raised)
            if schema_ is footnotes.ANSWERS
            else ("second look", schema.verdicts)
        )
        # What is shown depends on the readings too, so it is part of the key.
        shown = hashlib.sha256("|".join([prompt, *imgs]).encode()).hexdigest()[:16]
        key = (name, model, shown, kind)
        if saved and (old := saved.get(key)) and old["call"]["model"]:  # a nameless one can't count
            return old["answer"], old["call"]

        def request() -> tuple[Json, Json]:
            got, facts = ask(model, imgs, prompt, schema_)
            check(got, crosscheck.asked(prompt))  # raises if it is not usable at all
            return got, _by(model, facts)

        got, facts = run.call(request)
        if saved is not None:
            saved[key] = kept = {"answer": got, "call": facts}
            row = {"file": name, "asked": model, "prompt": key[2], "email": key[3], **kept}
            workspace.add(cfg, "partial.jsonl", row)
        return got, facts

    parts = [ask_one(cfg.read_model)]
    if cfg.second_model:
        parts.append(ask_one(cfg.second_model))  # never shown the first answer
    # Two names can lead to one model, so only the model named on each answer counts.
    models = [p["call"]["model"] for p in parts]
    distinct = reader.different(models)
    result = combine(parts[0]["reading"], parts[1]["reading"] if len(parts) > 1 else None, distinct)
    calls, second_look = [p["call"] for p in parts], "not needed"
    stop: StopRun | ReaderError | None = None
    if result["unclear"]:
        second_look = "not done: picture too unclear"
    elif not distinct:
        second_look = "not done: the readings are not known to come from two different models"
    else:
        try:
            asked = (cfg.read_model, cfg.second_model)
            enlarged = footnotes.settle(result, _open(cfg, name), asked, look)
            calls += enlarged
            more = crosscheck.settle(result, asked, views, look)
            calls += more
            if enlarged:
                second_look = "done"
            if more:
                known = len(more) == 1 or reader.different([c.get("model") for c in more])
                second_look = "done" if known else crosscheck.SAME_MODEL
        except (ReaderError, StopRun) as err:  # both readings count; only this step is repeated
            second_look, stop = f"failed: {err}", err
    row = {
        "file": name,
        "email": e["id"],
        "requested": [p["asked"] for p in parts],
        "models": models,
        "pipeline": __version__,
        "config": cfg.identity,
        "prompt": reader.PROMPT_ID,
        "at": _now(),
        "result": result,
        "second_look": second_look,
        "raw": [p["reading"] for p in parts],
        "calls": calls,
    }
    return Reading(row, stop)


def _key(cfg: Config, name: str, model: str, email: str) -> tuple[str, str, str, str]:
    """What a saved first reading depends on: another email's text could change it."""
    return name, model, reader.PROMPT_ID, email if cfg.send_email_text else ""


def _saved_parts(cfg: Config) -> dict[Any, Json]:
    return {
        (r["file"], r["asked"], r["prompt"], r["email"]): workspace.upgrade_part(r)
        for r in workspace.rows(cfg, "partial.jsonl")
    }


def read(cfg: Config, limit: int | None = None, ask: Ask | None = None) -> tuple[int, int]:
    """Read waiting images, at most `limit`. Returns how many were read and how many failed."""
    ask = ask or reader.ask
    s = workspace.state(cfg)
    waiting = s.unread()
    if not cfg.second_model and any(f in s.reads for f in waiting):
        print(
            "  some charts still wait for a second look; that takes a second_model in config.toml"
        )
        waiting = [f for f in waiting if f not in s.reads]  # one reading must not replace two
    todo = waiting[: cfg.max_reads if limit is None else limit]
    if left := len(waiting) - len(todo):
        print(f"  {left} more images wait to be read: this run reads at most {len(todo)}")
    saved, run = _saved_parts(cfg), Runner(cfg.parallel)

    def one(name: str) -> None:
        got = _read(cfg, run, name, s.first[name], ask, saved)
        workspace.add(cfg, "reads.jsonl", got.row)
        if got.stop:
            raise got.stop

    ok = failed = 0
    for name, why in run.each(one, todo, lambda f: s.problems[f] > 1):
        ok, failed = ok + (not why), failed + bool(why)
        if why:
            print(f"  image {name[:12]} failed and will be tried again: {why}")
            _problem(cfg, name, "read", why)
    return ok, failed


# --- Agreement between two runs --------------------------------------------------------------------
@dataclass
class Agreement:
    """How many facts two results share. This is repeatability: both can be wrong in the same way."""

    same: int = 0
    all: int = 0
    confirmed_same: int = 0  # numbers confirmed in either result, and confirmed the same in both
    confirmed_all: int = 0
    differences: list[str] = field(default_factory=list)

    def add(self, other: Agreement) -> None:
        self.same += other.same
        self.all += other.all
        self.confirmed_same += other.confirmed_same
        self.confirmed_all += other.confirmed_all
        self.differences += other.differences

    def __str__(self) -> str:
        def share(a: int, b: int) -> str:
            return f"{a} of {b} ({100 * a / b:.1f}%)" if b else "none"

        return (
            f"facts that agree: {share(self.same, self.all)}; "
            f"confirmed numbers that agree: {share(self.confirmed_same, self.confirmed_all)}"
        )


_FIELDS = (
    *("symbol", "timeframe", "chart_date", "source", "shows"),
    *("first_year", "last_year", "direction"),
)


def _facts(c: Json) -> tuple[Counter[Any], Counter[Any]]:
    """A chart's fields and numbers, counted, each number with the kind of label it is on."""

    def number(x: Json) -> tuple[str, str, str]:
        role = numbers.role(x["what"], x["value"])
        kind = "worked out" if x["status"] == schema.INFERRED else "number"
        return kind, numbers.plain(x["value"]), "tag" if role == "line" else role

    values = {
        k: (numbers.timeframe(c[k]) if k == "timeframe" else str(c[k]).strip().lower())
        for k in _FIELDS
    }
    fields = Counter((k, v) for k, v in values.items() if v)
    fields["a", "chart"] = 1  # so a chart that only one result has always counts
    sure = Counter(number(x) for x in c["levels"] if is_confirmed(x))
    return fields + Counter(number(x) for x in c["levels"]), sure


def _in_doubt(c: Json) -> bool:
    """Did the two readings behind this chart disagree on which chart it is?"""
    return bool(c.get("match", {}).get("status") == schema.DISPUTED)


def agreement(a: Json, b: Json) -> Agreement:
    """Compare two results of one picture chart by chart. A number counts only on the chart and kind of
    label it was given for, and as often as it was given. Charts that contradict each other, that could be
    paired in more than one way, or that nothing identifies share nothing.

    Compared: the eight fields of a chart and its numbers. Not compared: notes, indicators, what the sender
    says, remarks on what was unclear, and statuses other than confirmed.
    """
    out = Agreement()
    left_a, left_b = dict(enumerate(a["charts"])), dict(enumerate(b["charts"]))
    matched = []
    for i, x in list(left_a.items()):  # identical entries first, however little is in them
        if not merge.identified(x, x) or _in_doubt(x):
            continue
        same = (j for j, y in left_b.items() if _facts(x) == _facts(y) and not _in_doubt(y))
        if (j := next(same, None)) is not None:
            matched.append((left_a.pop(i), left_b.pop(j)))
    rest_a, rest_b = list(left_a), list(left_b)
    for p in merge.pairs(list(left_a.values()), list(left_b.values())):
        if p.conflict or not p.certain or not p.known:
            continue  # not known to be the same chart, so nothing on them can agree
        if _in_doubt(a["charts"][rest_a[p.first]]) or _in_doubt(b["charts"][rest_b[p.second]]):
            continue
        matched.append((left_a.pop(rest_a[p.first]), left_b.pop(rest_b[p.second])))
    empty: Json = {**dict.fromkeys(_FIELDS, ""), "levels": []}
    both = [
        *matched,
        *((c, empty) for c in left_a.values()),
        *((empty, c) for c in left_b.values()),
    ]
    if not both or bool(a["charts"]) != bool(b["charts"]):
        out.add(Agreement(int(not both), 1, differences=[] if not both else ["chart or no chart"]))
    for x, y in both:
        for k in ("symbol", "source", "shows"):  # the same thing in other words is no difference
            if x[k] and y[k] and merge.same_field(k, x[k], y[k]):
                y = {**y, k: x[k]}
        (fx, sx), (fy, sy) = _facts(x), _facts(y)
        for f, c in ((fx, x), (fy, y)):
            if c is empty:
                f.clear()
        out.add(
            Agreement(
                (fx & fy).total(),
                (fx | fy).total(),
                (sx & sy).total(),
                (sx | sy).total(),
                [f"first only: {' '.join(k)}" for k in (fx - fy).elements()]
                + [f"second only: {' '.join(k)}" for k in (fy - fx).elements()],
            )
        )
    return out


@dataclass
class CheckResult:
    seed: int
    sample: list[str]
    checked: int
    failed: int
    now: Agreement
    ever: Agreement
    ever_checked: int
    old_readings: int  # in this sample, by an earlier version or an unnamed model: "confirmed" is not compared
    older: int  # checks by earlier versions, whose rules were not the same


def check(
    cfg: Config, sample: int = 10, ask: Ask | None = None, seed: int | None = None
) -> CheckResult:
    """Read a random sample again from scratch and compare. Each image is checked once."""
    ask = ask or reader.ask
    s = workspace.state(cfg)
    old = workspace.rows(cfg, "checks.jsonl")
    seen = {r["file"] for r in old if r.get("schema")}
    pool = sorted(f for f in s.reads if f not in seen and f in s.first)
    seed = random.SystemRandom().randrange(10**6) if seed is None else seed
    todo = random.Random(seed).sample(pool, min(sample, len(pool)))
    run, now = Runner(cfg.parallel), Agreement()
    results: dict[str, Agreement] = {}

    def one(name: str) -> None:
        got = _read(cfg, run, name, s.first[name], ask, None)
        if got.stop:  # not comparable with a complete reading
            raise got.stop
        r = agreement(s.reads[name]["result"], got.row["result"])
        if workspace.by_weaker_rules(s.reads[name]):
            r.confirmed_same = r.confirmed_all = 0
        results[name] = r
        row = {"file": name, "seed": seed, "at": _now(), "config": cfg.identity, **vars(r)}
        workspace.add(cfg, "checks.jsonl", row)

    failed = 0
    for name, why in run.each(one, todo):
        if why:
            failed += 1
            print(f"  image {name[:12]} could not be checked: {why}")
    for r in results.values():
        now.add(r)
    ever, rows = Agreement(), workspace.rows(cfg, "checks.jsonl")
    current = [r for r in rows if r.get("schema") == schema.SCHEMA_VERSION]
    for x in current:
        ever.add(Agreement(x["same"], x["all"], x["confirmed_same"], x["confirmed_all"]))
    return CheckResult(
        seed,
        todo,
        len(results),
        failed,
        now,
        ever,
        len(current),
        sum(workspace.by_weaker_rules(s.reads[f]) for f in results),
        len(rows) - len(current),
    )
