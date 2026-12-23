"""One test for each defect the second independent audit reported or that turned up while fixing them."""

import copy
import dataclasses
import json
import os
import random
import unittest
from collections import Counter
from unittest import mock

from benchmark import charts, roles, run, score, simulate
from email_charts import __main__ as cli
from email_charts import crosscheck, numbers, pipeline, reader, report, schema, store, workspace
from email_charts.errors import EXIT_OK, EXIT_PARTIAL, WorkspaceError
from email_charts.schema import (
    CONFIRMED,
    CORROBORATED,
    DISPUTED,
    OBSERVED,
    SECOND_LOOK,
    UNCONFIRMED,
)
from tests.support import Case, Claude, chart, mail, picture, png, reading


def combine(a, b, **kw):
    return pipeline.combine(reading(*a), reading(*b), **kw)


def statuses(r):
    return [x["status"] for c in r["charts"] for x in c["levels"]]


class Answering(Claude):
    """Claude, with a say in which model is named on each answer."""

    def __init__(self, name, *args, **kw):
        super().__init__(*args, **kw)
        self.name = name

    def __call__(self, model, imgs, text, schema, timeout=0):
        answer, facts = super().__call__(model, imgs, text, schema, timeout)
        return answer, {**facts, "model": self.name(self.calls[-1][0], model)}


TWO = {"opus": reading(chart("AAA", "11.25", "57.25")), "sonnet": reading(chart("AAA", "11.25"))}


# --- 1. Which model really answered ---------------------------------------------------------------
class ModelIdentity(Case):
    def result(self, name, real=("57.25",)):
        self.process({"1": mail("a", png(picture(1)))}, Answering(name, TWO, real=real))
        row = self.rows("reads.jsonl")[-1]
        return row, row["result"]["charts"][0]

    def test_a_second_look_by_one_model_under_two_names_confirms_nothing(self):
        row, c = self.result(lambda kind, m: "m-1" if kind == "look" else f"{m}-1")
        self.assertEqual([x["status"] for x in c["levels"]], [CORROBORATED, UNCONFIRMED])
        self.assertEqual(row["second_look"], crosscheck.SAME_MODEL)
        votes = c["levels"][1]["evidence"][-1]["votes"]
        self.assertEqual({(v["asked"], v["model"]) for v in votes}, {("opus", "m-1"), ("sonnet", "m-1")})  # fmt: skip

    def test_two_different_models_do(self):
        row, c = self.result(lambda kind, m: f"{m}-1")
        self.assertEqual([x["status"] for x in c["levels"]], [CORROBORATED, SECOND_LOOK])
        self.assertEqual(c["match"]["status"], CORROBORATED)
        self.assertEqual((row["requested"], row["models"]), (["opus", "sonnet"], ["opus-1", "sonnet-1"]))  # fmt: skip

    def test_without_two_known_and_different_models_nothing_is_corroborated(self):
        for name in (
            lambda kind, m: None,
            lambda kind, m: "",
            lambda kind, m: m,  # only the name that was asked for
            lambda kind, m: "m-1",
            lambda kind, m: "m-1" if m == "opus" else "",
        ):
            with self.subTest(name("read", "opus")):
                for f in ("reads.jsonl", "partial.jsonl"):
                    if os.path.exists(self.cfg.path(f)):
                        os.unlink(self.cfg.path(f))
                row, c = self.result(name)
                found = [c["match"]["status"], *(f["status"] for f in c["metadata"].values())]
                found += [x["status"] for x in c["levels"]]
                self.assertFalse(CONFIRMED & set(found), found)
                self.assertNotEqual(row["result"]["presence"]["status"], CORROBORATED)
                self.assertEqual(row["requested"], ["opus", "sonnet"])

    def test_the_same_holds_for_answers_saved_earlier(self):
        self.result(lambda kind, m: "m-1" if kind == "look" else f"{m}-1")
        os.unlink(self.cfg.path("reads.jsonl"))
        ai = Claude(TWO, real=["57.25"])  # would now confirm it, but is not asked
        pipeline.read(self.cfg, ask=ai)
        self.assertEqual(ai.calls, [])
        self.assertNotIn(SECOND_LOOK, statuses(self.rows("reads.jsonl")[-1]["result"]))

    def test_a_saved_answer_has_to_say_which_model_gave_it(self):
        self.result(lambda kind, m: f"{m}-1")
        r = self.rows("partial.jsonl")[0]
        for call in ({"model": "opus-1"}, {"requested": "opus"}, {"requested": "sonnet", "model": "opus-1"}):  # fmt: skip
            store.write(self.cfg.path("partial.jsonl"), json.dumps({**r, "call": call}) + "\n")
            with self.assertRaisesRegex(WorkspaceError, "damaged at line 1"):
                pipeline.read(self.cfg, ask=Claude())

    def test_names_of_one_model(self):
        same = ("claude-opus-5", "claude-opus-5-20260101", "us.anthropic.claude-opus-5-v1:0",
                "claude-opus-5@20260101", "claude-opus-5[1m]", "Claude-Opus-5", "opus-5", "claude-opus-5-0",
                "claude-opus-5-latest", "claude-opus-5-v1", "claude-opus-5-20260101-v1:0[1m]", "claude-opus-5@default")  # fmt: skip
        self.assertEqual({reader.model_id(n) for n in same}, {"opus-5"})
        self.assertEqual(
            reader.model_id("anthropic/claude-opus-5.6"), reader.model_id("claude-opus-5-6")
        )
        self.assertEqual(
            reader.model_id("claude-4-5-sonnet"), reader.model_id("claude-sonnet-4-5-20250929")
        )
        self.assertFalse(reader.different(list(same[:2])))
        self.assertTrue(reader.different(["claude-opus-5", "claude-opus-5-1"]))
        for unknown in (
            "opus",
            "",
            None,
            5,
            "arn:aws:bedrock:us:1:inference-profile/abc",
            "sonnet-5:x",
        ):
            self.assertFalse(reader.different(["claude-opus-5", unknown]), unknown)

    def test_the_name_comes_from_the_answer_not_from_the_start_report(self):
        start = {"type": "system", "subtype": "init", "model": "claude-opus-5"}
        said = {"type": "assistant", "message": {"model": "claude-sonnet-5"}}
        other = {"type": "assistant", "message": {"model": "claude-haiku-5"}}
        self.assertEqual(reader._answered([start, said, said]), "claude-sonnet-5")
        self.assertEqual(reader._answered([start]), "")
        self.assertEqual(reader._answered([start, said, other]), "")
        unnamed = {"type": "assistant", "message": {}}
        self.assertEqual(reader._answered([start, said, unnamed]), "")

    def test_a_full_name_in_the_settings_does_not_stand_in_for_a_missing_one(self):
        """Then the name that was asked for looks just like one that answered."""
        self.cfg = dataclasses.replace(self.cfg, read_model="opus-1", second_model="sonnet-1")
        two = {"opus-1": TWO["opus"], "sonnet-1": TWO["sonnet"]}
        for silent in ("read", "look"):
            for f in ("reads.jsonl", "partial.jsonl"):
                if os.path.exists(self.cfg.path(f)):
                    os.unlink(self.cfg.path(f))
            ai = Answering(lambda kind, m, s=silent: "" if kind == s else m, two, real=["57.25"])
            self.process({"1": mail("a", png(picture(1)))}, ai)
            found = statuses(self.rows("reads.jsonl")[-1]["result"])
            self.assertNotIn(CORROBORATED if silent == "read" else SECOND_LOOK, found)


# --- 2. Repeatability -----------------------------------------------------------------------------
class Repeatability(unittest.TestCase):
    def score(self, a, b):
        one, two = (pipeline.combine(reading(*x), reading(*copy.deepcopy(x))) for x in (a, b))
        return pipeline.agreement(one, two)

    def test_charts_that_contradict_each_other_share_nothing(self):
        for a, b in (
            (chart("AAA", "123"), chart("BBB", "123")),
            (chart("AAA", "123"), chart("AAA", "123", timeframe="Weekly")),
            (chart("AAA", "123", shows="Closing price"), chart("AAA", "123", shows="Trading volume")),
            (chart("", "123", shows=""), chart("", "123", shows="")),
            (chart("", "123", shows=""), chart("AAA", "123", shows="Price of AAA")),
        ):  # fmt: skip
            got = self.score([a], [b])
            self.assertEqual((got.same, got.confirmed_same), (0, 0), (a, b))
        r = self.score([chart("AAA", "123")], [chart("BBB", "123")])
        self.assertEqual(r.confirmed_all, 2)

    def test_panels_that_can_not_be_told_apart_share_nothing(self):
        a = [chart("AAA", "1.5", "2.5"), chart("AAA", "3.5", "4.5")]
        b = [chart("AAA", "9.5"), chart("AAA", "8.5")]
        self.assertEqual(self.score(a, b).confirmed_same, 0)
        a = [chart("AAA", "1.5", "2.5"), chart("AAA", "3.5", "4.5")]
        b = [chart("AAA", "1.5", "3.5"), chart("AAA", "2.5", "4.5")]
        self.assertEqual((self.score(a, b).same, self.score(a, b).confirmed_same), (0, 0))

    def test_a_chart_its_own_readings_disagree_about_shares_nothing(self):
        r = combine([chart("AAA", "5")], [chart("BBB", "5")])
        self.assertEqual(pipeline.agreement(r, copy.deepcopy(r)).same, 0)

    def test_the_order_of_panels_does_not_matter(self):
        a = [chart("AAA", "123", "5.5"), chart("BBB", "123", "7.5")]
        r = self.score(a, a[::-1])
        self.assertEqual((r.same, r.confirmed_same), (r.all, r.confirmed_all))
        self.assertEqual(r.confirmed_all, 4)

    def test_a_repeated_value_counts_as_often_as_it_was_given(self):
        a = chart("AAA", ("123", "line"), ("123", "last price"))
        r = self.score([a], [chart("AAA", ("123", "line"))])
        self.assertEqual((r.confirmed_same, r.confirmed_all), (1, 2))

    def test_the_source_counts(self):
        r = self.score([chart("AAA", source="Alpha")], [chart("AAA", source="Beta")])
        self.assertIn("first only: source alpha", r.differences)


# --- 3. The benchmark's own scoring ---------------------------------------------------------------
def panel(symbol="AAAA", *labels, **facts):
    given = {"timeframe": "Daily", "date": "2026-01-01", "first_year": "2024", "last_year": "2026", "direction": "up", **facts}  # fmt: skip
    return charts.Panel(symbol, labels=[charts.Label(*x) for x in labels], **given)


def given(p, *levels):
    """A perfect answer about one panel, or one with other numbers."""
    facts = {"symbol": p.symbol, "timeframe": p.timeframe, "chart_date": p.date, "first_year": p.first_year, "last_year": p.last_year, "direction": p.direction}  # fmt: skip
    rows = levels or [(x.value, x.role) for x in p.labels]
    return {**facts, "levels": [{"value": v, "what": w, "sure": True} for v, w in rows]}


class Scoring(unittest.TestCase):
    def grade(self, panels, answers):
        it = charts.Item("x", "x", True, panels)
        c = score.grade(it, {"charts": answers}, roles.role)
        for name, m in score.metrics(c).items():
            if isinstance(m, dict):
                self.assertTrue(0 <= m["low"] <= (m["share"] or 0) <= m["high"] <= 1 or not m["of"], name)  # fmt: skip
        return c

    def test_a_chart_given_twice_gets_credit_once(self):
        p = panel("AAAA", ("5.25", "line", 0.5))
        c = self.grade([p], [given(p), given(p)])
        self.assertEqual((c["facts right"], c["facts"], c["true facts"]), (6, 12, 6))
        self.assertEqual((c["confirmed right"], c["confirmed misplaced"]), (1, 1))
        self.assertEqual((c["panels found"], c["charts"]), (1, 2))

    def test_what_is_missing_counts_against_recall(self):
        p, q = panel("AAAA", ("5.25", "line", 0.5)), panel("BBBB", ("7.25", "line", 0.5))
        c = self.grade([p, q], [{**given(p), "chart_date": "", "direction": ""}])
        self.assertEqual((c["facts right"], c["true facts"], c["labels"]), (4, 12, 2))
        self.assertEqual((c["panels found"], c["panels"]), (1, 2))

    def test_one_symbol_with_two_bar_sizes(self):
        p = panel("AAAA", ("5.25", "line", 0.5))
        q = panel("AAAA", ("7.25", "line", 0.5), timeframe="Weekly", date="2025-05-05")
        c = self.grade([p, q], [given(q), given(p)])
        self.assertEqual((c["facts right"], c["confirmed right"]), (12, 2))
        swapped = [given(p, ("7.25", "line")), given(q, ("5.25", "line"))]
        c = self.grade([p, q], swapped)
        self.assertEqual((c["confirmed right"], c["confirmed misplaced"]), (0, 2))
        c = self.grade(
            [p, q], [given(p), given(p, ("7.25", "line"))]
        )  # the second panel is missing
        self.assertEqual((c["confirmed right"], c["panels found"]), (1, 1))

    def test_other_ways_to_write_a_bar_size(self):
        p = panel("AAAA", ("5.25", "line", 0.5))
        q = panel("AAAA", ("7.25", "line", 0.5), timeframe="Weekly", date="2025-05-05")
        for bars in ("Daily", "daily", "1D", "D"):
            c = self.grade([p, q], [{**given(p, ("7.25", "line")), "timeframe": bars, "chart_date": ""}])  # fmt: skip
            self.assertEqual((c["confirmed right"], c["facts right"]), (0, 5), bars)
        self.assertEqual((roles.bars("1M"), roles.bars("1m")), ("Monthly", "1m"))

    def test_ways_to_write_a_label(self):
        last, cursor = charts.Label("882.56", "last price", 0), charts.Label("7.5", "cursor", 0)
        for label, value, right in ((last, "Last: 882.56", True), (last, "882.56 last", True), (last, "Last Price 882.56", True), (last, "8 82.56", False), (cursor, "Cursor 7.5", True),
                                    (cursor, "7.50", False)):  # fmt: skip
            self.assertEqual(score.matches(label, value), right, value)
        self.assertTrue(score.matches(charts.Label("-45.20", "line", 0), "\u201345.20"))
        self.assertEqual({roles.role(w, "") for w in ("hover readout", "cross-hair")}, {"cursor"})

    def test_as_many_labels_as_possible_are_paired(self):
        p = panel("AAAA", ("5.25", "last price", 0.2), ("5.25", "line", 0.5))
        c = self.grade([p], [given(p, ("5.25", "tag"), ("5.25", "last price"))])
        self.assertEqual(c["confirmed right"], 2)

    def test_any_answer_gives_shares_between_zero_and_one(self):
        rng = random.Random(1)
        items = [i for i in charts.items("dev") if i.panels]
        for _ in range(300):
            it = rng.choice(items)
            answers = [given(rng.choice(rng.choice(items).panels + it.panels)) for _ in range(rng.randint(0, 4))]  # fmt: skip
            self.grade(it.panels, answers)

    def test_intervals(self):
        for n in range(1, 60):
            for good in range(n + 1):
                low, high = score.wilson(good, n)
                self.assertTrue(0 <= low <= good / n <= high <= 1, (good, n))
        for good, n in ((2, 1), (-1, 3)):
            with self.assertRaisesRegex(ValueError, "counted twice"):
                score.wilson(good, n)

    def test_pictures_panels_and_sorting_are_measured_apart(self):
        p, q = panel("AAAA"), panel("BBBB")
        it = charts.Item("x", "x", True, [p, q])
        c = score.grade(it, {"charts": [given(p)], "sorted": "unsure"}, roles.role)
        m = score.metrics(c)
        self.assertEqual(m["pictures with a chart noticed"]["share"], 1)
        self.assertEqual(m["panels found"]["share"], 0.5)
        self.assertEqual(m["sorting: pictures with a chart passed on"]["good"], 1)
        lost = score.metrics(score.grade(it, {"charts": [], "sorted": "not_chart"}, roles.role))
        self.assertEqual(lost["sorting: pictures with a chart passed on"]["share"], 0)
        simulated = run.run("dev", 1)["all"]
        self.assertEqual(simulated["sorting: pictures with a chart passed on"]["of"], 0)

    def test_the_simulated_second_look_asks_where_the_number_is(self):
        p, q = panel("AAAA", ("5.25", "line", 0.5)), panel("BBBB", ("7.25", "cursor", 0.5))
        it = charts.Item("x", "x", True, [p, q])
        exact = simulate.Rates(both=0, fooled=0, swayed=0)
        rows = ("5.25 | line | chart: AAAA Daily", "5.25 | line | chart: BBBB Daily", "7.25 | last price | chart: BBBB Daily",
                "7.25 | cursor readout | chart: BBBB Daily", "7.25 | cursor readout | chart: BBBB Weekly")  # fmt: skip
        text = "The list, as data:\n" + "\n".join(f"{n}. {r}" for n, r in enumerate(rows, 1))
        with mock.patch.object(simulate, "Rates", lambda: exact):
            got, _ = simulate.second_look(it)("opus", [], text, None)
        self.assertEqual([x["answer"] for x in got["items"]], ["yes", "no", "no", "yes", "no"])

    def test_every_criterion_is_a_measured_one(self):
        m = run.run("dev", 1)
        self.assertEqual(set(run.judged(m)), set(run.CRITERIA))
        short = {
            k: {"good": 1169, "of": 1199} for k in run.CRITERIA
        }  # 97.498%, which rounds to 97.5%
        self.assertFalse(run.judged({"all": short})["confirmed numbers right"][2])
        self.assertTrue(run.judged({"all": short})["labels confirmed right"][2])
        nothing = {"all": score.metrics(Counter())}
        self.assertFalse(any(met for _, _, met in run.judged(nothing).values()))


# --- 4. Matching ----------------------------------------------------------------------------------
class Matching(unittest.TestCase):
    def test_a_currency_pair_has_a_direction(self):
        for a, b, same in (
            ("EUR USD", "USD EUR", False), ("EUR/USD", "USD/EUR", False), ("EURUSD", "USD EUR", False),
            ("EUR USD", "EUR/USD", True), ("EUR USD", "EURUSD", True), ("EUR-USD", "EUR/USD", True),
            ("AUD NZD", "NZD AUD", False), ("AAA BBB", "BBB AAA", False),
            ("Asset class returns 2025", "2025 asset class returns", True),
            ("Consumer Price Index: All Items", "Consumer Price Index: All Items Less Food and Energy", False),
            ("Dow Jones Industrial Average", "Dow Jones Industrial Average Drawdown", False), ("BTC", "BTC Dominance (BTC.D)", False),
            ("S&P 500 (SPX)", "S&P 500 (SPY)", False), ("Nasdaq 100 (NDX)", "Nasdaq 100 (QQQ)", False),
            ("SP:SPX", "SPX", True), ("BINANCE:BTCUSDT", "BTCUSDT", True), ("US10Y", "US 10Y", True), ("US 2Y", "US 10Y", False),
            ("AAPL 1D", "AAPL", True), ("AAPL 1D", "AAPL Daily", True), ("AAPL 1D", "AAPL 4H", False),
            ("Dollar Yen", "Yen Dollar", False), ("Euro to Dollar", "Dollar to Euro", False), ("USDTRY", "USD/TRY", True),
            ("Apple (Weekly)", "Apple (Daily)", False), ("EUR/USD", "EUR/USD Daily", True), ("BTCUSD", "BTCUSD Bitcoin", True),
            ("IWM", "iShares Russell 2000 ETF (IWM)", True), ("GDX", "VanEck Gold Miners ETF (GDX)", True),
        ):  # fmt: skip
            self.assertEqual(numbers.same_symbol(a, b), same, (a, b))

    def test_the_scale_and_the_quote_line_are_never_confirmed(self):
        for what in ("axis tick", "plain axis number", "quote line", "number on the price axis",
                     "right axis", "grid line value", "OHLC line", "legend value",
                     "y-axis price", "price on the y-axis", "axis level", "percent scale", "axis tick near the last price",
                     "quote", "bid/ask quote", "bid price", "open price", "volume"):  # fmt: skip
            both = [chart("AAA", ("5", what))]
            self.assertEqual(statuses(combine(both, both)), [UNCONFIRMED], what)
        for what in ("tag on the price axis", "last price", "line", "highlighted axis label", "arrow at the high", "trend line",
                     "price tag on right axis", "last price on the axis", "fib fan level", "price level",
                     "ladder level on right axis", "support level on the price axis"):  # fmt: skip
            both = [chart("AAA", ("5", what))]
            self.assertEqual(statuses(combine(both, both)), [CORROBORATED], what)

    def test_two_kinds_of_label_at_once_is_no_kind(self):
        mixed, last = "last price cursor readout", "last price"
        for a, b in ((mixed, mixed), (mixed, last), (mixed, "tag"), ("cursor/last price tag", "line"),
                     ("last price ladder level", "arrow"), ("ladder level at high", "last price"), ("last price, arrow", "ladder level"), ("cursor readout", "tag")):  # fmt: skip
            r = combine([chart("AAA", ("5", a))], [chart("AAA", ("5", b))])
            self.assertFalse(CONFIRMED & set(statuses(r)), (a, b))

    def test_charts_nobody_named_need_another_reason(self):
        r = combine([chart("", "5")], [chart("", "5")])
        self.assertEqual((statuses(r), r["charts"][0]["match"]["status"]), ([UNCONFIRMED], UNCONFIRMED))  # fmt: skip
        self.assertNotIn(CORROBORATED, [f["status"] for f in r["charts"][0]["metadata"].values()])
        r = combine([chart("", "5")], [chart("AAA", "5")])
        self.assertEqual(statuses(r), [UNCONFIRMED])
        for x, y in (("Unemployment rate, percent, monthly", "Inflation rate, percent, monthly"),
                     ("Germany unemployment claims rate", "France unemployment claims rate")):  # fmt: skip
            r = combine([chart("", "5", shows=x)], [chart("", "5", shows=y)])
            self.assertEqual(statuses(r), [UNCONFIRMED], (x, y))
        told = [chart("", "5", shows="Copper to gold ratio since 1990")]
        again = [chart("", "5", shows="Ratio of copper to gold")]
        self.assertEqual(statuses(combine(told, again)), [CORROBORATED])

    def test_one_symbol_but_two_different_things_plotted(self):
        for x, y in (
            ("Closing price of the index", "Trading volume in shares"),
            ("Earnings per share", "Price/share candles"),
            ("Closing price", "RSI"),
            ("Closing price", "Market capitalization"),
            ("Closing price", "Price-to-earnings ratio"),
            ("10-year yield", "2-year yield"),
            ("Percent of stocks above 50-day average", "Percent of stocks above 200-day average"),
        ):
            r = combine([chart("AAA", "5", shows=x)], [chart("AAA", "5", shows=y)])
            self.assertEqual(statuses(r), [DISPUTED], (x, y))
        for x, y in (("Price", "Candlesticks with volume"), ("", "Price"), ("Index level", "Daily closes and moving average"),
                     ("10-year Treasury yield", "Candlestick price chart"), ("Stock price", "Stock performance since 2020"),
                     ("Bullish engulfing pattern", "Price candles"), ("Forward P/E ratio", "Forward earnings multiple"),
                     ("Consumer confidence survey", "Consumer confidence index"), ("Export volume", "Export levels"),
                     ("Price with 50-day average", "Price with 200-day average"), ("Breakout with profit target", "Price with resistance")):  # fmt: skip
            r = combine([chart("AAA", "5", shows=x)], [chart("AAA", "5", shows=y)])
            self.assertEqual(statuses(r), [CORROBORATED], (x, y))

    def test_same_model_readings_do_not_corroborate_a_chart(self):
        r = combine([chart("AAA", "5")], [chart("AAA", "5")], distinct=False)
        self.assertEqual((r["charts"][0]["match"]["status"], statuses(r)), (OBSERVED, [OBSERVED]))

    def test_readable_numbers_that_clash_make_a_picture_unclear(self):
        a, b = ["15", "25", "35", "45", "50"], ["10", "20", "31.5", "42.75", "50"]
        self.assertTrue(combine([chart("AAA", *a)], [chart("AAA", *b)])["unclear"])
        more = [str(n) for n in range(100, 107)]  # 3 of 10 clash: below a third
        r = combine([chart("AAA", "15", "25", "35", *more)], [chart("AAA", "10", "20", "31.5", *more)])  # fmt: skip
        self.assertFalse(r["unclear"])

    def test_numbers_only_one_reading_has_are_no_clash(self):
        a = [chart("AAA", "50", "15", "25", "35", "45")]
        self.assertFalse(combine(a, [chart("AAA", "50")])["unclear"])
        self.assertFalse(combine(a, [chart("AAA", "50", "115", "125", "135")])["unclear"])

    def test_the_share_of_clashes_does_not_depend_on_the_models(self):
        same = [str(n) for n in range(100, 150)]
        a, b = [chart("AAA", "15", "25", "35", *same)], [chart("AAA", "17", "27", "37", *same)]
        self.assertFalse(combine(a, b)["unclear"])
        self.assertFalse(combine(a, b, distinct=False)["unclear"])
        b[0]["symbol"] = "BBB"
        self.assertFalse(combine(a, b)["unclear"])

    def test_a_digit_one_could_not_read_and_the_scale_are_no_clash(self):
        a = [chart("AAA", "15.?", "25.?", "35.?", "40", "50", "60")]
        self.assertFalse(combine(a, [chart("AAA", "15.7", "25.7", "35.7", "40", "50", "60")])["unclear"])  # fmt: skip
        ticks = [[chart("AAA", "50", *((v, "axis tick") for v in vs))] for vs in (("1", "2", "3"), ("4", "5", "6"))]  # fmt: skip
        self.assertFalse(combine(*ticks)["unclear"])

    def test_other_ways_to_write_a_bar_size(self):
        for a, b, same in (("H4", "4h", True), ("D1", "Daily", True), ("M15", "15 min", True), ("Daily chart", "Daily", True),
                           ("15 Min Bars", "15 min", True), ("M1", "1M", False), ("15", "15 min", True), ("MN", "1M", True)):  # fmt: skip
            self.assertEqual(numbers.timeframe(a) == numbers.timeframe(b), same, (a, b))


class SecondLook(unittest.TestCase):
    def asked(self, a, b):
        return [q.level["value"] for q in crosscheck.questions(combine(a, b))]

    def test_nothing_is_asked_if_the_question_fits_two_charts(self):
        """It names the symbol and the bar size, so two charts that share both can't be told apart."""
        for one, other in (
            ({"shows": "Closing price"}, {"shows": "Trading volume"}),
            ({"chart_date": "2025-01-01"}, {"chart_date": "2026-01-01"}),
        ):
            a = [chart("AAA", "11.25", "57.25", **one), chart("AAA", "33.5", "44.5", **other)]
            b = [chart("AAA", "11.25", **one), chart("AAA", "33.5", "44.5", **other)]
            self.assertEqual(self.asked(a, b), [])
        a = [chart("AAA", "11.25", "57.25"), chart("AAA", "33.5", timeframe="Weekly")]
        b = [chart("AAA", "11.25"), chart("AAA", "33.5", timeframe="Weekly")]
        self.assertEqual(self.asked(a, b), ["57.25"])

    def test_two_altered_copies_are_needed(self):
        taken = [str(n) for n in range(10) if n != 5]
        self.assertEqual(self.asked([chart("AAA", "11.25", "6", *taken[:5])], [chart("AAA", "11.25", *taken[:5])]), ["6"])  # fmt: skip
        self.assertEqual(self.asked([chart("AAA", "11.25", "6", "5", "7")], [chart("AAA", "11.25", "5", "7")]), [])  # fmt: skip


# --- 5. Saved records -----------------------------------------------------------------------------
class Records(Case):
    def setUp(self):
        super().setUp()
        self.process({"1": mail("a", png(picture(1)))}, Claude(TWO, real=["57.25"]))
        pipeline.check(self.cfg, 1, Claude(TWO, real=["57.25"]))
        workspace.add(self.cfg, "problems.jsonl", {"file": "0" * 64 + ".png", "stage": "read", "why": "x"})  # fmt: skip

    def refused(self, name, change):
        """The changed row is reported with its line, repair sets it aside, and the next run works."""
        with open(self.cfg.path(name), "rb") as fh:
            before = fh.read()
        row = self.rows(name)[-1]
        change(row)
        store.write(self.cfg.path(name), json.dumps(row) + "\n")
        with self.subTest(file=name, row=json.dumps(row)[:300]):
            with self.assertRaisesRegex(WorkspaceError, f"{name} is damaged at line 1.*repair"):
                workspace.rows(self.cfg, name)
            self.assertEqual(cli._repair(self.cfg), EXIT_OK)
            self.assertEqual(workspace.rows(self.cfg, name), [])
            workspace.state(self.cfg)
        store.write(self.cfg.path(name), before)

    def test_every_required_field_and_its_type(self):
        """Take away or break every field of every kind of row, except the ones that may be absent."""
        free = {
            "emails.jsonl": {"schema", "linked_images", "unparsed"},
            "sorted.jsonl": {"schema", "why"},
            "reads.jsonl": set(),
            "partial.jsonl": {"schema"},
            "problems.jsonl": {"schema", "why"},
            "checks.jsonl": {"schema", "seed", "at", "config", "differences"},
        }
        for name, optional in free.items():
            for key in self.rows(name)[-1]:
                if key not in optional:
                    self.refused(name, lambda r, k=key: r.pop(k))
                if key not in ("seed", "at", "config", "differences"):
                    self.refused(name, lambda r, k=key: r.update({k: {"a": None}}))

    def test_a_format_that_does_not_exist(self):
        for name in workspace.CHECKS:
            if name != "runs.jsonl":
                for bad in (None, 0, 1, "2", True):
                    self.refused(name, lambda r, b=bad: r.update(schema=b))

    def test_a_row_from_a_newer_version_is_never_set_aside(self):
        store.append(self.cfg.path("reads.jsonl"), {"schema": schema.SCHEMA_VERSION + 1, "new": 1})
        before = self.text("reads.jsonl")
        for step in (workspace.state, cli._repair):
            with self.assertRaisesRegex(WorkspaceError, "newer version"):
                step(self.cfg)
        self.assertEqual(self.text("reads.jsonl"), before)

    def test_pictures_of_an_email(self):
        for bad in ({"file": "a" * 64 + ".png"}, {"file": "a" * 64 + ".png", "sha256": "b" * 64}, {"sha256": "a" * 64}, "x", None):  # fmt: skip
            self.refused("emails.jsonl", lambda r, b=bad: r.update(images=[b]))
        for when in (-1, 10**18, 1.5, True):
            self.refused("emails.jsonl", lambda r, w=when: r.update(date_ms=w))

    def test_labels_and_repeats(self):
        name = self.rows("sorted.jsonl")[0]["file"]
        for bad in ({"label": "new"}, {"label": "skipped"}, {"label": "repeat"}, {"label": "repeat", "of": name}, {"label": "repeat", "of": "../x"}, {"of": []}):  # fmt: skip
            self.refused("sorted.jsonl", lambda r, b=bad: r.update(b))

    def test_a_repeat_of_an_image_without_a_record_is_sorted_again(self):
        name = self.rows("sorted.jsonl")[0]["file"]
        os.unlink(self.cfg.path("reads.jsonl"))
        row = {"file": name, "label": "repeat", "of": "f" * 64 + ".png"}
        workspace.add(self.cfg, "sorted.jsonl", row)
        self.assertEqual(workspace.state(self.cfg).unsorted(), [name])

    def test_status_and_evidence_have_to_agree(self):
        def level(n, **change):
            return lambda r: r["result"]["charts"][0]["levels"][n].update(change)

        def votes(r):
            r["result"]["charts"][0]["levels"][1]["evidence"][-1]["votes"][0]["model"] = "sonnet-1"
            for v in r["result"]["charts"][0]["levels"][1]["evidence"][-1]["votes"]:
                v["model"] = "sonnet-1"

        def said(entries):
            both = [{"value": v, "what": w} for v, w in entries]
            return level(0, evidence=[{"status": CORROBORATED, "readings": both}])

        def vote(real, **change):
            def broken(r):
                step = r["result"]["charts"][0]["levels"][1]["evidence"][-1]
                for v in step["votes"]:
                    if v["real"] is real:
                        v.update(change)

            return broken

        def no_copies(r):
            step = r["result"]["charts"][0]["levels"][1]["evidence"][-1]
            step["votes"] = [v for v in step["votes"] if v["real"]]

        def only_presence(r):  # everything else is as it would be with one model
            r.update(models=["m-1", "m-1"], second_look="not needed")
            c = r["result"]["charts"][0]
            for f in (*c["metadata"].values(), c["match"]):
                f["status"] = OBSERVED
            c["levels"] = []

        row = self.rows("reads.jsonl")[-1]
        self.assertEqual(statuses(row["result"]), [CORROBORATED, SECOND_LOOK])
        for change in (
            level(0, status=UNCONFIRMED), level(0, sure=False), level(0, status="certain"), level(0, evidence=[]),
            level(0, evidence=[{"status": CORROBORATED, "readings": [{"value": "1", "what": ""}, None]}]),
            level(1, evidence=[{"status": SECOND_LOOK}]), votes, level(0, value=""), level(0, value="999"), level(1, value="999"),
            said([("1", "line"), ("2", "cursor")]), said([("11.25", "line"), ("11.25", "cursor")]), vote(False, answer="yes"),
            vote(True, shown="999"), lambda r: r["calls"][0].update(claude_code=["x"]), lambda r: r.update(calls="x"),
            lambda r: [got.update(charts=[], is_chart=False) for got in r["raw"]], lambda r: r["raw"][0]["charts"][0].pop("levels"),
            only_presence, no_copies, lambda r: r["result"].update(unclear=True), lambda r: r["result"].pop("unclear"),
            lambda r: r["result"]["charts"][0]["match"].update(status=DISPUTED), lambda r: r["result"]["charts"][0].pop("match"),
            lambda r: r["raw"][0]["charts"][0]["levels"][0].update(value="8"), lambda r: r["calls"][1].update(model="opus-1"),
            level(0, what="~ line"), lambda r: r["result"]["charts"][0].update(arithmetic=-1), lambda r: r["result"].update(sender_says_readings=[1]),
            lambda r: r.update(models=["opus-1", "opus-1"]), lambda r: r.update(models=["opus", "sonnet"]),
            lambda r: r.update(models=["opus-1"]), lambda r: r.update(second_look="not needed"), lambda r: r.update(second_look="?"),
            lambda r: r["result"].update(is_chart=False), lambda r: r["result"]["presence"].update(status="x"),
            lambda r: r["result"]["charts"][0].update(direction="sideways"),
            lambda r: r["result"]["charts"][0].update(chart_date="2026-02-30"),
            lambda r: r["result"]["charts"][0]["metadata"].pop("symbol"),
        ):  # fmt: skip
            self.refused("reads.jsonl", change)

    def test_a_corrupt_saved_answer(self):
        for change in (
            lambda r: r.update(answer={"items": [{"number": 1}]}), lambda r: r.update(answer="yes"),
            lambda r: r["call"].update(claude_code=["x"]),
        ):  # fmt: skip
            self.refused("partial.jsonl", change)
        store.write(self.cfg.path("partial.jsonl"), json.dumps(self.rows("partial.jsonl")[0]) + "\n")  # fmt: skip
        for change in (
            lambda r: r["reading"].update(charts=[]), lambda r: r["reading"]["charts"][0].pop("levels"),
            lambda r: r["reading"]["charts"][0].update(uncertain=[1]),
            lambda r: r["reading"]["charts"][0]["levels"][0].update(value="\ud800"),
        ):  # fmt: skip
            self.refused("partial.jsonl", change)

    def test_counts_that_can_not_be(self):
        for bad in ({"same": 99}, {"same": -1}, {"all": 0, "same": 0}, {"confirmed_same": 9}, {"confirmed_all": 999}, {"all": True}, {"same": 0, "confirmed_same": 1}):  # fmt: skip
            self.refused("checks.jsonl", lambda r, b=bad: r.update(b))

    def test_a_bad_last_line_without_a_line_break_is_reported_too(self):
        with open(self.cfg.path("sorted.jsonl"), "a", encoding="utf-8") as fh:
            fh.write('{"schema": 2, "file": "x"}')
        with self.assertRaisesRegex(WorkspaceError, "damaged at line 2"):
            workspace.state(self.cfg)
        self.assertEqual(cli._repair(self.cfg), EXIT_OK)
        workspace.state(self.cfg)

    def test_text_that_can_not_be_written_is_replaced_not_refused(self):
        row = {**self.rows("emails.jsonl")[0], "subject": "a\ud800b"}
        workspace.add(self.cfg, "emails.jsonl", row)
        self.assertEqual(workspace.state(self.cfg).emails[0]["subject"], "a?b")

    def test_nothing_is_saved_that_the_next_run_would_refuse(self):
        with self.assertRaisesRegex(ValueError, "expected form"):
            workspace.add(self.cfg, "sorted.jsonl", {"file": "x", "label": "chart"})

    def test_rows_from_before_0_2_still_work(self):
        new = self.rows("reads.jsonl")[-1]
        c = {"symbol": "AAA", "levels": [{"value": "5", "what": "line", "sure": True}, {"value": "6"}]}  # fmt: skip
        old = {"file": new["file"], "email": "1", "model": "opus", "result": {"charts": [c]}}
        store.write(self.cfg.path("reads.jsonl"), json.dumps(old) + "\n")
        for name in ("emails.jsonl", "sorted.jsonl"):
            rows = [
                {k: -5 if k == "date_ms" else v for k, v in r.items() if k != "schema"}
                for r in self.rows(name)
            ]
            store.write(self.cfg.path(name), "".join(json.dumps(r) + "\n" for r in rows))
        self.assertEqual(statuses(workspace.state(self.cfg).reads[new["file"]]["result"]), ["legacy", UNCONFIRMED])  # fmt: skip
        self.assertEqual(workspace.state(self.cfg).emails[0]["date_ms"], 0)
        odd = {**old, "calls": "x"}  # never written by that version: left out, not a crash
        store.write(self.cfg.path("reads.jsonl"), json.dumps(odd) + "\n")
        self.assertEqual(self.report()["chart_entries"], 1)
        for change in ({"arithmetic": -1}, {"symbol": 5}, {"uncertain": "x"}, {"levels": [{"value": 5}]}):  # fmt: skip
            self.refused("reads.jsonl", lambda r, x=change: r["result"]["charts"][0].update(x))

    def report(self):
        return report.build(self.cfg)


class LongAndOdd(Case):
    def test_a_second_look_at_many_numbers(self):
        found = [f"{n}1.25" for n in range(10, 60)]
        two = {"opus": reading(chart("AAA", "11.25", *found)), "sonnet": reading(chart("AAA", "11.25"))}  # fmt: skip
        self.process({"1": mail("a", png(picture(1)))}, Claude(two, real=found))
        row = self.rows("reads.jsonl")[-1]
        self.assertEqual((row["second_look"], statuses(row["result"]).count(SECOND_LOOK)), ("done", 50))  # fmt: skip

    def test_an_email_with_an_endless_picture_type(self):
        odd = mail("a", png(picture(1))).replace(b"image/png", b"image/" + b"a" * 300)
        self.assertEqual(self.fetch({"1": odd, "2": mail("b")})[1], (2, 0))


class ExitCodes(Case):
    def command(self, *args):
        config = os.path.join(self.dir, "config.toml")
        with open(config, "w") as fh:
            fh.write('senders = ["news@example.com"]\nafter = "2026/01/01"\n[reader]\nsend_to_claude = true\n')  # fmt: skip
        with (
            mock.patch.object(reader, "preflight", lambda m: "9"),
            mock.patch.object(reader, "ask", Claude()),
        ):
            return cli.main([*args, "--config", config])

    def test_an_image_that_is_gone_is_a_failure(self):
        self.fetch({"1": mail("a", png(picture(1))), "2": mail("b", png(picture(2)))})
        os.unlink(self.cfg.path("images", self.rows("emails.jsonl")[0]["images"][0]["file"]))
        for _ in range(2):  # and stays one
            self.assertEqual(self.command("sort"), EXIT_PARTIAL)
        self.assertIn("1 images failed", self.out.getvalue())
        self.assertIn("2 (1 after a problem, 1 not started yet)", self.out.getvalue())
        self.assertIn("(1 after a problem, 1 not started yet)", self.text("results", "SUMMARY.md"))
        self.assertEqual(self.rows("runs.jsonl")[-1]["exit_code"], EXIT_PARTIAL)

    def test_a_limit_is_not_a_failure(self):
        self.fetch({str(i): mail("a", png(picture(i))) for i in range(3)})
        self.assertEqual(self.command("sort"), EXIT_OK)
        self.assertEqual(self.command("read", "--limit", "1"), EXIT_OK)
        said = self.out.getvalue()
        self.assertIn("2 more images wait to be read: this run reads at most 1", said)
        self.assertIn("2 (0 after a problem, 2 not started yet)", said)
