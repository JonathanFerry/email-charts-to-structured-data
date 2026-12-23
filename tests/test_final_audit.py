"""One test for each defect of the final audit: time spans, sorting scores and records of the 0.2 previews."""

import dataclasses
import json
import os
import time
import unittest
from collections import Counter
from unittest import mock

from benchmark import charts, roles, run, score
from email_charts import __main__ as cli
from email_charts import merge, numbers, pipeline, reader, report, schema, store, workspace
from email_charts.errors import EXIT_OK, WorkspaceError
from email_charts.schema import CORROBORATED, DISPUTED, LEGACY, OBSERVED, UNCONFIRMED
from tests.support import Case, Claude, chart, mail, picture, png, reading

TWO = {"opus": reading(chart("AAA", "11.25", "57.25")), "sonnet": reading(chart("AAA", "11.25"))}


def levels(result):
    return [x for c in result["charts"] for x in c["levels"]]


def statuses(result):
    return [x["status"] for x in levels(result)]


# Descriptions that name different spans, and descriptions that don't. Each pair is tried both ways round.
OTHER = (
    ("2-day returns", "2-year returns"),
    ("2-day returns", "10-day returns"),
    ("50-day average of new highs", "50-week average of new highs"),
    ("200dma of breadth", "200 WMA of breadth"),
    ("Yield, 3m bill", "Yield, 3-year note"),
    ("3-month yield", "2-year yield"),
    ("5 min volume", "5-month volume"),
    ("Two-day change", "two-year change"),
    ("1.5-year yield", "2.5-year yield"),
    ("2-day and 10-day returns", "2-year and 10-day returns"),
    ("2- and 5-day returns", "2- and 5-year returns"),
    ("Closing price, 2-day change", "Closing price, 2-year change"),
    ("Price change over the past 2 days", "Price change over the past 2 years"),
    ("3M total returns", "1Y total returns"),
    ("Returns, 3M", "Returns, 3Y"),
    ("2\u2011day returns", "2\u2011year returns"),
    ("Returns over 2 trading days", "Returns over 2 years"),
    ("2-quarter growth", "2-year growth"),
    ("Twenty-day returns", "Twenty-year returns"),
    ("Daily returns", "2-year returns"),
    ("2s10s spread", "5s30s spread"),
    ("3m-10y spread", "2y-10y spread"),
    ("Nasdaq 10 day returns", "Nasdaq 20 day returns"),
    ("CPI, YoY % change", "CPI, MoM % change"),
    ("Annual inflation rate", "Monthly inflation rate"),
    ("Weekly fund flows", "4-week fund flows"),
    ("Returns over the past week", "Returns over the past year"),
    ("YTD returns", "1-day returns"),
    ("Price gains over 2 days", "Price gains over 2 years"),
    ("Closing price, % above 50-day average", "Closing price, % above 200-day average"),
    ("Price decline over 2 days", "Price decline over 2 years"),
    ("Price returns (rolling 2-day)", "Price returns (rolling 2-year)"),
    ("Closing yield on the 2-year note", "Closing yield on the 10-year note"),
    ("Closing price of the 2-year note", "Closing price of the 10-year note"),
    ("% stocks with price above 50-day average", "% stocks with price above 200-day average"),
    ("Percent of stocks with a price above the 50-day average", "Percent of stocks with a price above the 50-week average"),
)  # fmt: skip
SAME = (
    ("2-day returns", "2 day returns"),
    ("2-year yield", "2 yr yield"),
    ("2-year yield", "2Y yield"),
    ("2-year yield", "Two-year yield"),
    ("12-month returns", "1-year returns"),
    ("2-week returns", "14-day returns"),
    ("3m yield", "3-month yield"),
    ("5m average volume", "5-minute average volume"),
    ("50-, 100- and 200-day averages of volume", "Volume with 50-day, 100-day and 200-day averages"),
    ("50-day and 200-day averages of volume", "Volume and its 200-day average"),  # one names more
    ("Price with 50-day average", "Price with 200-day average"),  # each picked another line
    ("Price with 50-day and 200-day averages", "Candlesticks with 20-week average"),
    ("Price with a 50-day average and returns", "Price with a 200-day average and returns"),
    ("Price with 50-day average, 2-day change", "Price with 200-day average, 2-day change"),
    ("Price drop below the 50-day line", "Price drop below the 200-day line"),
    ("Closing price with 50-day line and Fed rate cuts", "Closing price with 200-day line and Fed rate cuts"),
    ("Price of a bond ETF over 6 months", "Price of a bond ETF over 1 year"),
    ("Annual returns", "Returns by year over 50 years"),  # one names the axis, the other the change
    ("Daily returns", "Returns over 6 months"),
    ("Volume, up to 120M", "Volume and 20-day average"),
    ("Peak near 20M", "Peak in the last 10 days"),
    ("3m T-bill yield", "13-week T-bill yield"),
    ("52-week returns", "1-year returns"),
    ("30-day returns", "1-month returns"),
    ("24-hour volume", "1-day volume"),
    ("Line chart with two y-axes: inflation and wages", "Inflation and wages over 10 years"),
    ("S&P 500 & 10-year Treasury yield", "10-year Treasury yield and S&P 500 over 5 years"),
    ("Price performance over 6 months", "Price performance over 1 year"),
    ("Price over 6 months", "Price over 1 year"),  # the time axis, judged by eye
    ("Returns in 2025 and 2026", "Returns since 2010"),
)  # fmt: skip


class Spans(unittest.TestCase):
    def test_numbers_and_units(self):
        day, minute = 1440, "min"
        for text, want in (
            ("2-day", {(2 * day, minute)}), ("2 days", {(2 * day, minute)}), ("2d", {(2 * day, minute)}), ("200 DMA", {(200 * day, minute)}),
            ("2-year", {(24, "mo")}), ("2 yrs", {(24, "mo")}), ("10Y", {(120, "mo")}), ("one year", {(12, "mo")}), ("Twenty-five year", {(300, "mo")}),
            ("3 mo", {(3, "mo")}), ("3-mth", {(3, "mo")}), ("3M", {(3, "mo")}), ("3m", {(3, "m")}), ("52 wks", {(364 * day, minute)}),
            ("2 quarters", {(6, "mo")}), ("4h", {(240, minute)}), ("15 min", {(15, minute)}), ("1.5 years", {(18, "mo")}),
            ("50/200-day", {(50 * day, minute), (200 * day, minute)}), ("2-10 year", {(24, "mo"), (120, "mo")}), ("2s10s", {(24, "mo"), (120, "mo")}),
            ("5, 10, and 20-day", {(5 * day, minute), (10 * day, minute), (20 * day, minute)}), ("3m10y", {(3, "m"), (120, "mo")}),
            ("10M shares", set()), ("$2 yearly", set()), ("2024 year-end", set()), ("1,234.50", set()), ("two y-axes", set()), ("2 y-axes", set()), ("", set()),
            ("S&P 500 & 10-year yield", {(120, "mo")}),
        ):  # fmt: skip
            self.assertEqual(numbers.spans(text)[0], want, text)

    def test_through_the_whole_reconciliation(self):
        """The same symbol and the same number: confirmed only if both can mean the same measurement."""
        for pairs, status in ((OTHER, DISPUTED), (SAME, CORROBORATED)):
            for pair in pairs:
                for x, y in (pair, pair[::-1]):
                    with self.subTest(first=x, second=y):
                        a, b = (reading(chart("AAA", "5.25", shows=s)) for s in (x, y))
                        c = pipeline.combine(a, b)["charts"][0]
                        self.assertEqual(c["levels"][0]["status"], status)
                        self.assertEqual(c["match"]["status"], status)
                        if status == DISPUTED:
                            self.assertNotIn(CORROBORATED, [f["status"] for f in c["metadata"].values()])  # fmt: skip

    def test_a_span_in_the_name_counts_too(self):
        a = reading(chart("AAA", "5.25", shows="2-day returns"))
        b = reading(chart("AAA 2-year returns", "5.25", shows="Returns"))
        self.assertNotIn(CORROBORATED, statuses(pipeline.combine(a, b)))
        bars = reading(chart("AAA 1D", "5.25", shows="Volume"))  # only the size of the bars
        b = reading(chart("AAA", "5.25", shows="Volume with 50-day average"))
        self.assertEqual(statuses(pipeline.combine(bars, b)), [CORROBORATED])

    def test_long_hostile_text_takes_no_time(self):
        start = time.monotonic()
        for part in (
            "5-",
            "5, ",
            "one and ",
            "2-day, ",
            "return over ",
            "average of ",
            "twenty-",
            "5",
            "5 ",
            "annual price ",
            "2-day x ",
        ):
            numbers.other_spans(part * (2000 // len(part)) + " price", "2-day price")
        self.assertLess(time.monotonic() - start, 5)

    def test_two_panels_that_differ_only_in_the_unit_are_kept_apart(self):
        day, year = "2-day returns", "2-year returns"
        a = reading(chart("AAA", "5.25", shows=day), chart("AAA", "7.75", shows=year))
        b = reading(chart("AAA", "7.75", shows=year), chart("AAA", "5.25", shows=day))
        r = pipeline.combine(a, b)
        self.assertEqual([c["shows"] for c in r["charts"]], [day, year])
        self.assertEqual(statuses(r), [CORROBORATED] * 2)
        swapped = reading(chart("AAA", "5.25", shows=year), chart("AAA", "7.75", shows=day))
        self.assertNotIn(CORROBORATED, statuses(pipeline.combine(a, swapped)))

    def test_no_second_look_can_settle_it(self):
        two = {"opus": reading(chart("AAA", "5.25", "9.75", shows="2-day returns")),
               "sonnet": reading(chart("AAA", "5.25", shows="2-year returns"))}  # fmt: skip
        r = pipeline.combine(two["opus"], two["sonnet"])
        ai = Claude(real=["5.25", "9.75"])
        self.assertEqual(pipeline.crosscheck.settle(r, ("opus", "sonnet"), [], ai), [])
        self.assertFalse(any(x["sure"] for x in levels(r)))

    def test_two_results_that_measure_different_things_do_not_agree(self):
        a, b = (pipeline.combine(r, r) for r in (reading(chart("AAA", "5.25", shows=s)) for s in OTHER[0]))  # fmt: skip
        self.assertEqual(pipeline.agreement(a, b).confirmed_same, 0)
        self.assertEqual(merge.conflict(a["charts"][0], b["charts"][0]), "shows")


class Sorting(unittest.TestCase):
    """What sorting did is scored apart from what was read. Every picture stays in the denominator."""

    chart = next(i for i in charts.items("dev") if i.is_chart)
    other = next(i for i in charts.items("dev") if not i.is_chart)
    on, out = "sorting: pictures with a chart passed on", "sorting: other pictures left out"
    lost, again = "sorting: pictures it could not use", "sorting: repeats of another picture"

    def share(self, it, name, label, **more):
        got = score.metrics(score.grade(it, {"charts": [], "sorted": label, **more}, roles.role))
        return got[name]["good"], got[name]["of"]

    def test_every_outcome(self):
        for label, chart_ok, other_ok, unusable in (
            ("chart", 1, 0, 0), ("unsure", 1, 0, 0),  # passed on
            ("not_chart", 0, 1, 0), ("excluded", 0, 1, 0),  # left out: a chart left out is a miss
            ("unavailable", 0, 0, 1), ("unreadable", 0, 0, 1), ("unsupported", 0, 0, 1),  # no decision, no credit
        ):  # fmt: skip
            with self.subTest(label=label):
                self.assertEqual(self.share(self.chart, self.on, label), (chart_ok, 1))
                self.assertEqual(self.share(self.other, self.out, label), (other_ok, 1))
                self.assertEqual(self.share(self.chart, self.lost, label), (unusable, 1))
                for first in ({"repeats": label}, {}):  # a repeat shares the fate of the first one
                    credit = chart_ok if first else 0
                    self.assertEqual(self.share(self.chart, self.on, "repeat", **first), (credit, 1))  # fmt: skip
                    self.assertEqual(self.share(self.chart, self.again, "repeat", **first), (1, 1))

    def test_every_label_a_workspace_can_hold_has_an_outcome(self):
        self.assertEqual(set(score.SORTED) | {"repeat", "skipped"}, workspace._LABELS)
        for label in ("skipped", "something new", "Chart"):
            with self.assertRaises(KeyError):
                self.share(self.chart, self.on, label)

    def test_denominators_and_the_three_stages(self):
        """Ten charts and ten others: each question has its own denominator, and they add up."""
        labels = ["chart"] * 4 + ["unsure", "not_chart", "excluded", "unavailable", "unreadable", "unsupported"]  # fmt: skip
        total = Counter()
        for it in (self.chart, self.other):
            for label in labels:
                total += score.grade(it, {"charts": [], "sorted": label}, roles.role)
        m = score.metrics(total)
        self.assertEqual({k: (v["good"], v["of"]) for k, v in m.items() if k.startswith("sorting")},
                         {self.on: (5, 10), self.out: (2, 10), self.lost: (6, 20), self.again: (0, 20)})  # fmt: skip
        self.assertEqual(m["pictures with a chart noticed"]["of"], 10)
        self.assertEqual(m["panels found"]["of"], 10 * len(self.chart.panels))
        self.assertEqual(m["pictures"], 20)


class SortingInARun(Case):
    def test_a_repeat_has_the_result_of_the_first_and_an_excluded_picture_none(self):
        small = png(picture(1).resize((40, 25)))
        other_bytes = png(picture(1)) + b"\0"  # the same picture in another file
        self.process({"1": mail("a", png(picture(1)), other_bytes, small)}, Claude())
        s = workspace.state(self.cfg)
        got = [run._outcome(s, im["file"]) for im in s.emails[0]["images"]]
        self.assertEqual([(g["sorted"], g["repeats"]) for g in got], [("chart", ""), ("repeat", "chart"), ("excluded", "")])  # fmt: skip
        self.assertEqual(got[0]["charts"], got[1]["charts"])
        self.assertEqual((len(got[0]["charts"]), got[2]["charts"]), (1, []))


class PreviewRecords(Case):
    """A workspace written by commit 860d0cd (see tests/fixtures/make_preview.py)."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(os.path.dirname(__file__), "fixtures", "preview_860d0cd.json"), encoding="utf-8") as fh:  # fmt: skip
            files = json.load(fh)
        drawn = {f"picture {n}": png(picture(n)) for n in range(1, 7)}
        drawn["small picture"] = png(picture(1).resize((40, 25)))
        self.name = {}
        for k, data in drawn.items():
            sha = pipeline.hashlib.sha256(data).hexdigest()
            self.name[k] = f"{sha}.png"
            store.write(self.cfg.path("images", self.name[k]), data)
        self.before = {}
        for name, lines in files.items():
            text = "\n".join(lines) + "\n"
            for k, file in self.name.items():
                text = text.replace(f"{{{k}}}", file[:-4])
            text = text.replace("1546210f8666", reader.PROMPT_ID)
            store.write(self.cfg.path(name), text)
            self.before[name] = text

    def read(self, n):
        return workspace.state(self.cfg).reads[self.name[f"picture {n}"]]

    def test_every_record_is_accepted_and_no_file_is_touched(self):
        for name in workspace.CHECKS:
            count = len(self.before.get(name, "").splitlines())
            self.assertEqual(len(workspace.rows(self.cfg, name)), count, name)
        self.assertEqual(cli._repair(self.cfg), EXIT_OK)
        report.build(self.cfg)
        for name, text in self.before.items():
            self.assertEqual(self.text(name), text)
            self.assertFalse(os.path.exists(self.cfg.path(name + ".recovered")))

    def test_states(self):
        got = {k: n for k, n in workspace.state(self.cfg).counts().items() if n}
        self.assertEqual(got, {workspace.CHART: 2, workspace.HALF: 1, workspace.FAILED: 1, workspace.NOT_CHART: 1,
                               workspace.EXCLUDED: 1, workspace.PENDING: 1})  # fmt: skip

    def test_nothing_stays_confirmed_and_no_model_is_made_up(self):
        old = [r for r in self.rows("reads.jsonl") if r["file"] == self.name["picture 1"]][-1]
        self.assertEqual(statuses(old["result"]), ["corroborated", "second_look"])
        new = self.read(1)
        self.assertEqual(statuses(new["result"]), [LEGACY, LEGACY])
        c = new["result"]["charts"][0]
        found = [f["status"] for f in (new["result"]["presence"], c["match"], *c["metadata"].values())]  # fmt: skip
        self.assertFalse(schema.CONFIRMED & set(found))
        self.assertEqual((new["models"], new["requested"]), (["", ""], ["", ""]))
        self.assertEqual(new["models_recorded"], old["models"])
        self.assertEqual({(k["requested"], k["model"]) for k in new["calls"]}, {("", "")})
        self.assertEqual([k["recorded_model"] for k in new["calls"]], [k["model"] for k in old["calls"]])  # fmt: skip
        self.assertEqual(new["raw"], old["raw"])
        self.assertEqual([x["value"] for x in levels(new["result"])], [x["value"] for x in levels(old["result"])])  # fmt: skip
        for x, y in zip(levels(new["result"]), levels(old["result"]), strict=True):
            for step in y["evidence"]:  # the votes held the name that was asked for
                for v in step.get("votes", []):
                    v.update(asked=v["model"], model="")
            self.assertEqual(x["evidence"][:-1], y["evidence"])
        self.assertNotIn("cross_checked", c)
        self.assertTrue(workspace._read_ok(new))  # and it is a proper row by today's rules

    def test_other_statuses_are_left_alone(self):
        self.assertEqual(statuses(self.read(5)["result"]), [LEGACY, LEGACY])
        rows = self.rows("reads.jsonl")
        for x in rows[-1]["result"]["charts"][0]["levels"]:
            merge.set_status(x, UNCONFIRMED, why="a test")
        store.write(self.cfg.path("reads.jsonl"), "".join(json.dumps(r) + "\n" for r in rows))
        s = workspace.state(self.cfg).reads[rows[-1]["file"]]
        self.assertEqual(set(statuses(s["result"])), {UNCONFIRMED})

    def test_the_report(self):
        got = report.build(self.cfg)
        self.assertEqual((got["chart_entries"], got["numbers"][CORROBORATED], got["numbers"][LEGACY]), (3, 0, 5))  # fmt: skip
        with open(self.cfg.path("results", "charts.jsonl"), encoding="utf-8") as fh:
            rows = [json.loads(line) for line in fh]
        for r in rows:
            self.assertEqual((r["provenance"]["models"], r["provenance"]["models_recorded_before"]), (["", ""], ["opus-1", "sonnet-1"]))  # fmt: skip
            self.assertFalse(any(x["sure"] for x in r["levels"]))

    def test_saved_answers_are_used_and_confirm_nothing(self):
        """Picture 2 has both readings, 3 has one, 6 none: three requests, not six, and no second look at
        numbers whose readers are unknown."""
        ai = Claude(reading(chart("AAA", "11.25")))
        pipeline.sort(self.cfg, ai)
        self.assertEqual(pipeline.read(self.cfg, ask=ai), (3, 0))
        self.assertEqual(Counter(ai.calls), {("sort", "haiku"): 1, ("read", "opus"): 1, ("read", "sonnet"): 2})  # fmt: skip
        for n, models in ((2, ["", ""]), (3, ["", "sonnet-1"]), (6, ["opus-1", "sonnet-1"])):
            r = self.read(n)
            self.assertEqual((r["models"], r["requested"]), (models, ["opus", "sonnet"]))
            self.assertEqual(CORROBORATED in statuses(r["result"]), n == 6)
            self.assertEqual(self.rows("reads.jsonl")[-1]["schema"], schema.SCHEMA_VERSION)
        self.assertIn(OBSERVED, statuses(self.read(3)["result"]))
        self.assertEqual(self.read(3)["calls"][0]["recorded_model"], "opus-1")
        ai.calls.clear()
        self.assertEqual(
            (pipeline.sort(self.cfg, ai), pipeline.read(self.cfg, ask=ai)), (0, (0, 0))
        )
        self.assertEqual(ai.calls, [])
        self.assertTrue(self.text("reads.jsonl").startswith(self.before["reads.jsonl"]))

    def test_a_check_does_not_compare_what_can_not_be_trusted(self):
        r = pipeline.check(self.cfg, 9, Claude(reading(chart("AAA", "11.25"))))
        self.assertEqual((r.checked, r.old_readings, r.now.confirmed_all), (3, 3, 0))

    def test_nor_do_pictures_that_were_finished_from_saved_answers(self):
        ai = Claude(reading(chart("AAA", "11.25")))
        pipeline.read(self.cfg, ask=ai)
        r = pipeline.check(self.cfg, 9, ai)
        self.assertEqual((r.checked, r.old_readings, r.now.confirmed_all), (4, 4, 0))

    def test_an_old_check_is_not_mixed_with_new_ones(self):
        row = {"schema": 2, "file": self.name["picture 1"], "same": 2, "all": 2, "confirmed_same": 2, "confirmed_all": 2}  # fmt: skip
        store.append(self.cfg.path("checks.jsonl"), row)
        r = pipeline.check(self.cfg, 9, Claude(reading(chart("AAA", "11.25"))))
        # Its picture is not read again, and it is left out of the total.
        self.assertEqual((r.checked, r.ever_checked, r.older, r.ever.confirmed_all), (2, 2, 1, 0))

    def test_an_old_second_look_does_not_stand_in_the_way(self):
        """Both readings are made again, because the email's text is no longer sent. Then a saved second look
        by an unnamed model is of no use, and is asked for again."""
        self.cfg = dataclasses.replace(self.cfg, send_email_text=False)
        pipeline.read(self.cfg, ask=Claude(TWO, real=["57.25"]))
        self.assertEqual(statuses(self.read(2)["result"]), ["corroborated", "second_look"])

    def test_real_damage_is_still_found(self):
        def level(r, n=0):
            return r["result"]["charts"][0]["levels"][n]

        changes = {
            "sorted.jsonl": (
                lambda r: r.pop("model"), lambda r: r.pop("pixels"), lambda r: r.update(label="new"), lambda r: r.update(model=5),
            ),
            "reads.jsonl": (
                *(lambda r, k=k: r.pop(k) for k in ("models", "raw", "calls", "result", "second_look", "at", "config", "prompt", "pipeline")),
                lambda r: r.update(models=["opus-1"]), lambda r: r["raw"][0].pop("charts"), lambda r: r["calls"][0].pop("model"),
                lambda r: r["calls"][0].update(requested="opus"), lambda r: r.update(second_look="?"),
                lambda r: level(r).update(status="certain"), lambda r: level(r).update(status=UNCONFIRMED), lambda r: level(r).update(sure=False),
                lambda r: r.update(calls=[]), lambda r: r.update(calls=r["calls"][:1]), lambda r: r["calls"][0].update(model="other-1"),
                lambda r: level(r)["evidence"][-1].pop("readings"), lambda r: level(r, 1)["evidence"][-1].pop("votes"),
                lambda r: level(r, 1)["evidence"][-1].update(votes=[]), lambda r: level(r)["evidence"][-1].update(readings=[None, None]),
                lambda r: level(r)["evidence"].insert(0, "x"), lambda r: level(r, 1)["evidence"].insert(0, {"votes": ["x"]}),
                lambda r: level(r).update(evidence=[]), lambda r: r["result"]["charts"][0]["metadata"].pop("symbol"),
                lambda r: r.update(requested=["opus", "sonnet"]), lambda r: r.update(schema=3),
            ),
            "partial.jsonl": (
                lambda r: r["call"].pop("model"), lambda r: r.pop("asked"), lambda r: r["reading"].pop("charts"),
                lambda r: r["call"].update(claude_code=["x"]), lambda r: r.update(schema=3),
            ),
        }  # fmt: skip
        for name, ways in changes.items():
            first = json.loads(self.before[name].splitlines()[1 if name == "sorted.jsonl" else 0])
            for n, change in enumerate(ways):
                with self.subTest(file=name, change=n):
                    row = json.loads(json.dumps(first))
                    change(row)
                    store.write(self.cfg.path(name), json.dumps(row) + "\n")
                    with self.assertRaisesRegex(WorkspaceError, f"{name} is damaged at line 1"):
                        workspace.rows(self.cfg, name)
            store.write(self.cfg.path(name), self.before[name])

    def test_rows_of_the_later_preview_keep_what_they_proved(self):
        """Commit 3abe249 also wrote format 2, but with the names of the models that answered."""
        with mock.patch.object(schema, "SCHEMA_VERSION", 2):
            self.process({"9": mail("later", png(picture(9)))}, Claude(TWO, real=["57.25"]))
        rows = [r for r in self.rows("reads.jsonl") if r["email"] == "9"]
        self.assertEqual([r["schema"] for r in rows], [2])
        new = workspace.state(self.cfg).reads[rows[0]["file"]]
        self.assertEqual(new, rows[0])
        self.assertEqual(statuses(new["result"]), ["corroborated", "second_look"])


if __name__ == "__main__":
    unittest.main()
