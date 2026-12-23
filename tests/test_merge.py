"""Unit: two readings are combined without mistaking equal numbers for equal facts."""

import itertools
import unittest

from email_charts import merge, numbers, pipeline
from email_charts.schema import (
    CORROBORATED,
    DISPUTED,
    INFERRED,
    LEGACY,
    OBSERVED,
    SECOND_LOOK,
    UNCONFIRMED,
    is_confirmed,
)
from tests.support import chart, reading


def combine(a, b):
    return pipeline.combine(a, b)


def statuses(result):
    return [(c["symbol"], x["value"], x["status"]) for c in result["charts"] for x in c["levels"]]


class SameNumberIsNotSameFact(unittest.TestCase):
    def test_different_symbols(self):
        r = combine(reading(chart("AAA", "100")), reading(chart("BBB", "100")))
        self.assertEqual(statuses(r), [("AAA", "100", DISPUTED)])
        self.assertIn("symbol: read as AAA and BBB", r["charts"][0]["uncertain"])

    def test_different_timeframes(self):
        r = combine(reading(chart("AAA", "100")), reading(chart("AAA", "100", timeframe="Weekly")))
        self.assertEqual(statuses(r), [("AAA", "100", DISPUTED)])

    def test_different_kinds_of_label(self):
        a, b = (reading(chart("AAA", ("100", what))) for what in ("cursor readout", "last price"))
        r = combine(a, b)
        self.assertEqual(statuses(r), [("AAA", "100", DISPUTED)])
        self.assertIn("100: read as cursor readout and last price", r["charts"][0]["uncertain"])

    def test_a_tag_fits_what_it_marks_but_the_label_stays_uncorroborated(self):
        r = combine(
            reading(chart("AAA", ("100", "tag"))), reading(chart("AAA", ("100", "last price")))
        )
        x = r["charts"][0]["levels"][0]
        self.assertEqual(x["status"], CORROBORATED)
        self.assertIn("not corroborated", x["evidence"][-1]["label"])

    def test_one_occurrence_vouches_for_one(self):
        r = combine(reading(chart("AAA", "100", "100")), reading(chart("AAA", "100")))
        self.assertEqual([x[2] for x in statuses(r)], [CORROBORATED, UNCONFIRMED])

    def test_two_occurrences_vouch_for_two(self):
        r = combine(reading(chart("AAA", "100", "100")), reading(chart("AAA", "100", "100")))
        self.assertEqual([x[2] for x in statuses(r)], [CORROBORATED] * 2)

    def test_number_elsewhere_in_the_picture_does_not_count(self):
        a = reading(chart("AAA", "7", "100"), chart("BBB", "8"))
        b = reading(chart("AAA", "7"), chart("BBB", "8", "100"))
        got = dict.fromkeys((s, v) for s, v, _ in statuses(combine(a, b)))
        self.assertIn(("BBB", "100"), got)
        for s, v, status in statuses(combine(a, b)):
            self.assertEqual(status, DISPUTED if v == "100" else CORROBORATED, (s, v))


class Panels(unittest.TestCase):
    def test_unrelated_panels_are_not_paired(self):
        a = reading(chart("AAA", "1"), chart("BBB", "2"))
        b = reading(chart("CCC", "3"), chart("DDD", "4"))
        self.assertEqual(merge.pairs(a["charts"], b["charts"]), [])
        r = combine(a, b)
        self.assertEqual(len(r["charts"]), 4)
        self.assertEqual({x[2] for x in statuses(r)}, {UNCONFIRMED})

    def test_order_does_not_matter(self):
        a = reading(chart("AAA", "1"), chart("BBB", "2"))
        b = reading(chart("BBB", "2"), chart("AAA", "1"))
        self.assertEqual({x[2] for x in statuses(combine(a, b))}, {CORROBORATED})

    def test_exact_symbol_beats_a_longer_name(self):
        a = reading(chart("AAA", "1"), chart("AAA Index", "2"))
        b = reading(chart("AAA Index", "2"), chart("AAA", "1"))
        self.assertEqual({x[2] for x in statuses(combine(a, b))}, {CORROBORATED})

    def test_a_split_picture_loses_nothing_and_says_where_numbers_moved(self):
        a = reading(chart("AAA", "100", "55"))
        b = reading(chart("AAA", "100"), chart("RSI", "55"))
        r = combine(a, b)
        self.assertEqual(
            statuses(r),
            [("AAA", "100", CORROBORATED), ("AAA", "55", DISPUTED), ("RSI", "55", DISPUTED)],
        )
        self.assertEqual(r["charts"][0]["levels"][1]["evidence"][-1]["about"], "panel")

    def test_identical_panels_are_ambiguous(self):
        one = chart("", "5", timeframe="", shows="Price of X")
        r = combine(reading(one, one), reading(one, one))
        self.assertEqual({x[2] for x in statuses(r)}, {DISPUTED})
        self.assertIn("several similar charts", " ".join(r["charts"][0]["uncertain"]))

    def test_a_conflicting_name_can_be_outweighed_by_many_equal_numbers_but_stays_disputed(self):
        a = reading(chart("AAA", "1", "2", "3"), chart("CCC", "9"))
        b = reading(chart("AAB", "1", "2", "3"), chart("CCC", "9"))
        r = combine(a, b)
        self.assertEqual(len(r["charts"]), 2)
        self.assertEqual({x[2] for x in statuses(r)[:3]}, {DISPUTED})

    def test_chart_or_no_chart_is_flagged_both_ways(self):
        a, b = reading(chart("AAA", "100")), reading()
        for r in (combine(a, b), combine(b, a)):
            self.assertTrue(r["is_chart"])
            self.assertEqual(r["presence"]["status"], DISPUTED)
            self.assertIn("found no chart", r["charts"][0]["uncertain"][0])
            self.assertEqual(statuses(r), [("AAA", "100", UNCONFIRMED)])
        both = combine(b, b)
        self.assertEqual((both["is_chart"], both["presence"]["status"]), (False, CORROBORATED))

    def test_a_toss_up_spreads_to_charts_it_could_involve(self):
        a = [
            chart("AAA", "5.25", "7.75"),
            chart("AAA", "5.25", "7.75"),
            chart("AAA", "5.25", "9.10"),
        ]
        b = [chart("AAA", "5.25", "7.75"), chart("AAA", "5.25"), chart("AAA", "9.10", "7.75")]
        seen = set()
        for x in itertools.permutations(a):
            for y in itertools.permutations(b):
                r = combine(reading(*x), reading(*y))
                seen.add(tuple(sorted(v for _, v, s in statuses(r) if s == CORROBORATED)))
        self.assertEqual(len(seen), 1)

    def test_what_a_chart_shows_and_its_date_tell_twins_apart(self):
        def two(first, second, **k):
            (n1, v1), (n2, v2) = (
                k.items() if k else (("shows", "Candles"), ("shows ", "RSI oscillator"))
            )
            return reading(
                chart("AAA", first, **{n1.strip(): v1}), chart("AAA", second, **{n2.strip(): v2})
            )

        for k in ({}, {"chart_date": "2025-01-01", "chart_date ": "2026-05-01"}):
            r = combine(two("100", "50", **k), two("50", "100", **k))
            self.assertEqual({s for _, _, s in statuses(r)}, {DISPUTED}, k)
            r = combine(two("100", "50", **k), two("100", "50", **k))
            self.assertEqual({s for _, _, s in statuses(r)}, {CORROBORATED}, k)

    def test_a_misread_date_that_fits_no_sibling_is_only_noted(self):
        first = chart("AAA", "100", "110", chart_date="2026-06-26")
        other = chart("AAA", "50", "55", chart_date="2026-05-01")
        r = combine(reading(first, other), reading({**first, "chart_date": "2026-06-28"}, other))
        self.assertEqual({s for _, _, s in statuses(r)}, {CORROBORATED})
        self.assertEqual(r["charts"][0]["chart_date"], "2026-06")
        self.assertIn("chart date: read as 2026-06-26 and 2026-06-28", r["charts"][0]["uncertain"])

    def test_wording_matters_only_where_there_are_twins(self):
        r = combine(
            reading(chart("AAA", "5", shows="Candles")),
            reading(chart("AAA", "5", shows="OHLC bars")),
        )
        self.assertEqual(statuses(r)[0][2], CORROBORATED)


class Metadata(unittest.TestCase):
    def test_descriptions_need_more_than_one_word_in_common(self):
        def shows(x, y):
            r = combine(reading(chart(shows=x)), reading(chart(shows=y)))
            return r["charts"][0]["metadata"]["shows"]["status"]

        self.assertEqual(shows("Unemployment rate", "Inflation rate"), UNCONFIRMED)
        self.assertEqual(shows("Unemployment rate", "Unemployment rate, monthly"), CORROBORATED)
        self.assertEqual(shows("Bond yields", "RSI oscillator"), DISPUTED)

    def test_notes_that_differ_in_a_sign_or_script_are_both_kept(self):
        x, y = (
            ["\u652f\u6301\u7dda", "up +5%", "Buy > 50"],
            ["\u62b5\u6297\u7dda", "up -5%", "Buy < 50"],
        )
        r = combine(reading(chart(written_notes=x)), reading(chart(written_notes=y)))
        self.assertEqual(r["charts"][0]["written_notes"], x + y)

    def test_both_versions_of_what_the_sender_says_are_kept(self):
        r = combine(reading(chart(), sender_says="up"), reading(chart(), sender_says="down"))
        self.assertEqual(r["sender_says_readings"], ["up", "down"])

    def test_every_disagreement_is_noted(self):
        other = {
            "symbol": "BBB",
            "timeframe": "Weekly",
            "chart_date": "2026-01-31",
            "source": "Site B",
            "shows": "Volume",
            "first_year": "2024",
            "last_year": "2027",
            "direction": "down",
        }
        c = combine(reading(chart("AAA", source="Place A")), reading(chart(**other)))["charts"][0]
        self.assertEqual({v["status"] for v in c["metadata"].values()}, {DISPUTED})
        self.assertEqual(len([u for u in c["uncertain"] if "read as" in u]), 8)
        self.assertEqual((c["first_year"], c["last_year"], c["direction"]), ("", "", ""))
        self.assertEqual(c["chart_date"], "2026-01")  # the part both agree on

    def test_agreement_is_marked_and_blank_fields_are_not_confirmed(self):
        c = combine(reading(chart("AAA")), reading(chart("AAA")))["charts"][0]
        self.assertEqual(c["metadata"]["symbol"]["status"], CORROBORATED)
        self.assertEqual(c["metadata"]["source"]["status"], UNCONFIRMED)
        self.assertEqual(c["uncertain"], [])

    def test_one_sided_fields_and_notes_are_kept_and_marked(self):
        a = reading(chart("AAA", source="", written_notes=["Note"]))
        b = reading(chart("AAA", source="Site", written_notes=["note!", "Other"]))
        c = combine(a, b)["charts"][0]
        self.assertEqual((c["source"], c["metadata"]["source"]["status"]), ("Site", UNCONFIRMED))
        self.assertEqual(c["written_notes"], ["Note", "Other"])
        self.assertIn("note in the second reading only: Other", c["uncertain"])


class NeverConfirmed(unittest.TestCase):
    BAD = ("~40", "about 40", "≈40", "high", "N/A", "4?.5", "", "٤٠", "10²", "40 (est.)")

    def test_estimates_and_words_even_when_both_agree(self):
        for v in self.BAD:
            r = combine(reading(chart("AAA", v)), reading(chart("AAA", v)))
            self.assertFalse(any(x["sure"] for x in r["charts"][0]["levels"]), v)

    def test_values_judged_from_the_axis(self):
        r = combine(*[reading(chart("AAA", ("40", "line, read from the axis")))] * 2)
        self.assertEqual(statuses(r)[0][2], UNCONFIRMED)

    def test_one_reading_is_only_observed(self):
        r = combine(reading(chart("AAA", "100", "~40")), None)
        self.assertEqual([x[2] for x in statuses(r)], [OBSERVED, UNCONFIRMED])
        self.assertEqual(r["charts"][0]["metadata"]["symbol"]["status"], OBSERVED)

    def test_one_model_twice_is_not_two_witnesses(self):
        a = reading(chart("AAA", "100"))
        r = pipeline.combine(a, a, independent=False)
        self.assertEqual(statuses(r)[0][2], OBSERVED)
        self.assertEqual(r["charts"][0]["metadata"]["symbol"]["status"], OBSERVED)

    def test_only_two_statuses_count_as_confirmed(self):
        sure = [
            s
            for s in (OBSERVED, CORROBORATED, SECOND_LOOK, INFERRED, DISPUTED, UNCONFIRMED, LEGACY)
            if is_confirmed({"status": s})
        ]
        self.assertEqual(sure, [CORROBORATED, SECOND_LOOK])

    def test_values_that_only_look_alike(self):
        for x, y in (
            ("1.5M", "1.5B"), ("1.5K", "1.5"), ("1.5 million", "1.5"), ("5%", "5"), ("- 5.00", "5.00"),
            ("\u20135.00", "5.00"), ("\u22125.00", "5.00"), ("(5.00)", "5.00"), ("50", ".50"), ("1,50", "150"),
            ("10 20", "1020"), ("5 to 10", "5, 10"), (">40", "<40"), (">40", "40"), ("\u20ac5", "$5"),
            ("1.2E+05", "1.2E-05"), ("High 5", "Low 5"), ("\u223c40", "40"), ("40ish", "40"),
            ("minus 5.25", "5.25"), ("5.25 mln", "5.25"), ("5.25 bln", "5.25"), ("5 cents", "5"),
            ("5 per cent", "5"), ("5 basis points", "5"), ("5 below zero", "5"), ("\u00b140", "40"),
        ):  # fmt: skip
            for p, q in ((x, y), (y, x)):
                r = combine(reading(chart("AAA", p)), reading(chart("AAA", q)))
                self.assertFalse(any(map(is_confirmed, r["charts"][0]["levels"])), (p, q))

    def test_the_same_value_written_differently(self):
        for x, y in (
            ("1,234.50", "1234.50"), ("$1,234.50", "1234.50"), (".50", "0.50"), ("\u22125.00", "-5.00"),
            ("- 5.00", "-5.00"), ("5 %", "5%"), ("Target ($56.38)", "$56.38"), ("Stop: 12", "12"),
        ):  # fmt: skip
            r = combine(reading(chart("AAA", x)), reading(chart("AAA", y)))
            self.assertEqual([s for _, _, s in statuses(r)], [CORROBORATED], (x, y))


class Digits(unittest.TestCase):
    def test_a_leading_dot(self):
        r = combine(reading(chart("AAA", ".52")), reading(chart("AAA", "0.57")))
        self.assertEqual(statuses(r), [("AAA", "0.5?", DISPUTED)])

    def test_clashing_digits_become_question_marks(self):
        a = reading(chart("AAA", "5,731.51", "318.52", "99.1", "5"))
        b = reading(chart("AAA", "318.51", "5731.81", "99.1", "7.25"))
        self.assertEqual(
            [x[1:] for x in statuses(combine(a, b))],
            [
                ("5,731.?1", DISPUTED),
                ("318.5?", DISPUTED),
                ("99.1", CORROBORATED),
                ("5", UNCONFIRMED),
                ("7.25", UNCONFIRMED),
            ],
        )

    def test_minus_signs_count(self):
        r = combine(reading(chart("AAA", "-12.5")), reading(chart("AAA", "12.5")))
        self.assertFalse(any(x["sure"] for x in r["charts"][0]["levels"]))

    def test_a_label_around_the_number_does_not_matter(self):
        r = combine(reading(chart("AAA", "Target ($56.38)")), reading(chart("AAA", "$56.38")))
        self.assertEqual(statuses(r), [("AAA", "Target ($56.38)", CORROBORATED)])

    def test_evidence_keeps_both_originals(self):
        r = combine(reading(chart("AAA", "15")), reading(chart("AAA", "16")))
        said = r["charts"][0]["levels"][0]["evidence"][0]["readings"]
        self.assertEqual([x["value"] for x in said], ["15", "16"])


class Estimates(unittest.TestCase):
    def test_estimates_in_words(self):
        for value, what in (
            ("nearly 40", "label"), ("almost 40", "label"), ("40", "value read from axis"),
            ("40", "read off the y-axis"), ("40", "measured against price scale"), ("40", "interpolated"),
            ("40", "read off left hand axis"), ("40", "read from right-hand axis"), ("near 40", "label"),
            ("40 or so", "label"),
        ):  # fmt: skip
            r = combine(*[reading(chart("AAA", (value, what))) for _ in range(2)])
            self.assertEqual([s for _, _, s in statuses(r)], [UNCONFIRMED], (value, what))
        for what in ("price tag on the axis", "last price at 4:00 PM EST", "label near the top"):
            self.assertEqual(numbers.why_not_a_number("40", what), "", what)


class Names(unittest.TestCase):
    def test_timeframes(self):
        for group in (("Daily", "1D", "1 day", "D", "1D (Daily)"), ("1 hour", "60 min", "Hourly"),
                      ("M", "Monthly", "1M"), ("15m", "15 min")):  # fmt: skip
            self.assertEqual(len({numbers.timeframe(x) for x in group}), 1, group)
        for a, b in (("15m", "15M"), ("1.5h", "15h"), ("\u65e5\u8db3", "\u9031\u8db3")):
            self.assertNotEqual(numbers.timeframe(a), numbers.timeframe(b))
        self.assertEqual(numbers.timeframe("1.5h"), numbers.timeframe("90 min"))

    def test_symbols(self):
        same = (
            ("$AAA.X", "aaa"),
            ("SPX", "S&P 500"),
            ("AAA", "AAA Corp"),
            ("A / B", "A, B"),
            ("/ES", "ES"),
            ("S&P 500 Index (SPX)", "S&P 500"),
            ("SPX S&P 500 Large Cap Index", "$SPX"),
            ("Apple Inc. (AAPL)", "AAPL"),
            ("2025 returns by asset class", "Asset class returns 2025 (by region)"),
            ("VIX", "CBOE Volatility Index (VIX)"),
            ("\u65e5\u7d4c", "\u65e5\u7d4c"),
            ("CPI (US)", "CPI"),
            ("AAPL, NASDAQ", "AAPL"),
            ("NASDAQ:AAPL", "AAPL"),
            ("Apple Inc. (AAPL)", "AAPL Apple Computer Inc."),
            ("SPX (Daily)", "S&P 500 (1D)"),
            ("Gold | USD", "Gold"),
            ("GM", "General Motors (GM)"),
            ("GS", "Goldman Sachs Group (GS)"),
            ("IP", "International Paper (IP)"),
            ("NDX", "Nasdaq 100"),
            ("S&P500", "SPX"),
            ("U.S. CPI", "US CPI"),
            ("EUR/USD", "EURUSD"),
            ("AAPL NASDAQ", "AAPL"),
            ("/SI Silver Futures", "SI"),
            ("$TNX CBOE 10-Year US Treasury Yield INDX", "$TNX"),
        )
        different = (
            ("CPI (US)", "PPI (US)"),
            ("CPI (US)", "CPI (UK)"),
            ("CPI (YoY)", "CPI (MoM)"),
            ("NYSE Composite", "Nasdaq Composite"),
            ("NYSE Advance-Decline Line", "Nasdaq Advance-Decline Line"),
            ("Nasdaq 100", "NYSE 100"),
            ("Treasury Yield (10Y)", "Treasury Yield (2Y)"),
            ("S&P 500 (Equal Weight)", "S&P 500"),
            ("VIX Futures", "VIX"),
            ("MSCI World ex USA", "MSCI World"),
            ("AAPL Volume", "AAPL"),
            ("AAPL Services Revenue", "AAPL"),
            ("SPX S&P 500 Equal Weight", "SPX"),
            ("CPI, Shelter", "CPI"),
            ("CPI Core Goods", "CPI Shelter"),
            ("AAPL, NASDAQ", "MSFT, NASDAQ"),
            ("SPX (Daily)", "NDX (Daily)"),
            ("Gold | USD", "Silver | USD"),
            ("Gold | USD", "Gold | EUR"),
            ("US | CPI", "US | PPI"),
            ("Bank Research | Housing", "Bank Research | Credit"),
            ("AAA", "BBB"),
            ("AAA", "AAA/BBB"),
            ("SPX", "SPX vs VIX"),
            ("AAA/BBB", "BBB/AAA"),
            ("Gold", "Gold Miners"),
            ("S&P 500", "S&P 500 Equal Weight"),
            ("SPX volume", "S&P 500 earnings"),
            ("", ""),
            ("AAA", ""),
        )
        for a, b in same:
            self.assertTrue(numbers.same_symbol(a, b) and numbers.same_symbol(b, a), (a, b))
        for a, b in different:
            self.assertFalse(numbers.same_symbol(a, b) or numbers.same_symbol(b, a), (a, b))


if __name__ == "__main__":
    unittest.main()
