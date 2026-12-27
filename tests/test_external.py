"""The external set: that it is locked, that its scoring catches mistakes, and that the published numbers follow from
the published answers. No network, no account, no pictures."""

import copy
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from unittest import mock

from PIL import Image

from benchmark import charts, external, external_build, run
from benchmark import external_score as score
from email_charts import errors
from tests.support import picture as drawing

SET = external.load()
PICTURES = SET["pictures"]


def reading(panel, **changes):
    """A perfect answer for one panel."""
    trend = not panel["labels"]
    return {
        "symbol": "",
        "shows": panel["title"],
        "source": panel["source"],
        "chart_date": panel["last_year"][-1],
        "first_year": panel["first_year"][0] if trend else "",
        "last_year": panel["last_year"][-1] if trend else "",
        "direction": "",
        "levels": [entry(v) for v in panel["labels"]],
        **changes,
    }


def entry(value, sure=True):
    return {"value": value, "sure": sure, "status": "corroborated" if sure else "unconfirmed"}


def result(*found):
    return {"charts": list(found), "sorted": "chart"}


def kind(name):
    return next(copy.deepcopy(p) for p in PICTURES if p["category"] == name)


class TheSet(unittest.TestCase):
    def test_set_and_rules_are_the_locked_ones(self):
        lock = external.load(external.LOCK)
        self.assertEqual(external.checksum(SET), lock["set_sha256"])
        self.assertEqual(external.rules(), lock["rules_sha256"])
        external.check_lock()
        changed = copy.deepcopy(SET)
        changed["pictures"][8]["panels"][0]["labels"][0] = "1.1"
        with mock.patch.object(
            external, "load", lambda path=external.SET: lock if path == external.LOCK else changed
        ):
            with self.assertRaisesRegex(SystemExit, "changed since it was locked"):
                external.check_lock()

    def test_older_sets_and_criteria_are_untouched(self):
        self.assertEqual(charts.checksum("holdout"), charts.locked())
        self.assertEqual(run.CRITERIA["confirmed numbers right"], 0.975)
        for name, least in score.CRITERIA.items():
            self.assertEqual(least, run.CRITERIA[name])
        left_out = set(run.CRITERIA) - set(score.CRITERIA)
        self.assertEqual(left_out, {"pictures said to have a chart that do"})

    def test_size_and_independence(self):
        panels = [f for p in PICTURES for f in p["panels"]]
        self.assertEqual((len(PICTURES), len(panels)), (43, 50))
        briefs = [{f["brief"] for f in p["panels"]} for p in PICTURES]
        self.assertTrue(all(len(b) == 1 for b in briefs))
        self.assertEqual(len(set.union(*briefs)), len(PICTURES))  # one picture for each brief
        self.assertEqual(len({f["sha256"] for f in panels}), 50)

    def test_the_choice_follows_from_the_rule(self):
        """From the list of all figures, the rule gives the same pictures again: none was swapped by hand."""
        every = [{"title": "", **f} for f in SET["candidates"]]
        self.assertEqual(
            [p["id"] for p in external_build.choose(every)], [p["id"] for p in PICTURES]
        )
        self.assertTrue(all("why_not" in f or f["kind"] for f in every))
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            external_build.choose(every[:9])


class Published(unittest.TestCase):
    def test_the_answers_give_the_published_numbers(self):
        folder = os.path.join(external.HERE, "results")
        published = external.load(os.path.join(folder, "external.json"))
        answers = external.load(os.path.join(folder, "external-answers.json"))
        self.assertEqual(list(answers), [p["id"] for p in PICTURES])
        results = [{**a["result"], "sorted": a["sorted"]} for a in answers.values()]
        again = json.loads(json.dumps(score.summarise(PICTURES, results)))
        self.assertEqual(again, published["result"])
        self.assertEqual(json.loads(json.dumps(score.judged(again))), published["criteria"])
        missed = [k for k, c in published["criteria"].items() if not c["met"]]
        self.assertEqual(missed, ["labels confirmed right"])  # and it says so

    def test_it_was_run_on_the_locked_set_and_rules(self):
        published = external.load(os.path.join(external.HERE, "results", "external.json"))
        lock = external.load(external.LOCK)
        self.assertEqual(
            (published["set"], published["rules"]), (lock["set_sha256"], lock["rules_sha256"])
        )
        self.assertRegex(published["commit"], "^[0-9a-f]{40}$")  # no uncommitted change

    def test_the_documents_give_the_published_numbers(self):
        root = os.path.dirname(external.HERE)
        got = external.load(os.path.join(external.HERE, "results", "external.json"))["result"][
            "all"
        ]
        for name in ("README.md", os.path.join("docs", "external-validation.md")):
            with open(os.path.join(root, name), encoding="utf-8") as fh:
                said = fh.read()
            for m in ("confirmed numbers right", "labels confirmed right", "labels listed right"):
                self.assertIn(f"{got[m]['good']} of {got[m]['of']} (", said, name)


class Numbers(unittest.TestCase):
    def test_what_counts_as_the_number(self):
        for said, want in {
            "58.2": "58.2", "58.2*": "58.2", "17.6\u00b6": "17.6", "\u00b958.2": "58.2",
            "\u00b9,\u00b226.6": "26.6", "\u00b9-\u20741.0": "1.0", "\u00b9\u2013\u20741.0": "1.0",
            "<sup>1,2</sup>26.6": "26.6", "93.3%": "93.3", "-8%": "-8", "\u22128%": "-8", "1,234.5": "1234.5",
            "65 and older: 18.2": "18.2", "158.2": "158.2", "1 58.2": "", "5?.2": "", "Total": "", "20": "20",
            "2023: 78.4, 2024: 79.0": "", "1,2 26.6": "", "1,226.6": "1226.6", "3,628,934": "3628934",
        }.items():  # fmt: skip
            self.assertEqual(score.number(said), want, said)


class Scoring(unittest.TestCase):
    def grade(self, p, *found):
        return score.grade(p, result(*found))

    def test_perfect_answers_meet_everything(self):
        summary = score.summarise(PICTURES, [result(*map(reading, p["panels"])) for p in PICTURES])
        self.assertTrue(all(c["met"] for c in score.judged(summary).values()))
        for name in score.CRITERIA:
            self.assertEqual(summary["all"][name]["share"], 1, name)
        self.assertIsNone(score.judged(summary)["confirmed numbers right"]["interval_reaches_it"])

    def test_no_answers_meet_nothing(self):
        summary = score.summarise(PICTURES, [{"charts": [], "sorted": "not_chart"}] * len(PICTURES))
        self.assertFalse(any(c["met"] for c in score.judged(summary).values()))

    def test_a_footnote_read_as_a_digit_is_wrong(self):
        p = kind("labelled")
        c = reading(p["panels"][0])
        c["levels"][0] = entry("1" + c["levels"][0]["value"])
        got = self.grade(p, c)
        self.assertEqual((got["confirmed wrong"], got["confirmed right"]), (1, got["labels"] - 1))

    def test_a_number_counts_once(self):
        p = kind("labelled")
        c = reading(p["panels"][0])
        c["levels"].append(entry(p["panels"][0]["labels"][0]))
        got = self.grade(p, c)
        self.assertEqual((got["confirmed misplaced"], got["confirmed right"]), (1, got["labels"]))

    def test_confirmed_entries_are_matched_first(self):
        p = kind("labelled")
        first = p["panels"][0]["labels"][0]
        got = self.grade(
            p, reading(p["panels"][0], levels=[entry(first, sure=False), entry(first)])
        )
        self.assertEqual(got["confirmed right"], 1)

    def test_any_number_confirmed_on_a_trend_without_labels_is_wrong(self):
        p = kind("trend")
        got = self.grade(p, reading(p["panels"][0], levels=[entry("20"), entry("15", sure=False)]))
        self.assertEqual((got["confirmed wrong"], got["open wrong"], got["labels"]), (1, 1, 0))

    def test_a_number_on_the_other_panel_is_misplaced(self):
        p = kind("two charts")
        a, b = map(reading, p["panels"])
        self.assertEqual(
            self.grade(p, b, a)["confirmed right"], self.grade(p, a, b)["labels"]
        )  # any order
        only_there = next(x for x in b["levels"] if x["value"] not in p["panels"][0]["labels"])
        b["levels"].remove(only_there)
        a["levels"].append(only_there)
        got = self.grade(p, a, b)
        self.assertEqual((got["confirmed misplaced"], got["confirmed wrong"]), (1, 0))

    def test_one_chart_given_as_two(self):
        p = kind("labelled")
        a = reading(p["panels"][0])
        b = reading(p["panels"][0], levels=a["levels"][:2])
        a["levels"] = a["levels"][2:]
        got = self.grade(p, a, b)
        self.assertEqual(
            (got["panels found"], got["charts"], got["confirmed misplaced"]), (1, 2, 2)
        )

    def test_an_unrelated_chart_is_no_panel(self):
        p = kind("trend")
        got = self.grade(p, reading(p["panels"][0], shows="Gold price", symbol="XAU"))
        self.assertEqual((got["panels found"], got["facts right"], got["facts given"]), (0, 0, 5))

    def test_wrong_and_blank_facts(self):
        p = kind("trend")
        c = reading(p["panels"][0], first_year="1999", source="", direction="up")
        got = self.grade(p, c)
        self.assertEqual((got["facts given"], got["facts right"], got["needed facts"]), (4, 3, 5))
        self.assertEqual((got["direction due blank"], got["direction blank"]), (1, 0))

    def test_exact_interval(self):
        self.assertEqual([round(x, 4) for x in score.exact(0, 10)], [0.0, 0.3085])
        self.assertEqual([round(x, 4) for x in score.exact(8, 10)], [0.4439, 0.9748])
        self.assertEqual([round(x, 4) for x in score.exact(10, 10)], [0.6915, 1.0])
        self.assertEqual(score.exact(0, 0), (0.0, 1.0))

    def test_errors_in_one_picture_widen_the_interval(self):
        """Ten mistakes in one picture say less about the next picture than ten numbers taken alone."""
        clustered = [(10, 10)] * 19 + [(0, 10)]
        low, high = score.resampled(clustered)
        alone = score.wilson(190, 200)
        self.assertLess(low, alone[0])
        self.assertEqual((low, high), score.resampled(clustered))  # the same every time
        self.assertIsNone(score.resampled([(5, 5), (3, 3), (0, 0)]))


class Building(unittest.TestCase):
    def test_footnote_numbers_are_not_part_of_a_value(self):
        t = ET.fromstring(
            "<table><tr><td>Men<sup>2</sup></td><td><sup>1</sup>58.2 (0.7)</td><td>3,628,934</td></tr></table>"
        )
        rows = external_build.cells(t)
        self.assertEqual(rows[0][0], "Men")
        self.assertEqual(
            external_build.in_table(rows), {"58.2": 1, "0.7": 1, "3,628,934": 1, "3.629": 1}
        )

    def test_only_the_figure_is_searched(self):
        lines = [(1.0, "Text 9.9"), (2.0, "Figure 1. Rates, 2024"), (3.0, "58.2"), (4.0, "1 Significant (p < 0.05)."),
                 (5.0, "NOTES: 7.7"), (6.0, "SOURCE: X")]  # fmt: skip
        self.assertEqual(external_build.in_figure([lines], 1), ["58.2"])
        self.assertIsNone(external_build.in_figure([lines], 2))
        self.assertIsNone(external_build.in_figure([lines[:3]], 1))

    def test_periods(self):
        got = external_build.periods
        self.assertEqual(
            got("Rates: United States, 2023 and 2024", [], False), (["2023"], ["2024"])
        )
        both = ["2021", "2023"]
        self.assertEqual(
            got("Rates: United States, August 2021\u2013August 2023", [], False), (both, both)
        )
        rows = [
            ["Year", "Rate"],
            ["2013\u20132014", "1.0"],
            ["August 2021\u2013August 2023", "2.0"],
        ]
        self.assertEqual(got("", rows, True), (["2013", "2014"], both))


class Files(unittest.TestCase):
    """Fetching and a whole run, on drawn pictures and with a stand-in for Claude."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d)
        self.set = {"pictures": [kind("trend"), kind("labelled"), kind("two charts")]}
        self.archive = os.path.join(self.d, "a.tar.gz")
        with tarfile.open(self.archive, "w:gz") as t:
            for n, f in enumerate(f for p in self.set["pictures"] for f in p["panels"]):
                b = io.BytesIO()
                drawing(n, (500, 300)).save(b, "JPEG")
                f["sha256"] = hashlib.sha256(b.getvalue()).hexdigest()
                info = tarfile.TarInfo("x/" + f["file"])
                info.size = len(b.getvalue())
                t.addfile(info, io.BytesIO(b.getvalue()))
        self.pictures = os.path.join(self.d, "pictures")

    def test_fetch_checks_every_picture(self):
        external.fetch(self.set, self.pictures, self.archive)
        self.assertEqual(len(os.listdir(self.pictures)), 4)
        with (
            open(self.archive, "rb") as fh,
            mock.patch("urllib.request.urlopen", lambda *a, **k: fh),
        ):
            external.fetch(self.set, self.pictures)
        page = Image.open(io.BytesIO(external.picture(self.set["pictures"][2], self.pictures)))
        self.assertGreaterEqual(page.height, 2 * 300 + external.GAP)
        other = copy.deepcopy(self.set)
        other["pictures"][0]["panels"][0]["sha256"] = "0"
        with self.assertRaisesRegex(SystemExit, "not the picture"):
            external.fetch(other, self.pictures, self.archive)
        with self.assertRaisesRegex(SystemExit, "not the picture"):
            external.picture(other["pictures"][0], self.pictures)
        other["pictures"][0]["panels"][0]["file"] = "none.jpg"
        with self.assertRaisesRegex(SystemExit, "not in the archive"):
            external.fetch(other, self.pictures, self.archive)

    def test_a_title_is_drawn_only_if_the_file_has_none(self):
        external.fetch(self.set, self.pictures, self.archive)
        p = self.set["pictures"][2]
        heights = []
        for shown in (True, False):
            for f in p["panels"]:
                f["shows_title"] = shown
            heights.append(Image.open(io.BytesIO(external.picture(p, self.pictures))).height)
        self.assertEqual(heights[0], 2 * 300 + external.GAP)
        self.assertGreater(heights[1], heights[0])

    def test_a_run_uses_the_real_pipeline_and_can_be_continued(self):
        external.fetch(self.set, self.pictures, self.archive)
        folder = os.path.join(self.d, "workspace")

        def claude(model, images, text, answer, *rest):
            facts = {"model": f"claude-{model}-5", "claude_code": "9.9", "tokens": {}}
            if "thumbnails" in text:
                n = int(text.split("sheet of ")[1].split()[0])
                return {"items": [{"number": i + 1, "label": "chart"} for i in range(n)]}, facts
            if broken and model == "sonnet":
                raise errors.ReaderError("x")
            return {"is_chart": False, "charts": [], "sender_says": ""}, facts

        with redirect_stdout(io.StringIO()) as out, mock.patch("email_charts.pipeline.BACKOFF", 0):
            broken = True
            self.assertIsNone(external.live(self.set, self.pictures, folder, claude))
            broken = False
            results, answers = external.live(self.set, self.pictures, folder, claude)
            other = copy.deepcopy(self.set)
            other["pictures"][0]["panels"][0]["title"] = "x"
            with self.assertRaisesRegex(SystemExit, "Use another"):
                external.live(other, self.pictures, folder, claude)
        self.assertIn("not finished", out.getvalue())
        self.assertEqual([r["charts"] for r in results], [[]] * 3)
        self.assertEqual({a["sorted"] for a in answers.values()}, {"chart"})
        self.assertEqual(
            answers[self.set["pictures"][0]["id"]]["models"], ["claude-opus-5", "claude-sonnet-5"]
        )

    def test_nothing_is_sent_without_the_flag(self):
        with (
            mock.patch.object(sys, "argv", ["x", "--live", self.pictures]),
            redirect_stdout(io.StringIO()) as out,
        ):
            with mock.patch.object(external, "live", side_effect=AssertionError):
                self.assertEqual(external.main(), 2)
        self.assertIn("uses your Claude plan", out.getvalue())

    def test_a_finished_run_is_saved_and_judged(self):
        out, answers = os.path.join(self.d, "r.json"), os.path.join(self.d, "a.json")
        args = [
            "x",
            "--live",
            "x",
            "--json",
            out,
            "--answers",
            answers,
            "--yes-use-my-claude-account",
        ]
        nothing = [{"charts": [], "sorted": "chart"}] * len(PICTURES)
        with (
            mock.patch.object(sys, "argv", args),
            mock.patch.object(external, "live", lambda *a: (nothing, {})),
            mock.patch.object(run, "_answered", lambda folder: {}),
            mock.patch("email_charts.reader.preflight"),
            redirect_stdout(io.StringIO()) as said,
        ):
            self.assertEqual(external.main(), run.EXIT_NOT_MET)
        self.assertIn("NOT MET confirmed numbers right", said.getvalue())
        with open(out, encoding="utf-8") as fh:
            self.assertFalse(json.load(fh)["criteria"]["labels confirmed right"]["met"])


if __name__ == "__main__":
    unittest.main()
