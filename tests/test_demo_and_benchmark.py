"""End to end: the demo, the benchmark and the leak guard do what the documentation says."""

import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from PIL import Image

from benchmark import charts, roles, run, score, simulate
from email_charts.errors import ReaderError
from tests.support import Claude

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def program(*args):
    p = subprocess.run(
        [sys.executable, *args],
        capture_output=True,
        cwd=HERE,
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    return p.returncode, p.stdout.decode("utf-8").replace("\r\n", "\n"), p.stderr.decode("utf-8")


class Demo(unittest.TestCase):
    def test_its_output_is_the_one_in_the_documentation(self):
        code, out, err = program(os.path.join("examples", "demo.py"))
        self.assertEqual((code, err), (0, ""))
        with open(os.path.join(HERE, "docs", "demo.txt"), encoding="utf-8") as fh:
            want = fh.read()
        # Fonts are drawn a little differently by other Pillow versions, which changes image names.
        self.assertEqual(
            re.sub(r"\b[0-9a-f]{12,16}\b", "#", out), re.sub(r"\b[0-9a-f]{12,16}\b", "#", want)
        )


class Charts(unittest.TestCase):
    def test_the_holdout_set_is_the_locked_one(self):
        self.assertEqual(charts.checksum("holdout"), charts.locked())

    def test_the_two_sets_share_nothing(self):
        dev, hold = (
            {p.symbol for i in charts.items(s) for p in i.panels} for s in ("dev", "holdout")
        )
        self.assertFalse(dev & hold)

    def test_every_category_can_be_drawn(self):
        for c in charts.CATEGORIES:
            data = charts.render(charts.item("dev", c, 0))
            self.assertEqual(data, charts.render(charts.item("dev", c, 0)))
            with Image.open(io.BytesIO(data)) as im:
                self.assertGreater(min(im.size), 100)


class Scoring(unittest.TestCase):
    def setUp(self):
        def panel(symbol, *labels):
            return charts.Panel(
                symbol,
                "Daily",
                "2026-01-01",
                "2024",
                "2026",
                "up",
                [charts.Label(*x) for x in labels],
            )

        self.it = charts.Item("x", "two panels", True, [
            panel("AAAA", ("1,234.50", "line", 0.5)), panel("BBBB", ("7.25", "cursor", 0.5))])  # fmt: skip

    def grade(self, *entries, **facts):
        by = {}
        for symbol, value, what, sure in entries:
            by.setdefault(symbol, []).append({"value": value, "what": what, "sure": sure})
        r = {"charts": [{"symbol": s, "levels": v, **facts} for s, v in by.items()]}
        return score.grade(self.it, r, roles.role)

    def test_right_misplaced_and_wrong(self):
        c = self.grade(("AAAA", "1234.50", "tag", True), ("BBBB", "7.25", "cursor readout", True))
        self.assertEqual(c["confirmed right"], 2)
        c = self.grade(("BBBB", "1,234.50", "line", True), ("AAAA", "9.99", "line", True))
        self.assertEqual((c["confirmed misplaced"], c["confirmed wrong"]), (1, 1))
        self.assertEqual(self.grade(("BBBB", "7.25", "last price", True))["confirmed misplaced"], 1)

    def test_a_label_counts_once_and_confirmed_entries_come_first(self):
        c = self.grade(("AAAA", "1234.50", "line", False), ("AAAA", "1234.50", "line", True))
        self.assertEqual((c["confirmed right"], c["open misplaced"]), (1, 1))

    def test_every_listed_number_is_in_a_denominator(self):
        c = self.grade(("AAAA", "1", "line", True), ("AAAA", "2", "line", False))
        m = score.metrics(c)
        self.assertEqual(m["confirmed numbers right"]["of"], 1)
        self.assertEqual(m["listed but not confirmed"]["of"], 2)
        self.assertEqual(m["labels listed right"]["of"], 2)

    def test_commas_that_are_not_thousands(self):
        self.assertEqual(score.plain("1,234,567.50"), "1234567.50")
        self.assertNotEqual(score.plain("1,50"), "150")

    def test_leaving_facts_blank_shows(self):
        c = Counter({"facts": 1, "facts right": 1, "facts left blank": 99, "true facts": 100})
        m = score.metrics(c)
        self.assertEqual(m["true facts given right"]["share"], 0.01)
        self.assertEqual(m["facts left blank"]["good"], 99)

    def test_facts_and_pictures(self):
        c = self.grade(
            ("AAAA", "1", "line", True), timeframe="Weekly", chart_date="2026-01-01", direction=""
        )
        self.assertEqual((c["facts"], c["facts right"], c["facts left blank"]), (3, 2, 3))
        nothing = charts.Item("y", "not a chart", False, [])
        self.assertEqual(score.grade(nothing, {"charts": []}, roles.role)["no chart"], 1)
        self.assertEqual(score.grade(self.it, {"charts": []}, roles.role)["picture missed"], 1)

    def test_the_printed_words_belong_to_the_number(self):
        last, cursor = (
            charts.Label("882.56", "last price", 0.1),
            charts.Label("1,052.29", "cursor", 0.2),
        )
        for label, value, right in (
            (last, "Last 882.56", True), (last, "882.56", True), (last, "Last 882.58", False),
            (last, "Cursor: 882.56", False), (cursor, "Cursor: 1,052.29", True), (cursor, "1052.29", True),
        ):  # fmt: skip
            self.assertEqual(score.matches(label, value), right, value)

    def test_every_drawn_label_can_be_read(self):
        """No two on top of each other, so each has a right answer."""
        for it in charts.items("dev") + [charts.item("spare", "two ladders", n) for n in range(40)]:
            for p in it.panels:
                ys = sorted(x.y for x in p.labels)
                self.assertGreaterEqual(
                    min(b - a for a, b in zip(ys, ys[1:], strict=False)), 0.0279, it.id
                )

    def test_intervals(self):
        low, high = score.wilson(196, 197)
        self.assertAlmostEqual(low, 0.972, 3)
        self.assertAlmostEqual(high, 0.999, 3)
        self.assertEqual(score.wilson(0, 0), (0.0, 1.0))


class Benchmark(unittest.TestCase):
    def test_the_rules_keep_false_confirmations_down_without_giving_up(self):
        """A floor under both, so neither can be bought with the other."""
        m = run.run("dev")["all"]
        self.assertGreaterEqual(m["confirmed numbers right"]["share"], 0.97)
        self.assertGreaterEqual(m["labels confirmed right"]["share"], 0.72)

    def test_simulated_readers_rarely_see_a_chart_in_plain_text(self):
        pages = [charts.item("rates", "not a chart", n) for n in range(300)]
        share = sum(simulate.read(p, "opus")["is_chart"] for p in pages) / len(pages)
        self.assertLess(share, 0.06)

    def test_simulated_readers_repeat_themselves(self):
        it = charts.item("dev", "two panels", 1)
        self.assertEqual(simulate.read(it, "opus"), simulate.read(it, "opus"))
        self.assertNotEqual(simulate.read(it, "opus"), simulate.read(it, "sonnet"))

    def test_nothing_live_without_a_clear_yes(self):
        out = io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["x", "--live"]),
            mock.patch("subprocess.run", side_effect=AssertionError("a request was made")),
            redirect_stdout(out),
        ):
            self.assertEqual(run.main(), 2)
        self.assertIn("uses your Claude plan", out.getvalue())

    def test_a_live_run_goes_through_the_real_pipeline_and_can_be_continued(self):
        todo = run.chosen("dev", 1)
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()) as out:
            broken = Claude(fail={("read", "sonnet"): ReaderError("x")})
            self.assertIsNone(run.live(todo[:3], d, broken))
            again = Claude()
            results = run.live(todo[:3], d, again)
            who = run._answered(d)
            with self.assertRaisesRegex(SystemExit, "another --folder"):
                run.live(todo[:2], d, again)
            with mock.patch.object(run, "MODELS", ("opus", "haiku")):
                with self.assertRaisesRegex(SystemExit, "another --folder"):
                    run.live(todo[:3], d, again)
            with mock.patch.object(run, "_code", lambda: "changed"):
                with self.assertRaisesRegex(SystemExit, "another --folder"):
                    run.live(todo[:3], d, again)
            os.unlink(os.path.join(d, "images", sorted(os.listdir(os.path.join(d, "images")))[0]))
            self.assertEqual(run.live(todo[:3], d, again), results)  # a lost picture is drawn again
            with mock.patch.object(charts, "render", lambda it: it.id.encode()):
                with self.assertRaisesRegex(SystemExit, "another --folder"):
                    run.live(todo[:3], d, again)
        self.assertEqual({r["sorted"] for r in results}, {"chart"})
        self.assertIn("not finished", out.getvalue())
        asked = {"opus -> opus-1": 3, "sonnet -> sonnet-1": 3}
        self.assertEqual(who["requests by model asked for -> model that answered"], asked)
        self.assertEqual(who["pictures sorted by"], {"haiku -> haiku-1": 3})
        self.assertEqual((who["claude_code"], who["second look"]), (["9.9"], {"not needed": 3}))
        self.assertEqual(
            {m for k, m in again.calls if k == "read"}, {"sonnet"}
        )  # not paid for twice
        self.assertEqual(len(results), 3)
        got = run.graded(todo[:3], results)["all"]
        self.assertEqual(
            got["labels confirmed right"]["good"], 0
        )  # the stand-in doesn't know the answers

    def test_one_name_answered_by_two_models_is_no_result(self):
        class Changing(Claude):
            def __call__(self, model, *args, **kw):
                answer, facts = super().__call__(model, *args, **kw)
                return answer, {**facts, "model": f"{model}-{1 + (self.count('read') > 2)}"}

        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(SystemExit, "more than one model"):
                run.live(run.chosen("dev", 1)[:3], d, Changing())

    def test_a_live_run_that_misses_a_criterion_says_so(self):
        nothing = [{"charts": [], "sorted": "not_chart"}] * len(charts.items("holdout"))
        with (
            mock.patch.object(sys, "argv", ["x", "--live", "--split", "holdout", "--yes-use-my-claude-account"]),
            mock.patch.object(run, "live", lambda todo, folder: nothing),
            mock.patch("email_charts.reader.preflight"),
            redirect_stdout(io.StringIO()) as out,
        ):  # fmt: skip
            self.assertEqual(run.main(), run.EXIT_NOT_MET)
        self.assertIn("NOT MET confirmed numbers right", out.getvalue())

    def test_wrong_options(self):
        for args in (["--limit", "-1"], ["--live", "--compare", "x"], ["--compare", "nosuch", "--limit", "1"]):  # fmt: skip
            with (
                mock.patch.object(sys, "argv", ["x", *args]),
                redirect_stderr(io.StringIO()),
                redirect_stdout(io.StringIO()),
            ):
                with self.assertRaises(SystemExit):
                    run.main()

    def test_a_changed_holdout_set_is_refused(self):
        with (
            mock.patch.object(sys, "argv", ["x"]),
            mock.patch.object(charts, "locked", lambda: "other"),
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(run.main(), 1)

    def test_metrics_of_nothing(self):
        self.assertIsNone(score.metrics(Counter())["confirmed numbers right"]["share"])


class LeakGuard(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "leak_guard", os.path.join(HERE, "scripts", "leak_guard.py")
        )
        self.guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.guard)

    def kinds(self, text, words=()):
        return [k for _, k in self.guard.problems(text.encode(), list(words))]

    def test_it_finds_what_it_should(self):
        # Put together here so that this file does not trip the guard itself.
        for text, kind in (
            ("GOCSPX" + "-" + "a" * 24, "Google client secret"),
            ("ya29" + "." + "a" * 30, "Google sign-in token"),
            ("sk" + "-" + "a" * 30, "API key"),
            ("ghp" + "_" + "a" * 36, "GitHub token"),
            ("/Us" + "ers/somebody/x", "home folder"),
            ("someone" + "@" + "gmail.com", "email address"),
            ("18" + "c0ffee" * 2 + "ab", "Gmail message id"),
        ):
            self.assertIn(kind, self.kinds(text), kind)
        self.assertEqual(self.kinds("The Fund says", ["fund"]), ["private word"])
        self.assertEqual(self.kinds("a\0b"), ["binary file"])

    def test_it_lets_examples_through(self):
        self.assertEqual(self.kinds("news@example.com and 1,234.50 at https://example.com"), [])

    def test_history_covers_old_names_tags_and_file_names(self):
        address = "someone" + "@" + "gmail.com"
        with tempfile.TemporaryDirectory() as d:

            def git(*args):
                who = [
                    "user.name=x",
                    "user.email=x@example.com",
                    "tag.gpgsign=false",
                    "commit.gpgsign=false",
                ]
                settings = [x for w in who for x in ("-c", w)]
                subprocess.run(["git", *settings, *args], cwd=d, check=True, capture_output=True)

            git("init", "-q")
            for name in ("emails.jsonl", "ok.txt"):
                with open(os.path.join(d, name), "w") as fh:
                    fh.write(name)
            git("add", "-f", ".")
            git("commit", "-qm", "one")
            git("mv", "emails.jsonl", "notes.txt")
            git("mv", "ok.txt", address + ".txt")
            git("commit", "-qm", "two")
            git("tag", "-a", "v1", "-m", "for " + address)
            p = subprocess.run(
                [sys.executable, os.path.join(HERE, "scripts", "leak_guard.py"), "--history"],
                cwd=d,
                capture_output=True,
                text=True,
            )
        self.assertEqual(p.returncode, 1)
        for part in ("emails.jsonl: a kind of file", "order: email address", "tags, line"):
            self.assertIn(part, p.stdout)

    def test_private_kinds_of_files(self):
        for name in (
            "config.toml",
            "a/token.json",
            "workspace/x",
            "x/chart.PNG",
            "reads.jsonl",
            ".env",
            "x/results/2026-01.md",
            "x/run.json",
            "x/workspace.json",
        ):
            self.assertTrue(self.guard.NAMES.search(name), name)
        for name in ("config.example.toml", "email_charts/workspace.py", "README.md"):
            self.assertFalse(self.guard.NAMES.search(name), name)


if __name__ == "__main__":
    unittest.main()
