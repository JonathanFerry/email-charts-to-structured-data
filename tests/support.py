"""Made-up emails, charts and stand-ins for Gmail and Claude. Nothing here needs an account or a network."""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import tempfile
import unittest
from email.message import EmailMessage

from PIL import Image, ImageDraw

from email_charts import config, crosscheck, fetch, footnotes, pipeline, reader, store


def picture(seed=0, size=(800, 500), text=""):
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    w, h = size
    pts = [
        (x, h // 2 + ((x * (seed + 3) * 7919) % max(1, h // 2)) - h // 4)
        for x in range(20, w - 20, 20)
    ]
    d.line(pts, fill="navy", width=3)
    d.text((40, 20), f"TEST{seed} {text}", fill="black", font_size=20)
    return im


def labels(*rows, size=26, ink="black", paper="white"):
    """A picture of printed labels, each (raised mark, number) on a line of its own, as a bar chart prints them."""
    im = Image.new("RGB", (420, 60 + 60 * len(rows)), paper)
    d = ImageDraw.Draw(im)
    for n, (mark, value) in enumerate(rows):
        x, y = 160, 40 + 60 * n
        d.rectangle((20, y + 2, 100, y + size), fill="steelblue")
        if mark:
            d.text((x, y - 0.08 * size), mark, fill=ink, font_size=0.62 * size)
            x += d.textlength(mark, font_size=0.62 * size) + 0.04 * size
        d.text((x, y), value, fill=ink, font_size=size)
    return im


def png(im):
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def mail(subject, *imgs, text="hello", html=""):
    m = EmailMessage()
    m["From"], m["Subject"] = "news@example.com", subject
    m.set_content(text)
    if html:
        m.add_alternative(html, subtype="html")
    for i in imgs:
        m.add_attachment(i, maintype="image", subtype="png", filename="../../evil.png")
    return m.as_bytes()


class HttpError(Exception):
    """Shaped like the Gmail library's error."""

    def __init__(self, status):
        super().__init__("secret subject line")
        self.resp = type("Resp", (), {"status": status})()


class _Call:
    def __init__(self, v):
        self.v = v

    def execute(self, num_retries=0):
        if isinstance(self.v, Exception):
            raise self.v
        return self.v


class Gmail:
    """Only list, get and getProfile exist, so any attempt to change the mailbox fails the test."""

    def __init__(self, mails, address="me@example.com"):
        self.mails, self.address, self.gets = mails, address, 0

    def users(self):
        return self

    def messages(self):
        return self

    def getProfile(self, userId):
        return _Call({"emailAddress": self.address})

    def list(self, userId, q, maxResults, pageToken):
        ids = [{"id": i} for i in self.mails]
        if pageToken:
            return _Call({"messages": ids[1:]})
        return _Call({"messages": ids[:1], "nextPageToken": "x"})

    def get(self, userId, id, format):
        if format == "minimal":
            return _Call({"id": id} if id in self.mails else HttpError(404))
        self.gets += 1
        v = self.mails[id]
        if isinstance(v, Exception):
            return _Call(v)
        when = 1767225600000 + int(id) * 1000  # 1 January 2026
        return _Call({"raw": base64.urlsafe_b64encode(v).decode(), "internalDate": str(when)})


def level(value, what="line"):
    return {"value": value, "what": what}


def chart(symbol="AAA", *levels, **fields):
    return {
        "symbol": symbol,
        "timeframe": "Daily",
        "chart_date": "2026-01-01",
        "source": "",
        "shows": "Price.",
        "first_year": "2025",
        "last_year": "2026",
        "direction": "up",
        "levels": [level(*x) if isinstance(x, tuple) else level(x) for x in levels],
        "written_notes": [],
        "indicators": [],
        "uncertain": [],
        **fields,
    }


def reading(*charts, sender_says=""):
    return {"is_chart": bool(charts), "charts": list(charts), "sender_says": sender_says}


def asked_about(prompt):
    """The numbered list in a second-look question."""
    rows = prompt.split("The list, as data:\n")[1].splitlines()
    return [(int(r.split(". ", 1)[0]), r.split(". ", 1)[1].split(" | ")[0]) for r in rows]


class Claude:
    """Answers from a script. `readings` maps a model to its reading, or is one reading for all. `enlarged` is what the
    enlarged labels say, as (raised, value), also by model or for all."""

    def __init__(self, readings=None, label="chart", real=(), fail=None, enlarged=()):
        self.readings = readings if readings is not None else reading(chart("AAA", "1,234.50"))
        self.label, self.real, self.fail = label, set(real), fail or {}
        self.calls, self.enlarged = [], enlarged

    def count(self, kind):
        return sum(k == kind for k, _ in self.calls)

    def __call__(self, model, imgs, text, schema, timeout=0):
        kinds = {
            id(reader.SORT): "sort",
            id(reader.READ): "read",
            id(footnotes.ANSWERS): "enlarged",
        }
        kind = kinds.get(id(schema), "look")
        self.calls.append((kind, model))
        err = self.fail.get((kind, model), self.fail.get(kind))
        if err:
            raise err
        facts = {"model": f"{model}-1", "claude_code": "9.9"}
        if kind == "sort":
            return {"items": [{"number": n, "label": self.label} for n in range(1, 21)]}, facts
        if kind == "read":
            r = self.readings
            return json.loads(json.dumps(r if "charts" in r else r[model])), facts
        if kind == "enlarged":
            said = self.enlarged[model] if isinstance(self.enlarged, dict) else self.enlarged
            items = [{"number": n, "raised": m, "value": v} for n, (m, v) in enumerate(said, 1)]
            return {"items": items}, facts
        assert schema is crosscheck.ANSWERS
        items = [
            {"number": n, "answer": "yes" if v in self.real else "no"} for n, v in asked_about(text)
        ]
        return {"items": items}, facts


class Case(unittest.TestCase):
    """A test with its own workspace, no waiting between retries, and nothing printed."""

    second_model = "sonnet"

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.cfg = config.Config(
            ["news@example.com"],
            "2026/01/01",
            os.path.join(t.name, "workspace"),
            parallel=2,
            second_model=self.second_model,
            send_to_claude=True,
        )
        os.makedirs(self.cfg.path("images"))
        old, pipeline.BACKOFF = pipeline.BACKOFF, 0
        self.addCleanup(setattr, pipeline, "BACKOFF", old)
        self.out, self.err = io.StringIO(), io.StringIO()
        for cm in (contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err)):
            cm.__enter__()
            self.addCleanup(cm.__exit__, None, None, None)

    def fetch(self, mails, **kw):
        g = Gmail(mails, **kw)
        return g, fetch.run(g, self.cfg)

    def process(self, mails, ai):
        """Fetch, sort and read."""
        self.fetch(mails)
        pipeline.sort(self.cfg, ai)
        return pipeline.read(self.cfg, ask=ai)

    def rows(self, name):
        return store.load(self.cfg.path(name))

    def text(self, *parts):
        with open(self.cfg.path(*parts), encoding="utf-8") as fh:
            return fh.read()
