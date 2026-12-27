"""The second external set: that it is locked and new, that its scoring catches mistakes, and that the published numbers
follow from the published answers. No network, no account, no pictures."""

import copy
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from contextlib import redirect_stdout
from unittest import mock

from PIL import Image

from benchmark import external, external2, external2_build, external_score, run
from benchmark import external2_score as score
from email_charts import pipeline, workspace
from tests.support import picture as drawing
from tests.test_external import entry, result

SET = external.load(external2.SET)
PICTURES = SET["pictures"]
PANELS = [f for p in PICTURES for f in p["panels"]]


def reading(panel, **changes):
    """A perfect answer for one panel."""
    trend = not panel["labels"]
    return {
        "symbol": "",
        "shows": panel["title"],
        "source": panel["sources"][0],
        "chart_date": panel["last_year"][-1],
        "first_year": panel["first_year"][0] if trend else "",
        "last_year": panel["last_year"][-1] if trend else "",
        "direction": "",
        "levels": [entry(v) for v in panel["labels"]],
        **changes,
    }


def kind(name):
    return next(copy.deepcopy(p) for p in PICTURES if p["category"].startswith(name))


class TheSet(unittest.TestCase):
    def test_set_and_rules_are_the_locked_ones(self):
        lock = external.load(external2.LOCK)
        self.assertEqual(external.checksum(SET), lock["set_sha256"])
        self.assertEqual(external2.rules(), lock["rules_sha256"])
        external2.check_lock()
        with mock.patch.object(external2, "rules", lambda: "other"):
            with self.assertRaisesRegex(SystemExit, "changed since it was locked"):
                external2.check_lock()

    def test_the_thresholds_are_the_seven_of_the_first_set(self):
        self.assertEqual(score.CRITERIA, external_score.CRITERIA)
        self.assertEqual(len(score.CRITERIA), 7)

    def test_the_first_set_is_scored_as_before(self):
        self.assertIsNot(score.rules, external_score)
        self.assertIn("direction left blank where it should be", external_score.MEASURES)
        self.assertEqual(external_score.facts.__module__, "benchmark.external_score")

    def test_nothing_is_in_both_sets(self):
        old = [f for p in external.load()["pictures"] for f in p["panels"]]
        self.assertFalse({f["sha256"] for f in old} & {f["sha256"] for f in PANELS})
        self.assertFalse({f["brief"] for f in old} & {f["report"] for f in PANELS})
        for f in PANELS:
            for g in old:
                self.assertLess(external2_build.alike(f, g), external2_build.SAME, f["title"])

    def test_size_publishers_and_independence(self):
        self.assertEqual((len(PICTURES), len(PANELS)), (44, 50))
        self.assertEqual(len({f["sha256"] for f in PANELS}), 50)
        self.assertEqual(len({p["panels"][0]["report"] for p in PICTURES}), 44)
        self.assertTrue(all(len({f["report"] for f in p["panels"]}) == 1 for p in PICTURES))
        self.assertEqual({f["licence"] for f in PANELS}, {"public domain", "CC BY 4.0"})
        self.assertLessEqual({"hcup", "owid"}, {p["series"] for p in PICTURES})

    def test_the_choice_follows_from_the_rule(self):
        got = external2_build.choose(copy.deepcopy(SET["candidates"]))
        self.assertEqual([p["id"] for p in got], [p["id"] for p in PICTURES])
        with self.assertRaisesRegex(SystemExit, "too few"):
            external2_build.choose(SET["candidates"][:9])


class Scoring(unittest.TestCase):
    def test_perfect_and_empty_answers(self):
        summary = score.summarise(PICTURES, [result(*map(reading, p["panels"])) for p in PICTURES])
        for name in score.CRITERIA:
            self.assertEqual(summary["all"][name]["share"], 1, name)
        nothing = [{"charts": [], "sorted": "not_chart"}] * len(PICTURES)
        judged = score.judged(score.summarise(PICTURES, nothing))
        self.assertFalse(any(c["met"] for c in judged.values()))

    def test_every_source_a_panel_names_is_right_and_others_are_wrong(self):
        for f in PANELS:
            for name in f["sources"]:
                self.assertTrue(score.facts(reading(f, source=name.upper()), f)["source"])
            self.assertFalse(score.facts(reading(f, source="Bloomberg"), f)["source"])
            self.assertIsNone(score.facts(reading(f, source=""), f)["source"])

    def test_a_footnote_read_as_a_digit_is_wrong(self):
        p = kind("footnotes")
        c = reading(p["panels"][0])
        c["levels"][0] = entry("1" + c["levels"][0]["value"])
        got = score.grade(p, result(c))
        self.assertEqual((got["confirmed wrong"], got["confirmed right"]), (1, got["labels"] - 1))

    def test_numbers_on_the_wrong_one_of_two_charts_are_misplaced(self):
        p = kind("two charts")
        a, b = map(reading, p["panels"])
        moved = next(x for x in b["levels"] if x["value"] not in p["panels"][0]["labels"])
        b["levels"].remove(moved)
        a["levels"].append(moved)
        self.assertEqual(score.grade(p, result(a, b))["confirmed misplaced"], 1)


class Published(unittest.TestCase):
    def setUp(self):
        folder = os.path.join(external.HERE, "results")
        self.published = external.load(os.path.join(folder, "external2.json"))
        self.answers = external.load(os.path.join(folder, "external2-answers.json"))
        self.assertEqual(list(self.answers), [p["id"] for p in PICTURES])

    def test_the_answers_give_the_published_numbers(self):
        nothing = {"charts": []}  # for the one picture whose result the program could not save
        results = [
            {**a.get("result", nothing), "sorted": a["sorted"]} for a in self.answers.values()
        ]
        self.assertEqual(sum("not_saved" in a for a in self.answers.values()), 1)
        again = json.loads(json.dumps(score.summarise(PICTURES, results)))
        self.assertEqual(again, self.published["result"])
        self.assertEqual(json.loads(json.dumps(score.judged(again))), self.published["criteria"])
        missed = [k for k, c in self.published["criteria"].items() if not c["met"]]
        self.assertEqual(missed, ["labels confirmed right"])  # and it says so

    def test_it_was_run_on_the_locked_set_rules_and_program(self):
        lock = external.load(external2.LOCK)
        for mine, locked in (
            ("set", "set_sha256"),
            ("rules", "rules_sha256"),
            ("code", "code_sha256"),
        ):
            self.assertEqual(self.published[mine], lock[locked])
        self.assertIs(self.published["code_is_the_locked_one"], True)
        self.assertRegex(self.published["commit"], "^[0-9a-f]{40}$")  # no uncommitted change

    def test_the_documents_give_the_published_numbers(self):
        got = self.published["result"]["all"]
        for name in ("README.md", "CHANGELOG.md", os.path.join("docs", "external-validation-2.md")):
            with open(os.path.join(os.path.dirname(external.HERE), name), encoding="utf-8") as fh:
                said = fh.read()
            for m in ("confirmed numbers right", "labels confirmed right"):
                self.assertIn(f"{got[m]['good']} of {got[m]['of']} (", said, name)

    def test_what_the_repair_of_the_crash_changes(self):
        """No blind result: the same answers, with the one refused picture as 0.2.2 saves it."""
        results = []
        for a in self.answers.values():
            r = a.get("result") or pipeline.combine(*a["readings"])
            results.append({**r, "sorted": a["sorted"]})
        got = score.summarise(PICTURES, results)["all"]
        self.assertEqual(
            [
                (got[m]["good"], got[m]["of"])
                for m in ("confirmed numbers right", "labels confirmed right")
            ],
            [(426, 432), (426, 617)],
        )


class Building(unittest.TestCase):
    def test_an_axis_is_told_from_whole_number_values(self):
        self.assertTrue(external2_build.even([0, 10, 20, 30]))
        self.assertTrue(external2_build.even([-10, 0, 10]))
        for ns in ([0, 10, 20, 35], [10, 20, 30], [0, 10, 10, 20]):
            self.assertFalse(external2_build.even(ns), ns)
        got = external2_build.whole(["0 10 20", "45%", "65 and older", "2013", "1", "9.7"], {"1"})
        self.assertEqual(got, [0, 10, 20, 45])

    def test_a_figure_needs_every_number_in_the_published_data(self):
        def fig(alt):
            return ET.fromstring(
                f"<fig><label>Figure 1</label><caption><title>Rate<fn>Note a</fn> of visits, 2013</title></caption>"
                f"<alt-text>{alt}</alt-text></fig>"
            )

        line = external2_build.Line
        texts = ["Figure 1. Rate", "58.2 7.1", "3.0", "0 20 40", "Notes: 9.9", "Source: X", "2013"]
        book = [[line(0, 10 * n, 10 * n + 9, t) for n, t in enumerate(texts)]]
        got = external2_build.figure("hcup", "sb1", fig("A, 58.2; B, 7.1; C, 3.0"), {}, book)
        self.assertEqual((got["kind"], got["labels"]), ("labelled", ["3.0", "7.1", "58.2"]))
        self.assertEqual((got["title"], got["bottom"]), ("Rate of visits, 2013", 69))
        got = external2_build.figure("hcup", "sb1", fig("A, 58.2; B, 7.1"), {}, book)
        self.assertIn("does not have", got["why_not"])
        book[0][3] = line(0, 30, 39, "0 20 45")
        got = external2_build.figure("hcup", "sb1", fig("A, 58.2; B, 7.1; C, 3.0"), {}, book)
        self.assertIn("whole numbers", got["why_not"])

    def test_our_world_in_data(self):
        def made(values="A,,2019,9.71\nB,,2019,14\nC,,2019,0.5\n", stamp="CC BY", year="2019"):
            texts = [
                f"Deaths {year}",
                "9.7%",
                "14%",
                "0.5%",
                "Data source: WHO and Big Survey (2020)",
            ]
            svg = "".join(f"<text>{t}</text>" for t in [*texts, f"X.org | {stamp}"])
            for ext, data in {
                "json": json.dumps({"title": "Deaths", "chartTypes": ["DiscreteBar"]}),
                "svg": svg, "png": "x", "csv": "Entity,Code,Year,Share\n" + values,
            }.items():  # fmt: skip
                with open(os.path.join(d, "a." + ext), "w", encoding="utf-8") as fh:
                    fh.write(data)
            return external2_build.owid(d, "a")

        with tempfile.TemporaryDirectory() as d:
            got = made()
            self.assertEqual((got["kind"], got["labels"]), ("labelled", ["0.5", "9.7", "14"]))
            self.assertIn("big survey", got["sources"])
            for change, why in (
                ({"values": "A,,2019,9.9\nB,,2019,14\nC,,2019,0.5\n"}, "does not have"),
                ({"values": "A,,2019,9.7\nB,,2019,14\n"}, "not one printed value"),
                ({"values": "A,,2018,9.7\nB,,2019,14\nC,,2019,0.5\n"}, "several measures or years"),
                ({"stamp": "no"}, "CC BY"),
                ({"year": "today"}, "not printed beside"),
            ):
                self.assertIn(why, made(**change)["why_not"])


class Files(unittest.TestCase):
    """Fetching and a whole run, on drawn pictures and with a stand-in for Claude."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d)
        self.set = {"pictures": [kind("trend"), kind("two charts")]}
        self.archive = os.path.join(self.d, "a.zip")
        with zipfile.ZipFile(self.archive, "w") as z:
            for n, f in enumerate(f for p in self.set["pictures"] for f in p["panels"]):
                b = io.BytesIO()
                drawing(n, (500, 300)).save(b, "PNG")
                f["sha256"] = hashlib.sha256(b.getvalue()).hexdigest()
                z.writestr(f["file"], b.getvalue())
        self.pictures = os.path.join(self.d, "pictures")

    def test_fetch_checks_every_picture(self):
        external2.fetch(self.set, self.pictures, self.archive)
        with (
            open(self.archive, "rb") as fh,
            mock.patch("urllib.request.urlopen", lambda *a, **k: fh),
        ):
            external2.fetch(self.set, self.pictures)
        page = Image.open(io.BytesIO(external2.picture(self.set["pictures"][1], self.pictures)))
        self.assertEqual(page.height, 2 * 300 + external.GAP)
        other = copy.deepcopy(self.set)
        other["pictures"][0]["panels"][0]["sha256"] = "0"
        with self.assertRaisesRegex(SystemExit, "not the picture"):
            external2.fetch(other, self.pictures, self.archive)
        with self.assertRaisesRegex(SystemExit, "not the picture"):
            external2.picture(other["pictures"][0], self.pictures)
        other["pictures"][0]["panels"][0]["file"] = "none.png"
        with self.assertRaisesRegex(SystemExit, "not in the archive"):
            external2.fetch(other, self.pictures, self.archive)

    def test_a_run_uses_the_real_pipeline(self):
        external2.fetch(self.set, self.pictures, self.archive)

        def claude(model, images, text, answer, *rest):
            facts = {"model": f"claude-{model}-5", "claude_code": "9.9", "tokens": {}}
            if "thumbnails" in text:
                n = int(text.split("sheet of ")[1].split()[0])
                return {"items": [{"number": i + 1, "label": "chart"} for i in range(n)]}, facts
            return {"is_chart": False, "charts": [], "sender_says": ""}, facts

        folder = os.path.join(self.d, "workspace")
        with redirect_stdout(io.StringIO()):
            results, answers = external2.live(self.set, self.pictures, folder, claude)
        self.assertEqual([r["charts"] for r in results], [[], []])
        self.assertTrue(all(n.endswith(".png") for n in os.listdir(os.path.join(folder, "images"))))
        self.assertEqual(
            external.load(os.path.join(folder, "benchmark.json"))["rules"], external2.rules()
        )

    def test_a_result_the_program_cannot_save_counts_as_nothing_found(self):
        external2.fetch(self.set, self.pictures, self.archive)
        blank = {"is_chart": False, "charts": [], "sender_says": ""}

        def claude(model, images, text, answer, *rest):
            facts = {"model": f"claude-{model}-5", "claude_code": "9.9", "tokens": {}}
            if "thumbnails" in text:
                return {"items": [{"number": i + 1, "label": "chart"} for i in range(2)]}, facts
            return blank, facts

        real = workspace._read_ok
        folder = os.path.join(self.d, "workspace")
        first = hashlib.sha256(
            external2.picture(self.set["pictures"][0], self.pictures)
        ).hexdigest()
        with (
            redirect_stdout(io.StringIO()),
            mock.patch.dict(
                workspace.CHECKS,
                {"reads.jsonl": lambda r: real(r) and not r["file"].startswith(first)},
            ),
        ):
            results, answers = external2.live(self.set, self.pictures, folder, claude)
        self.assertEqual(results[0], {"charts": [], "sorted": "chart"})
        a, b = answers.values()
        self.assertEqual(
            (a["readings"], "not_saved" in a, "result" in a), ([blank] * 2, True, False)
        )
        self.assertEqual(("not_saved" in b, "result" in b), (False, True))

    def test_nothing_is_sent_without_the_flag(self):
        with (
            mock.patch.object(sys, "argv", ["x", "--live", self.pictures]),
            mock.patch.object(external, "live", side_effect=AssertionError),
            redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(external2.main(), 2)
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
            mock.patch.object(external2, "live", lambda *a: (nothing, {})),
            mock.patch.object(run, "_answered", lambda folder: {}),
            mock.patch("email_charts.reader.preflight"),
            redirect_stdout(io.StringIO()) as said,
        ):
            self.assertEqual(external2.main(), run.EXIT_NOT_MET)
        self.assertIn("NOT MET confirmed numbers right", said.getvalue())
        self.assertFalse(external.load(out)["criteria"]["labels confirmed right"]["met"])


if __name__ == "__main__":
    unittest.main()
