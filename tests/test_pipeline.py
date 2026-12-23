"""Integration: sorting, reading, recovery and re-checking over real workspace files."""

import copy
import os
import threading
import unittest
from unittest import mock

from email_charts import images, pipeline, reader, schema, store, workspace
from email_charts.errors import InvalidAnswer, LimitError, ReaderError, ServiceError, SignInError
from email_charts.schema import CORROBORATED, LEGACY, OBSERVED, SECOND_LOOK, UNCONFIRMED
from tests.support import Case, Claude, chart, level, mail, picture, png, reading


def mails(n):
    return {str(i): mail("m", png(picture(i))) for i in range(1, n + 1)}


class Sorting(Case):
    def labels(self):
        return sorted(r["label"] for r in self.rows("sorted.jsonl"))

    def test_problem_pictures_get_their_own_state(self):
        good = png(picture(3))
        self.fetch(
            {"1": mail("a", b"<svg/>", good[: len(good) // 2], png(picture(1, (90, 90))), good)}
        )
        self.assertEqual(pipeline.sort(self.cfg, Claude()), 0)
        self.assertEqual(self.labels(), ["chart", "excluded", "unreadable", "unsupported"])

    def test_a_wide_strip_reaches_the_reader(self):
        self.assertEqual(
            self.process({"1": mail("a", png(picture(1, (2400, 140))))}, Claude()), (1, 0)
        )

    def test_repeats_are_read_once(self):
        ai = Claude()
        self.process(
            {
                "1": mail("a", png(picture(1))),
                "2": mail("b", png(picture(1)) + b" "),
                "3": mail("c", png(picture(2))),
            },
            ai,
        )
        self.assertEqual(self.labels(), ["chart", "chart", "repeat"])
        self.assertEqual(ai.count("read"), 4)  # two pictures, two models

    def test_a_missing_file_is_tried_again(self):
        self.fetch(mails(1))
        path = self.cfg.path("images", os.listdir(self.cfg.path("images"))[0])
        os.rename(path, path + ".away")
        for _ in range(2):
            pipeline.sort(self.cfg, Claude())
        self.assertEqual(self.labels(), ["unavailable"])  # noted once, not on every run
        self.assertEqual(workspace.state(self.cfg).counts()[workspace.UNAVAILABLE], 1)
        os.rename(path + ".away", path)
        pipeline.sort(self.cfg, Claude())
        self.assertEqual(pipeline.read(self.cfg, ask=Claude()), (1, 0))

    def test_images_skipped_by_older_versions_are_looked_at_again(self):
        self.fetch({"1": mail("a", png(picture(1, (2400, 140))))})
        name = self.rows("emails.jsonl")[0]["images"][0]["file"]
        store.append(
            self.cfg.path("sorted.jsonl"),
            {"file": name, "label": "skipped", "why": "too small to be a chart"},
        )
        pipeline.sort(self.cfg, Claude())
        self.assertEqual(self.rows("sorted.jsonl")[-1]["label"], "chart")

    def test_a_failed_sheet_is_counted_by_image_and_retried(self):
        self.fetch(mails(3))
        self.assertEqual(pipeline.sort(self.cfg, Claude(fail={"sort": ReaderError("x")})), 3)
        self.assertEqual(workspace.state(self.cfg).counts()[workspace.FAILED], 3)
        self.assertEqual(pipeline.sort(self.cfg, Claude()), 0)
        s = workspace.state(self.cfg)
        self.assertEqual((s.counts()[workspace.WAITING], s.counts()[workspace.FAILED]), (3, 0))


class Reading(Case):
    def test_second_run_does_nothing(self):
        ai = Claude()
        self.assertEqual(self.process(mails(2), ai), (2, 0))
        before = list(ai.calls)
        pipeline.sort(self.cfg, ai)
        self.assertEqual(pipeline.read(self.cfg, ask=ai), (0, 0))
        self.assertEqual(ai.calls, before)

    def test_max_reads_and_limit(self):
        self.cfg.max_reads = 2
        ai = Claude()
        self.assertEqual(self.process(mails(5), ai), (2, 0))
        self.assertEqual(pipeline.read(self.cfg, 1, ai), (1, 0))
        self.assertEqual(len(workspace.state(self.cfg).unread()), 2)

    def test_parallel_is_a_ceiling(self):
        now, most, lock, ai = [0], [0], threading.Lock(), Claude()
        together = threading.Event()

        def ask(model, imgs, text, schema, timeout=0):
            if schema is reader.SORT:
                return ai(model, imgs, text, schema)
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
                if now[0] == 2:
                    together.set()
            together.wait(20)  # the first request stays open until a second one joins it
            with lock:
                now[0] -= 1
            return ai(model, imgs, text, schema)

        self.process(mails(6), ask)
        self.assertEqual(most[0], 2)

    def test_the_record_shows_where_everything_came_from(self):
        self.process(mails(1), Claude())
        r = self.rows("reads.jsonl")[0]
        self.assertEqual(r["schema"], schema.SCHEMA_VERSION)
        self.assertEqual(r["models"], ["opus-1", "sonnet-1"])
        self.assertEqual((r["config"], r["prompt"]), (self.cfg.identity, reader.PROMPT_ID))
        self.assertEqual(len(r["raw"]), 2)
        self.assertEqual(pipeline.combine(*r["raw"]), r["result"])  # can be worked out again

    def test_a_passing_error_is_retried_with_growing_waits(self):
        waits, tries = [], []

        def flaky(*a, **k):
            tries.append(1)
            if len(tries) < 3:
                raise InvalidAnswer("x")
            return "ok"

        run = pipeline.Runner(1)
        run.stopping = mock.Mock(is_set=lambda: False, wait=lambda s: bool(waits.append(s)))
        with mock.patch.object(pipeline, "BACKOFF", 1.0):
            self.assertEqual(run.call(flaky), "ok")
        self.assertTrue(0.5 <= waits[0] <= 1.5 and 2 <= waits[1] <= 6)

    def test_a_lasting_error_is_given_up_after_three_tries_and_kept_for_later(self):
        ai = Claude(fail={"read": ReaderError("x")})
        self.assertEqual(self.process(mails(1), ai), (0, 1))
        self.assertEqual(ai.count("read"), 3)
        s = workspace.state(self.cfg)
        self.assertEqual((s.counts()[workspace.FAILED], len(s.unread())), (1, 1))
        self.assertEqual(pipeline.read(self.cfg, ask=Claude()), (1, 0))
        self.assertEqual(workspace.state(self.cfg).counts()[workspace.FAILED], 0)

    def test_malformed_answers_are_never_saved(self):
        bad = reading(chart("AAA", "1"))
        del bad["charts"][0]["levels"]
        self.assertEqual(self.process(mails(1), Claude(bad)), (0, 1))
        self.assertEqual(self.rows("reads.jsonl"), [])

    def test_an_image_that_always_fails_does_not_block_the_rest(self):
        self.process(mails(2), Claude(fail={"read": ReaderError("x")}))
        self.fetch({**mails(2), "3": mail("m", png(picture(3)))})
        pipeline.sort(self.cfg, Claude())
        first = workspace.state(self.cfg).unread()[0]
        self.assertEqual(first, self.rows("emails.jsonl")[-1]["images"][0]["file"])
        # Older than the failed ones, a new image would still go first.
        s = workspace.state(self.cfg)
        s.first[first]["date_ms"] = 0
        self.assertEqual(s.unread()[0], first)

    def test_sign_in_and_limit_problems_stop_at_once(self):
        for error in (SignInError("x"), LimitError("x")):
            ai = Claude(fail={"read": error})
            with self.assertRaises(type(error)):
                self.process(mails(6), ai)
            self.assertLessEqual(ai.count("read"), 2)  # one per worker, no retries
        self.assertEqual(self.rows("problems.jsonl"), [])

    def test_a_service_in_trouble_stops_the_run(self):
        ai = Claude(fail={"read": ReaderError("x")})
        with self.assertRaises(ServiceError):
            self.process(mails(12), ai)
        self.assertLess(ai.count("read"), 12 * 3)

    def test_work_under_way_when_a_run_stops_is_kept(self):
        started, ai = threading.Barrier(2, timeout=5), Claude()

        def ask(model, imgs, text, sch, timeout=0):
            if sch is reader.READ and model == "opus":
                if started.wait() == 0:
                    raise LimitError("x")
                threading.Event().wait(0.05)
            return ai(model, imgs, text, sch)

        with self.assertRaises(LimitError):
            self.process(mails(2), ask)
        self.assertEqual(len(self.rows("reads.jsonl")), 1)

    def test_a_first_reading_is_kept_when_the_second_fails(self):
        for error in (ReaderError("x"), LimitError("x")):
            with self.subTest(type(error)):
                self.setUp()
                ai = Claude(fail={("read", "sonnet"): error})
                try:
                    self.process(mails(1), ai)
                except LimitError:
                    pass
                self.assertEqual(self.rows("reads.jsonl"), [])
                again = Claude()
                self.assertEqual(pipeline.read(self.cfg, ask=again), (1, 0))
                self.assertEqual([m for k, m in again.calls if k == "read"], ["sonnet"])

    def test_the_picture_vanishing_before_reading(self):
        self.fetch(mails(1))
        pipeline.sort(self.cfg, Claude())
        os.unlink(self.cfg.path("images", os.listdir(self.cfg.path("images"))[0]))
        self.assertEqual(pipeline.read(self.cfg, ask=Claude()), (0, 1))


class SecondLook(Case):
    ONE_SIDED = {
        "opus": reading(chart("AAA", "57.25", "99.1")),
        "sonnet": reading(chart("AAA", "99.1")),
    }

    def statuses(self):
        row = self.rows("reads.jsonl")[-1]
        return [x["status"] for x in row["result"]["charts"][0]["levels"]], row["second_look"]

    def test_done(self):
        self.process(mails(1), Claude(self.ONE_SIDED, real=["57.25"]))
        self.assertEqual(self.statuses(), ([CORROBORATED, SECOND_LOOK], "done"))

    def test_failure_keeps_both_readings(self):
        ai = Claude(self.ONE_SIDED, fail={"look": ReaderError("x")})
        self.assertEqual(self.process(mails(1), ai), (0, 1))
        self.assertEqual(self.statuses(), ([CORROBORATED, UNCONFIRMED], "failed: x"))

    def test_a_limit_keeps_both_readings_and_stops(self):
        with self.assertRaises(LimitError):
            self.process(mails(1), Claude(self.ONE_SIDED, fail={"look": LimitError("x")}))
        self.assertEqual(self.statuses(), ([CORROBORATED, UNCONFIRMED], "failed: x"))

    def test_two_names_for_one_model_are_not_two_witnesses(self):
        ai = Claude(self.ONE_SIDED, real=["57.25"])

        def same(*a, **k):
            answer, facts = ai(*a, **k)
            return answer, {**facts, "model": "model-1"}

        self.process(mails(1), same)
        got, second = self.statuses()
        self.assertEqual(set(got), {OBSERVED, UNCONFIRMED})
        self.assertIn("two different models", second)
        self.assertEqual(ai.count("look"), 0)

    def test_an_unclear_picture_is_not_asked_about(self):
        a, b = (
            chart("AAA", "11.11", "22.22", "33.33", "5"),
            chart("AAA", "11.12", "22.23", "33.34", "5"),
        )
        ai = Claude({"opus": reading(a), "sonnet": reading(b)})
        self.process(mails(1), ai)
        self.assertEqual(
            (ai.count("look"), self.statuses()[1]), (0, "not done: picture too unclear")
        )
        self.assertNotIn(CORROBORATED, self.statuses()[0])


class OneReading(Case):
    second_model = ""

    def test_nothing_is_confirmed(self):
        ai = Claude()
        self.process(mails(1), ai)
        self.assertEqual((ai.count("read"), ai.count("look")), (1, 0))
        level = self.rows("reads.jsonl")[0]["result"]["charts"][0]["levels"][0]
        self.assertEqual((level["status"], level["sure"]), (OBSERVED, False))


class Unclear(unittest.TestCase):
    def test_threshold(self):
        for clash, sure, unclear in ((3, 6, True), (3, 7, False), (2, 1, False), (0, 5, False)):
            step = {"about": "digits", "readings": [level("15"), level("17")]}
            levels = [{"value": "1?", "status": "disputed", "evidence": [step]}] * clash
            same = {"readings": [level("15"), level("15")]}
            levels += [{"value": "15", "status": CORROBORATED, "evidence": [same]}] * sure
            self.assertEqual(pipeline.too_blurry({"charts": [{"levels": levels}]}), unclear)

    def test_a_digit_both_find_covered_is_no_clash(self):
        c = reading(chart("AAA", "1?.50", "2?.50", "3?.50", "41.5", "42.5", "43.5", "44.5"))
        r = pipeline.combine(c, copy.deepcopy(c))
        self.assertFalse(r["unclear"])


class Agreement(unittest.TestCase):
    def test_nothing_that_differs_is_hidden(self):
        blank = dict.fromkeys(
            ("timeframe", "chart_date", "first_year", "last_year", "direction"), ""
        )
        a, b = chart("AAA", "5"), chart("", shows="Bond yields", **blank)
        self.assertLess((r := self.score(reading(a, b), reading(a))).same, r.all)
        two = [reading(chart("AAA", x, shows="Candles"), chart("AAA", y, shows="RSI oscillator"))
               for x, y in (("100", "50"), ("50", "100"))]  # fmt: skip
        self.assertLess((r := self.score(*two)).same, r.all)
        base = [
            (v, "ladder level")
            for v in ("0% (100.00)", "23.60% (123.60)", "50% (150.00)", "100% (200.00)")
        ]
        full, hidden = pipeline.combine(reading(chart("AAA", *base, "61.80% (1?1.80)"))), None
        hidden = copy.deepcopy(full)
        hidden["charts"][0]["levels"][-1]["status"] = "inferred"
        self.assertLess((r := pipeline.agreement(full, hidden)).same, r.all)

    def test_other_scripts_agree_with_themselves(self):
        r = self.score(*[reading(chart("\u65e5\u7d4c", "5"), chart("\u91d1", "7"))] * 2)
        self.assertEqual(r.same, r.all)

    def score(self, a, b):
        r = pipeline.agreement(
            pipeline.combine(a, copy.deepcopy(a)), pipeline.combine(b, copy.deepcopy(b))
        )
        return r

    def test_swapped_values_are_not_perfect_agreement(self):
        r = self.score(
            reading(chart("AAA", "100"), chart("BBB", "200")),
            reading(chart("AAA", "200"), chart("BBB", "100")),
        )
        self.assertLess(r.same, r.all)
        self.assertEqual((r.confirmed_same, r.confirmed_all), (0, 4))
        self.assertEqual(sum("number" in d for d in r.differences), 4)

    def test_same_facts_in_another_order_agree(self):
        a, b = chart("AAA", "100"), chart("BBB", "200")
        r = self.score(reading(a, b), reading(b, a))
        self.assertEqual((r.same, r.differences), (r.all, []))

    def test_counts_how_often_and_on_what(self):
        r = self.score(reading(chart("AAA", "5", "5")), reading(chart("AAA", "5")))
        self.assertEqual(r.all - r.same, 1)
        r = self.score(
            reading(chart("AAA", ("5", "cursor readout"))),
            reading(chart("AAA", ("5", "last price"))),
        )
        self.assertEqual(r.all - r.same, 2)

    def test_confirmed_status_counts_separately(self):
        a = pipeline.combine(reading(chart("AAA", "5")), reading(chart("AAA", "5")))
        b = pipeline.combine(reading(chart("AAA", "5")), reading(chart("AAA")))
        r = pipeline.agreement(a, b)
        self.assertEqual((r.same, r.all, r.confirmed_same, r.confirmed_all), (9, 9, 0, 1))

    def test_missing_charts_count_against(self):
        r = self.score(reading(chart("AAA", "5")), reading())
        self.assertEqual(r.same, 0)
        self.assertEqual(r.all, 10)
        self.assertEqual(vars(self.score(reading(), reading()))["all"], 1)

    def test_different_symbols_never_agree(self):
        r = self.score(reading(chart("AAA", "5")), reading(chart("BBB", "5")))
        self.assertIn("first only: symbol aaa", r.differences)


class Checking(Case):
    def test_sample_seed_and_totals(self):
        self.process(mails(4), Claude())
        a = pipeline.check(self.cfg, 2, Claude(), seed=7)
        self.assertEqual((a.seed, len(a.sample), a.checked, a.failed), (7, 2, 2, 0))
        self.assertEqual((a.now.same, a.now.all), (18, 18))
        other = Claude(reading(chart("AAA", "9")))
        b = pipeline.check(self.cfg, 9, other, seed=7)
        self.assertEqual((b.checked, b.ever_checked), (2, 4))
        self.assertEqual((b.now.same, b.now.all, b.ever.same, b.ever.all), (16, 20, 34, 38))
        self.assertFalse(set(a.sample) & set(b.sample))
        self.assertEqual(pipeline.check(self.cfg, 9, Claude()).checked, 0)

    def test_the_same_seed_picks_the_same_sample(self):
        self.process(mails(6), Claude())
        broken = Claude(fail={"read": ReaderError("x")})
        picks = [pipeline.check(self.cfg, 3, broken, seed=5) for _ in range(2)]
        self.assertEqual(picks[0].sample, picks[1].sample)
        self.assertEqual((picks[0].checked, picks[0].failed), (0, 3))
        self.assertEqual(self.rows("checks.jsonl"), [])

    def test_older_checks_are_kept_apart(self):
        self.process(mails(1), Claude())
        name = self.rows("reads.jsonl")[0]["file"]
        store.append(self.cfg.path("checks.jsonl"), {"file": name, "same": 50, "all": 50})
        r = pipeline.check(self.cfg, 5, Claude())
        self.assertEqual((r.older, r.ever_checked, r.ever.all), (1, 1, 9))


class OlderWorkspaces(Case):
    OLD = {
        "model": "opus",
        "usage": {},
        "result": {
            "is_chart": True,
            "sender_says": "",
            "charts": [
                {
                    "symbol": "AAA",
                    "timeframe": "",
                    "chart_date": "",
                    "source": "",
                    "shows": "",
                    "levels": [
                        {"value": "5", "what": "", "sure": True},
                        {"value": "~4", "what": ""},
                    ],
                    "written_notes": [],
                    "indicators": [],
                    "uncertain": [],
                }
            ],
        },
    }

    def test_old_confirmations_are_not_given_a_status_they_did_not_earn(self):
        self.fetch(mails(1))
        name = self.rows("emails.jsonl")[0]["images"][0]["file"]
        store.append(self.cfg.path("reads.jsonl"), {**self.OLD, "file": name, "email": "1"})
        before = self.text("reads.jsonl")
        levels = workspace.state(self.cfg).reads[name]["result"]["charts"][0]["levels"]
        self.assertEqual(
            [(x["status"], x["sure"]) for x in levels], [(LEGACY, False), (UNCONFIRMED, False)]
        )
        self.assertEqual(self.text("reads.jsonl"), before)  # the file itself is untouched

    def test_a_check_does_not_compare_what_the_old_rules_confirmed(self):
        self.fetch(mails(1))
        name = self.rows("emails.jsonl")[0]["images"][0]["file"]
        store.append(self.cfg.path("reads.jsonl"), {**self.OLD, "file": name, "email": "1"})
        r = pipeline.check(self.cfg, 1, Claude())
        self.assertEqual((r.checked, r.old_readings, r.now.confirmed_all), (1, 1, 0))
        self.assertIn("confirmed numbers that agree: none", str(r.now))

    def test_names_that_point_elsewhere_are_refused(self):
        self.fetch(mails(1))
        row = {
            "id": "2",
            "date_ms": 1,
            "from": "",
            "subject": "",
            "text": "",
            "html": "",
            "images": [{"file": "../../x.png"}],
        }
        store.append(self.cfg.path("emails.jsonl"), row)
        with self.assertRaisesRegex(Exception, "damaged at line 2"):
            workspace.state(self.cfg)


class Interrupted(Case):
    def test_ctrl_c_does_not_wait_out_the_retries(self):
        run = pipeline.Runner(2)
        tries = []

        def work(n):
            if n == 0:
                raise KeyboardInterrupt

            def request():
                tries.append(n)
                run.stopping.wait(5)
                raise ReaderError("killed")

            run.call(request)

        with self.assertRaises(KeyboardInterrupt):
            list(run.each(work, range(2)))
        self.assertLessEqual(len(tries), 1)

    def test_too_many_pixels_midway(self):
        self.fetch(mails(1))
        pipeline.sort(self.cfg, Claude())
        with mock.patch.object(images, "MAX_PIXELS", 10):
            self.assertEqual(pipeline.read(self.cfg, ask=Claude()), (0, 1))


if __name__ == "__main__":
    unittest.main()
