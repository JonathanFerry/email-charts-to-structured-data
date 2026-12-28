"""When two readings word one title differently, and when two charts only look like one."""

import itertools
import json
import os
import unittest

from benchmark import external, external2, external2_score
from email_charts import merge, numbers, pipeline
from email_charts.schema import CORROBORATED, is_confirmed

from .support import chart, reading

VALUES = ("12.4", "17.9", "23.1", "31.6", "8.7")
RATE = "Figure 2. Age-adjusted death rate for Parkinson disease"


def panel(title, *values, symbol="", shows="Deaths per 100,000 people"):
    return {**chart(symbol, *[(v, "bar label") for v in values]), "timeframe": "", "title": title, "shows": shows}  # fmt: skip


def merged(a, b):
    r = merge.readings(reading(*a), reading(*b))
    return [(c["match"]["status"], "by" in c["match"], sum(map(is_confirmed, c["levels"]))) for c in r["charts"]]  # fmt: skip


def one(x, y):
    """The outcome for one chart in each reading, whichever comes first."""
    (first,), (second,) = merged([x], [y]), merged([y], [x])
    assert first == second, (first, second)
    return first


class PrintedTitles(unittest.TestCase):
    def test_one_title_copied_twice_settles_different_names(self):
        for a, b in (
            (f"{RATE}: United States, 2014\u20132024", "Age-adjusted death rate for Parkinson disease, United States, 2014-2024"),
            (f"{RATE}, by sex", "FIGURE 2: Age adjusted death rate for Parkinson disease by sex"),
        ):  # fmt: skip
            x = panel(a, *VALUES, symbol="Parkinson disease death rate")
            y = panel(b, *VALUES, symbol="Age-adjusted death rate for Parkinson disease")
            self.assertEqual(one(x, y), (CORROBORATED, False, 5), (a, b))

    def test_different_titles_are_different_charts_also_with_equal_numbers(self):
        for a, b in (
            ("among men aged 65 and older", "among women aged 65 and older"),
            ("in adults ages 20\u201344", "in adults ages 45\u201364"),
            ("by sex", "by race and Hispanic origin"),
            ("United States, 2014", "United States, 2024"),
        ):
            got = one(panel(f"{RATE}, {a}", *VALUES), panel(f"{RATE}, {b}", *VALUES))
            self.assertEqual((got[1], got[2]), (False, 0), (a, b))
        got = one(panel(RATE, *VALUES), panel(RATE.replace("2", "3"), *VALUES))
        self.assertEqual((got[1], got[2]), (False, 0))

    def test_panels_under_one_title_keep_their_names(self):
        title = "Consumer price inflation, all items, percent change on a year ago"
        got = one(panel(title, *VALUES, symbol="Germany"), panel(title, *VALUES, symbol="France"))
        self.assertEqual(got[2], 0)

    def test_similar_panels_on_one_page_are_not_swapped(self):
        """Two figures of one report whose titles differ in the age group only, listed in another order."""
        titles = [f"National trends in primary payer among inpatient stays for patients aged {a} years" for a in ("18\u201344", "45\u201364")]  # fmt: skip
        values = (("9.5", "11.9", "50.5", "37.1"), ("6.1", "13.2", "57.0", "42.0"))
        a = [panel(t, *v) for t, v in zip(titles, values, strict=True)]
        b = [panel(f"Figure {n}. {t}, 2000\u20132015", *v) for n, t, v in zip((3, 4), titles, values, strict=True)]  # fmt: skip
        r = merge.readings(reading(*a), reading(*b[::-1]))
        for c, v in zip(r["charts"], values, strict=True):
            self.assertEqual({x["value"] for x in c["levels"] if is_confirmed(x)}, set(v))

    def test_a_title_given_to_the_wrong_panel_confirms_nothing_wrong(self):
        """One reader swapped the two titles: then the numbers stand under different titles in the two readings."""
        titles = [f"{RATE} among {who}" for who in ("men", "women")]
        a = [panel(t, *v) for t, v in zip(titles, (VALUES, ("5.2", "6.3", "7.7", "9.1")), strict=True)]  # fmt: skip
        b = [panel(t, *v) for t, v in zip(titles[::-1], (VALUES, ("5.2", "6.3", "7.7", "9.1")), strict=True)]  # fmt: skip
        self.assertEqual(sum(n for _, _, n in merged(a, b)), 0)

    def test_a_title_copied_on_into_the_notes(self):
        full = f"{RATE}, by age: United States, 2020\u20132022"
        x = panel(full, *VALUES, symbol="Deaths by age")
        for more in (" Significantly lower than all other age groups (p < 0.05).", ". NOTE: Rates are per 100,000.", " \u00b9Significantly higher than in 2019."):  # fmt: skip
            y = panel(full + more, *VALUES, symbol="Age-adjusted death rate for Parkinson disease")
            self.assertEqual(one(x, y)[2], 5, more)
        for more in (
            " among men",
            ", by sex",
            " and Alzheimer disease",
            " Women",
            " Among Adults Ages 65 and Older",
        ):  # goes on as a title
            self.assertFalse(numbers.same_printed_title(RATE, RATE + more, "", ""), more)
        other = full.replace("Figure 2", "Figure 3") + " Significantly lower than in 2019."
        self.assertFalse(numbers.same_printed_title(full, other, "", ""))

    def test_one_title_and_names_that_say_it_differently(self):
        title = "Statin use to prevent the development of cardiovascular diseases"
        x = panel(title, *VALUES, symbol="Share of people without a history of disease who report using statins", shows=title)  # fmt: skip
        y = panel(title, *VALUES, symbol="Share of eligible people reporting statin use", shows=title)  # fmt: skip
        self.assertEqual(one(x, y), (CORROBORATED, True, 5))
        # The numbers are needed for it, and nobody else may be named.
        self.assertEqual(one(x, {**y, "levels": y["levels"][:3]})[2], 0)
        for a, b in (("men", "women"), ("in Germany", "in France"), ("ages 18\u201344", "ages 45\u201364")):  # fmt: skip
            got = one({**x, "symbol": f"{x['symbol']} {a}"}, {**y, "symbol": f"{y['symbol']} {b}"})
            self.assertEqual(got[2], 0, (a, b))

    def test_a_reading_from_before_titles_were_asked_for(self):
        x, y = panel(RATE, *VALUES, symbol="AAA"), panel(RATE, *VALUES, symbol="AAA")
        del x["title"]
        self.assertEqual(one(x, y)[2], 5)


class ByNumbers(unittest.TestCase):
    A = "Percentage of patients with a complicating condition by payer"
    B = "Complicating conditions among patients, share by expected payer"
    SHOWS = "patients with complicating condition by payer"

    def pair(self, a=VALUES, b=VALUES, one_title=A, other=B, **kw):
        x = panel("", *a, symbol=one_title, shows=self.SHOWS)
        return x, {**panel("", *b, symbol=other, shows=self.SHOWS), **kw}

    def test_worded_differently_but_the_same_numbers(self):
        x, y = self.pair()
        self.assertFalse(merge.same_name(x, y))
        self.assertEqual(one(x, y), (CORROBORATED, True, 5))

    def test_what_is_too_little(self):
        for why, kw in (
            ("three numbers", {"a": VALUES[:3], "b": VALUES[:3]}),
            ("half of them differ", {"b": (*VALUES[:2], "44.4", "55.1", "61.3")}),
            ("round numbers", {"a": ("10", "20", "30", "40", "55"), "b": ("10", "20", "30", "40", "55")}),
            ("an axis", {"a": ("2.5", "5.0", "7.5", "10.0", "12.5"), "b": ("2.5", "5.0", "7.5", "10.0", "12.5")}),
            ("two symbols", {"one_title": "AAPL", "other": "MSFT"}),
            ("another age", {"one_title": f"{self.A}, ages 18\u201344", "other": f"{self.B}, ages 45\u201364"}),
            ("another year", {"one_title": f"{self.A}, 2011", "other": f"{self.B}, 2014"}),
            ("another figure", {"one_title": f"Figure 1. {self.A}", "other": f"Figure 2. {self.B}"}),
            ("another place", {"one_title": f"{self.A}, Germany", "other": f"{self.B}, France"}),
            ("only one is severe", {"other": f"Severe {self.B}"}),
        ):  # fmt: skip
            got = one(*self.pair(**kw))
            self.assertEqual((got[1], got[2]), (False, 0), why)

    def test_a_sibling_with_the_same_numbers_settles_nothing(self):
        x, y = self.pair()
        twin = {**y, "symbol": "Share of patients whose condition is complicating, all payers"}
        self.assertFalse(any(by for _, by, _ in merged([x], [y, twin])))
        self.assertFalse(any(by for _, by, _ in merged([x, {**x, "symbol": twin["symbol"]}], [y])))


class PublishedReadings(unittest.TestCase):
    """The readings of the second external set, combined by the rules of today. Its failures are known and were used to
    develop these rules, so this is a regression test and no evidence for new pictures. The pixels are not here."""

    def setUp(self):
        self.pictures = external.load(external2.SET)["pictures"]

    def test_the_titles_that_were_missed(self):
        with open(os.path.join(external.HERE, "results", "external2-answers.json"), encoding="utf-8") as fh:  # fmt: skip
            answers = json.load(fh)
        results = [
            {**pipeline.combine(*answers[p["id"]]["readings"]), "sorted": "chart"}
            for p in self.pictures
        ]
        got = external2_score.summarise(self.pictures, results)["all"]["confirmed numbers right"]
        # 418 of 424 with 0.2.2. The six wrong ones are footnotes in both readings; only the pixels show them.
        self.assertEqual(got["of"] - got["good"], 6)
        self.assertGreaterEqual(got["good"], 541)

    def test_no_two_figures_of_the_set_are_one_chart(self):
        titles = [panel(f["title"], shows=f["title"]) for p in self.pictures for f in p["panels"]]
        for a, b in itertools.permutations(titles, 2):
            if a["title"] != b["title"]:
                self.assertFalse(merge.identified(a, b), (a["title"], b["title"]))

    def test_axes_and_ladders_are_no_evidence(self):
        self.assertTrue(numbers.evenly_spaced({"2.5", "5.0", "7.5"}))
        self.assertFalse(numbers.evenly_spaced(set(VALUES)))
        self.assertFalse(any(map(numbers.distinctive, ("61.8%", "100", "20", "5", "abc", "MA 20"))))


if __name__ == "__main__":
    unittest.main()
