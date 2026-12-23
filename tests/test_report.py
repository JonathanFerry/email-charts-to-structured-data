"""Integration: results are complete, traceable and safe to open."""

import hashlib
import json
import os
import re
import unittest

from markdown_it import MarkdownIt

from email_charts import pipeline, report, schema, workspace
from email_charts.errors import ReaderError
from tests.support import Case, Claude, chart, mail, picture, png, reading

HOSTILE = [
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "[click](http://bad.example)",
    "![](https://bad.example/pixel.gif)",
    "https://bad.example/a",
    "www.bad.example/a",
    "bad.com/a",
    "<https://bad.example>",
    "me@bad.com",
    "bad.de/x",
    "bad.uk",
    "bad.shop",
    "//bad.de",
    "\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444",
    "xn--e1afmkfd.xn--p1ai",
    "<me@bad.com>",
    "mailto:me@bad.com",
    "xmpp:me@bad.com",
    "&lt;img src=x&gt;",
    "[a]: http://bad.example",
    "[^1]",
    "# heading",
    "a\n\n# heading\n- item\n\n---\n",
    "| a | b |\n|---|---|",
    "```\ncode",
    "~~struck~~ **bold** _it_",
    "javascript:alert(1)",
    "\u202ehttps://bad.example\u2028# x",
]


def render(text):
    return MarkdownIt("gfm-like", {"html": True, "linkify": True}).enable("linkify").render(text)


class Sanitising(unittest.TestCase):
    def test_nothing_hostile_survives_a_real_renderer(self):
        for bad in HOSTILE:
            out = render(f"- **Label:** {report.clean(bad)}\n\n## x: {report.clean(bad)}\n")
            tags = set(re.findall(r"<(\w+)", out))
            self.assertLessEqual(tags, {"ul", "li", "strong", "h2", "p"}, (bad, out))
            self.assertEqual(out.count("<h2>"), 1, bad)

    def test_the_renderer_would_have_shown_it(self):
        live = render("https://bad.example/a www.bad.com me@bad.com <img src=x>")
        self.assertEqual((live.count("<a "), live.count("<img")), (3, 1))

    def test_ordinary_text_stays_readable(self):
        for text in ("1,234.50", "$AAA.X", "61.80% (1,382.00)", "S 5-10", "~40", "@ES", "BRK.B"):
            self.assertIn(text.replace("&", "&amp;"), render(report.clean(text)))


class Results(Case):
    def export(self):
        return [json.loads(x) for x in self.text("results", "charts.jsonl").splitlines()]

    def test_a_hostile_email_and_chart(self):
        evil = " ".join(HOSTILE)
        c = chart(
            evil,
            ("5", evil),
            shows=evil,
            source=evil,
            written_notes=[evil],
            indicators=[evil],
            uncertain=[evil],
        )
        self.process(
            {"1": mail("[x](http://bad.example)", png(picture(1)))},
            Claude(reading(c, sender_says=evil)),
        )
        report.build(self.cfg)
        out = render(self.text("results", "2026-01.md")) + render(
            self.text("results", "SUMMARY.md")
        )
        self.assertNotRegex(out, r"<(img|script|table|pre|code|s|em)\b")
        self.assertEqual(set(re.findall(r'href="([^"]+)"', out)), {"2026-01.md"})

    def test_every_number_can_be_traced(self):
        self.process({"1": mail("a", png(picture(1)))}, Claude())
        report.build(self.cfg)
        row = self.export()[0]
        self.assertEqual(row["schema"], schema.SCHEMA_VERSION)
        image = self.cfg.path("images", row["image"])
        with open(image, "rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), row["image_sha256"])
        self.assertEqual(row["levels"][0]["id"], row["chart_id"] + ".1")
        self.assertTrue(row["levels"][0]["evidence"][0]["readings"])
        p = row["provenance"]
        self.assertEqual((p["models"], p["claude_code"]), (["opus-1", "sonnet-1"], ["9.9"]))
        self.assertTrue(
            all(p[k] for k in ("config", "prompt", "pipeline", "read_at", "second_look"))
        )
        again = self.export()
        report.build(self.cfg)
        self.assertEqual(self.export(), again)  # the ids don't change

    def test_a_repeat_keeps_the_later_email(self):
        same = png(picture(1))
        self.process({"1": mail("first", same), "2": mail("second", same + b" ", text="new thoughts")},
                     Claude(reading(chart("AAA", "5"), sender_says="up")))  # fmt: skip
        report.build(self.cfg)
        rows = {r["email_subject"]: r for r in self.export()}
        self.assertEqual((rows["first"]["repeat"], rows["first"]["sender_says"]), (False, "up"))
        self.assertEqual((rows["second"]["repeat"], rows["second"]["sender_says"]), (True, ""))
        self.assertEqual(rows["second"]["email_text_excerpt"], "new thoughts")
        self.assertEqual(rows["first"]["chart_id"], rows["second"]["chart_id"])
        self.assertIn("new thoughts", self.text("results", "2026-01.md"))
        run = json.loads(self.text("results", "run.json"))
        self.assertEqual(
            (run["chart_entries"], run["charts"], sum(run["numbers"].values())), (2, 1, 1)
        )

    def test_the_counts_add_up(self):
        good = png(picture(9))
        self.cfg.max_reads = 1
        self.fetch(
            {
                "1": mail(
                    "a",
                    b"<svg/>",
                    good[:900],
                    png(picture(1, (50, 50))),
                    png(picture(1)),
                    png(picture(2)),
                )
            }
        )
        pipeline.sort(self.cfg, Claude())
        pipeline.read(self.cfg, ask=Claude())
        pipeline.read(self.cfg, ask=Claude(fail={"read": ReaderError("x")}))
        self.fetch({"2": mail("b", png(picture(3)))})
        s = report.build(self.cfg)
        self.assertEqual(s["images"].pop("total"), 6)
        self.assertEqual(sum(s["images"].values()), 6)
        for state in (
            workspace.UNSUPPORTED,
            workspace.UNREADABLE,
            workspace.EXCLUDED,
            workspace.CHART,
            workspace.FAILED,
            workspace.PENDING,
        ):
            self.assertEqual(s["images"][state], 1, state)
        self.assertEqual(s["unfinished"], 2)

    def test_statuses_are_listed_apart(self):
        a, b = (
            chart("AAA", "5", "77.1", ("8", "cursor readout")),
            chart("AAA", "5", ("8", "last price")),
        )
        self.process(
            {"1": mail("a", png(picture(1)))}, Claude({"opus": reading(a), "sonnet": reading(b)})
        )
        report.build(self.cfg)
        t = self.text("results", "2026-01.md")
        self.assertIn("**Confirmed numbers:** 5 (line)\n", t)
        self.assertIn("**Disputed numbers:** 8 (cursor readout)\n", t)
        self.assertIn("**Unconfirmed numbers:** 77.1 (line)\n", t)

    def test_stale_months_go_but_other_files_stay(self):
        os.makedirs(self.cfg.path("results"))
        for name, text in (
            ("2019-01.md", "# Charts received in 2019-01\n"),
            ("2019-02.md", "my own notes"),
            ("notes.md", "x"),
        ):
            with open(self.cfg.path("results", name), "w") as fh:
                fh.write(text)
        report.build(self.cfg)
        self.assertEqual(sorted(os.listdir(self.cfg.path("results"))),
                         ["2019-02.md", "SUMMARY.md", "charts.jsonl", "notes.md", "run.json"])  # fmt: skip

    def test_run_json_vouches_for_the_other_files(self):
        self.process({"1": mail("a", png(picture(1)))}, Claude())
        report.build(self.cfg)
        run = json.loads(self.text("results", "run.json"))
        self.assertEqual(set(run["files"]), {"2026-01.md", "SUMMARY.md", "charts.jsonl"})
        for f, sha in run["files"].items():
            with open(self.cfg.path("results", f), "rb") as fh:
                self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), sha)


if __name__ == "__main__":
    unittest.main()
