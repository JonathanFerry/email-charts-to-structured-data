"""The third external set: that it is locked and new, that both programs are scored alike, and that the comparison and
its limits work. No network, no account, no pictures."""

import copy
import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from unittest import mock

from benchmark import (
    external,
    external2,
    external2_score,
    external3,
    external3_build,
    external_score,
)
from benchmark import external3_score as score
from tests.support import picture as drawing
from tests.support import png
from tests.test_external import entry, result
from tests.test_external2 import reading

SET = external.load(external3.SET)
PICTURES = SET["pictures"]
PANELS = [f for p in PICTURES for f in p["panels"]]


def perfect():
    return [result(*map(reading, p["panels"])) for p in PICTURES]


def unsure(r, n):
    """The same result with only n numbers confirmed in each chart."""
    r = copy.deepcopy(r)
    for c in r["charts"]:
        for x in c["levels"][n:]:
            x["sure"] = False
    return r


def judged(new, old):
    pictures = PICTURES
    summary = score.summarise(pictures, new)
    return score.accepted(summary, score.compare(pictures, new, old), score.errors(pictures, new))


class TheSet(unittest.TestCase):
    def test_set_and_rules_are_the_locked_ones(self):
        lock = external.load(external3.LOCK)
        self.assertEqual(external.checksum(SET), lock["set_sha256"])
        self.assertEqual(external3.rules(), lock["rules_sha256"])
        external3.check_lock()
        with mock.patch.object(external3, "rules", lambda: "other"):
            with self.assertRaisesRegex(SystemExit, "changed since it was locked"):
                external3.check_lock()

    def test_the_seven_criteria_are_the_old_ones(self):
        self.assertEqual(score.CRITERIA, external_score.CRITERIA)
        self.assertEqual(score.CRITERIA, external2_score.CRITERIA)
        self.assertEqual(len(score.CRITERIA), 7)

    def test_nothing_was_used_before(self):
        earlier = [f for s in (external.load(), external.load(external2.SET)) for p in s["pictures"] for f in p["panels"]]  # fmt: skip
        self.assertFalse({f["sha256"] for f in earlier} & {f["sha256"] for f in PANELS})
        used = {f.get("report", f.get("brief")) for f in earlier} | set(external3_build.EXCLUDED)
        self.assertFalse(used & {f["report"] for f in PANELS})
        for f in PANELS:
            for g in earlier:
                self.assertLess(external3_build.old.alike(f, g), external3_build.old.SAME)

    def test_size_and_kinds(self):
        self.assertEqual((len(PICTURES), len(PANELS)), (54, 65))
        self.assertEqual(sum(len(f["labels"]) for f in PANELS), 752)
        self.assertEqual({f["licence"] for f in PANELS}, {"public domain", "CC BY 4.0"})
        self.assertEqual(sum(p["category"] == "footnotes" for p in PICTURES), 12)
        self.assertEqual(sum(len(p["panels"]) == 2 for p in PICTURES), 11)

    def test_the_choice_follows_from_the_seed(self):
        got = external3_build.choose(copy.deepcopy(SET["candidates"]))
        self.assertEqual([p["id"] for p in got], [p["id"] for p in PICTURES])


class Comparing(unittest.TestCase):
    def test_better_and_equal_are_accepted(self):
        for old in (perfect(), [unsure(r, 2) for r in perfect()]):
            self.assertTrue(all(judged(perfect(), old).values()))

    def test_worse_is_not(self):
        got = judged([unsure(r, 2) for r in perfect()], perfect())
        self.assertFalse(got["all seven criteria met"])
        self.assertFalse(got["at least 75% of labels confirmed right"])
        self.assertFalse(got["ordinary charts: no share more than 2 points below the old version"])

    def test_one_more_wrong_number_than_before_is_not_accepted(self):
        new = perfect()
        new[0]["charts"][0]["levels"].append(entry("999.9"))
        got = judged(new, perfect())
        self.assertFalse(got["confirmed numbers right: at least 97.5%, and not below the old version"])  # fmt: skip
        self.assertTrue(got["all seven criteria met"])

    def test_a_difference_comes_with_its_uncertainty(self):
        same = score.compare(PICTURES, perfect(), perfect())["all"]["labels confirmed right"]
        self.assertEqual(
            (same["difference"], same["by_picture"], same["shown"]), (0, [0, 0], False)
        )
        less = [unsure(r, 2) for r in perfect()]
        got = score.compare(PICTURES, perfect(), less)["all"]["labels confirmed right"]
        self.assertTrue(got["shown"])
        self.assertLess(got["by_picture"][0], got["difference"])
        # One picture alone decides nothing.
        one = [less[0], *perfect()[1:]]
        got = score.compare(PICTURES, perfect(), one)["all"]["labels confirmed right"]
        self.assertGreater(got["difference"], 0)
        self.assertFalse(got["shown"])

    def test_a_right_number_changed_into_a_wrong_one_is_caught(self):
        def level(value, said):
            both = [{"value": said, "what": "bar label"}] * 2
            return {**entry(value), "evidence": [{"readings": both}, {"enlarged": []}]}

        p = copy.deepcopy(PICTURES[0])
        real, joined = p["panels"][0]["labels"][0], "1" + p["panels"][0]["labels"][0]
        for value, said, want in ((real, joined, (1, 1, 0)), (real[1:], real, (1, 0, 1)), (real, real, (0, 0, 0))):  # fmt: skip
            r = result(reading(p["panels"][0], levels=[level(value, said)]))
            r["charts"][0]["levels"][0] = {**r["charts"][0]["levels"][0], "evidence": level(value, said)["evidence"]}  # fmt: skip
            c = score.changed(p, r)
            self.assertEqual((c["changed"], c["changed, now right"], c["changed, was right before"]), want)  # fmt: skip

    def test_numbers_on_the_wrong_panel(self):
        p = next(p for p in PICTURES if len(p["panels"]) == 2)
        a, b = map(reading, copy.deepcopy(p["panels"]))
        moved = next(x for x in b["levels"] if x["value"] not in p["panels"][0]["labels"])
        b["levels"].remove(moved)
        a["levels"].append(moved)
        got = score.errors([p], [result(a, b)])
        self.assertEqual(got["confirmed on the wrong panel"], 1)
        self.assertEqual(got["charts with a wrong confirmed number"], 1)


class Published(unittest.TestCase):
    def setUp(self):
        self.published = external.load(os.path.join(external3.RESULTS, "external3.json"))
        self.saved = {side: external.load(external3.path(side)) for side in ("new", "old")}

    def test_the_answers_give_the_published_numbers(self):
        again = external3.compared(SET, self.saved["new"], self.saved["old"])
        self.assertEqual(json.loads(json.dumps(again)), self.published)
        self.assertTrue(all(self.published["accepted"].values()))
        missed = {s: [k for k, c in self.published[s]["criteria"].items() if not c["met"]] for s in ("new", "old")}  # fmt: skip
        self.assertEqual(missed, {"new": [], "old": ["labels confirmed right"]})

    def test_both_ran_as_locked_on_every_picture(self):
        lock = external.load(external3.LOCK)
        for side, saved in self.saved.items():
            self.assertEqual(
                (saved["code"], saved["set"], saved["rules"]),
                (lock["programs"][side], lock["set_sha256"], lock["rules_sha256"]),
            )
            self.assertEqual(list(saved["answers"]), [p["id"] for p in PICTURES])
            self.assertFalse(any("not_saved" in a for a in saved["answers"].values()))

    def test_the_documents_give_the_published_numbers(self):
        root = os.path.dirname(external.HERE)
        for name in ("README.md", os.path.join("docs", "external-validation-3.md")):
            with open(os.path.join(root, name), encoding="utf-8") as fh:
                text = fh.read()
            for side in ("old", "new"):
                for m in ("confirmed numbers right", "labels confirmed right", "labels listed right"):  # fmt: skip
                    x = self.published[side]["result"]["all"][m]
                    self.assertIn(f"{x['good']} of {x['of']}", text)
            for m in ("labels confirmed right", "labels listed right"):
                d = self.published["comparison"]["all"][m]
                low, high = d["by_picture"]
                self.assertIn(f"+{100 * d['difference']:.1f} points ({100 * low:.1f} to {100 * high:.1f})", text)  # fmt: skip


class Running(unittest.TestCase):
    def test_fetch_checks_every_picture(self):
        data = png(drawing(1))
        digest = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as t:
            archive = os.path.join(t, "a.zip")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("one.png", data)
            the_set = {"pictures": [{"panels": [{"file": "one.png", "sha256": digest}]}]}
            external3.fetch(the_set, os.path.join(t, "out"), archive)
            the_set["pictures"][0]["panels"][0]["sha256"] = "0" * 64
            with self.assertRaisesRegex(SystemExit, "not the picture"):
                external3.fetch(the_set, os.path.join(t, "out"), archive)

    def call(self, *args):
        out = io.StringIO()
        with mock.patch("sys.argv", ["external3", *args]), redirect_stdout(out):
            return external3.main(), out.getvalue()

    def test_nothing_is_sent_without_the_flag(self):
        with mock.patch.object(external3, "live") as live:
            code, said = self.call("--live", "nowhere")
        self.assertEqual((code, live.called), (2, False))
        self.assertIn("--yes-use-my-claude-account", said)

    def test_only_the_locked_programs_can_be_run(self):
        with mock.patch.object(external3, "live") as live, mock.patch("benchmark.run._code", lambda: "x"):  # fmt: skip
            with self.assertRaisesRegex(SystemExit, "not the program that was locked"):
                self.call("--live", "nowhere", "--as", "new", "--yes-use-my-claude-account")
        self.assertFalse(live.called)

    def test_a_picture_that_could_not_be_saved_counts_as_nothing_found(self):
        saved = {"answers": {p["id"]: {"sorted": "chart"} for p in PICTURES}}
        got = external3.results(SET, saved)
        self.assertEqual(got[0], {"charts": [], "sorted": "chart"})
        json.dumps(external3.compared(SET, saved, saved))  # and nothing divides by zero


if __name__ == "__main__":
    unittest.main()
