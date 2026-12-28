"""Raised footnote numbers beside a value, and long printed titles that two readers file differently.

Both were found by the external validation. The titles and values that failed there are used here as examples to
develop with, so passing them says nothing about new pictures.
"""

import itertools
import json
import os
import unittest

from benchmark import external, external_score
from email_charts import crosscheck, merge, numbers, pipeline, workspace
from email_charts.schema import (
    CORROBORATED,
    DISPUTED,
    SECOND_LOOK,
    UNCONFIRMED,
    is_confirmed,
)

from .support import Case, Claude, chart, mail, picture, png, reading


def titled(symbol, shows, *levels):
    return {**chart(symbol, *levels), "timeframe": "", "shows": shows}


def merged(a, b):
    return merge.readings(reading(*a), reading(*b))


def named(a, b):
    """Are two (symbol, shows) taken for one chart, whichever reader comes first?"""
    x, y = titled(*a), titled(*b)
    got = {(merge.conflict(p, q) == "", merge.identified(p, q)) for p, q in ((x, y), (y, x))}
    assert len(got) == 1, got
    return got == {(True, True)}


class Footnotes(unittest.TestCase):
    def test_superscripts_and_signs_beside_a_value_are_not_part_of_it(self):
        for value, clean in (
            ("\u00b930.9", "30.9"), ("\u00b9,\u00b29.8", "9.8"), ("\u00b3\u207b\u20759.2", "9.2"),
            ("\u2074\u00b7\u207516.7", "16.7"), ("\u00b9 $30.9", "$30.9"), ("14.8*", "14.8"), ("22.2\u00a7", "22.2"),
            ("\u202019.3%", "19.3%"), ("41%*", "41%"),
        ):  # fmt: skip
            self.assertEqual(numbers.unmarked(value), clean)
            self.assertEqual(numbers.plain(value), numbers.plain(clean))
            self.assertEqual(numbers.why_not_a_number(value), "")

    def test_what_is_not_clearly_a_footnote_stays(self):
        for value in ("10\u00b2", "58.2\u00b9", "10\u207b\u00b3", "\u00b9\u20442", "\u00b9\u201334.7", "2,\u00b314.2", "*", "5*3", "1,234.5"):  # fmt: skip
            self.assertEqual(numbers.unmarked(value), value)
        for value in ("10\u00b2", "58.2\u00b9", "\u00b9\u201334.7", "2,\u00b314.2"):
            self.assertTrue(numbers.why_not_a_number(value), value)

    def test_one_reader_keeps_the_footnote_and_the_other_does_not(self):
        r = merged(
            [chart("AAA", ("\u00b930.9", "bar label"))], [chart("AAA", ("30.9", "bar label"))]
        )
        (level,) = r["charts"][0]["levels"]
        self.assertEqual((level["value"], level["status"]), ("30.9", CORROBORATED))
        said = level["evidence"][0]["readings"]  # what each reader wrote is kept
        self.assertEqual([s["value"] for s in said], ["\u00b930.9", "30.9"])

    def test_a_different_number_is_still_different(self):
        r = merged(
            [chart("AAA", ("\u00b930.9", "bar label"))], [chart("AAA", ("30.8", "bar label"))]
        )
        self.assertFalse(any(map(is_confirmed, r["charts"][0]["levels"])))

    def test_digits_run_together_are_never_confirmed(self):
        for value in ("5,66.9", "1\u201334.7", "1-41.0", "1,2 26.6", "3 31.5", "1,2,123.4", "5,6123.4", "\u00b92,39.8"):  # fmt: skip
            self.assertIn("footnote", numbers.why_not_a_number(value), value)
            both = [chart("AAA", (value, "bar label"))]
            self.assertEqual(merged(both, both)["charts"][0]["levels"][0]["status"], UNCONFIRMED)
        for value in ("1,234.5", "12,345,678.9", "1,23,456.7", "1 234.5", "$1,234.50", "-5.2", "100-105.5",
                      "61.80% (138.20)", "1,50", "2-5", "1.5-2.5", "MA 20 45.5"):  # fmt: skip
            self.assertEqual(numbers.why_not_a_number(value), "", value)

    def test_the_second_look_asks_only_about_the_plain_number(self):
        r = merged(
            [chart("AAA", ("5,66.9", "bar label"), ("8.1", "bar label"))],
            [chart("AAA", ("6.9", "bar label"), ("8.1", "bar label"))],
        )
        self.assertEqual([q.level["value"] for q in crosscheck.questions(r)], ["6.9"])

    def test_a_footnote_that_makes_a_proper_number_leaves_both_open(self):
        """158.2 is a number too, so only the other reading shows that the 1 may be a footnote."""
        for joined, value in (("158.2", "58.2"), ("1,234.5", "234.5"), ("1266", "66"), ("1-347", "47")):  # fmt: skip
            for a, b in ((joined, value), (value, joined)):
                r = merged([chart("AAA", (a, "bar label"))], [chart("AAA", (b, "bar label"))])
                levels = r["charts"][0]["levels"]
                self.assertEqual({x["value"] for x in levels}, {a, b})
                for x in levels:
                    self.assertEqual((x["status"], x["evidence"][-1]["about"]), (DISPUTED, "footnote"))  # fmt: skip
                self.assertEqual(list(crosscheck.questions(r)), [])

    def test_but_not_if_both_numbers_were_seen_by_both(self):
        both = [chart("AAA", ("158.2", "bar label"), ("58.2", "bar label"))]
        self.assertTrue(all(map(is_confirmed, merged(both, both)["charts"][0]["levels"])))

    def test_one_reading_alone_is_cleaned_too(self):
        r = pipeline.combine(reading(chart("AAA", ("\u00b930.9", "bar label"))))
        self.assertEqual(r["charts"][0]["levels"][0]["value"], "30.9")


BEVERAGES = "contribution of beverage types to total nonalcoholic beverage consumption among youth ages 2\u201319"
COPD = (
    "Age-adjusted percentage of adults age 18 and older with chronic obstructive pulmonary disease"
)


class Saving(Case):
    """0.2.1 with the first footnote fix could not save these results, and stopped the whole run."""

    def saved(self, ai):
        self.assertEqual(self.process({"1": mail("a", png(picture(1)))}, ai), (1, 0))
        # Read back from the disk, where every row is checked again.
        got = workspace.rows(self.cfg, "reads.jsonl")[0]["result"]["charts"][0]["levels"]
        return [(x["value"], x["status"]) for x in got]

    def test_a_footnote_kept_by_both_readings(self):
        ai = Claude(reading(chart("AAA", "\u00b910.7", "\u00b9,\u00b214.5", "34.8*")))
        want = [(v, CORROBORATED) for v in ("10.7", "14.5", "34.8")]
        self.assertEqual(self.saved(ai), want)

    def test_a_footnote_on_a_number_confirmed_by_the_second_look(self):
        both = {
            "opus": reading(chart("AAA", "20.5", "\u00b930.9")),
            "sonnet": reading(chart("AAA", "20.5")),
        }
        got = self.saved(Claude(both, real=["30.9"]))
        self.assertEqual(got, [("20.5", CORROBORATED), ("30.9", SECOND_LOOK)])


class Titles(unittest.TestCase):
    def test_a_title_filed_as_the_name_or_as_the_description(self):
        for a, b in (
            ((f"Figure 4. The {BEVERAGES}: United States, 2013\u20132023", "Percent by type (Water, Milk, Juice)"),
             ("Beverage types (Water, Milk, Juice)", BEVERAGES)),
            (("Age 20 and older*; Ages 2\u201319*", "Mean percentage of calories from protein: United States, 2013\u20132023"),
             ("Mean percentage of calories from protein", "Age 20 and older and Ages 2\u201319 mean percent of calories")),
            ((f"Figure 3. {COPD}, by family income and region: United States, 2023", "Percentage of adults with COPD by income"),
             ("COPD prevalence by family income and region", f"{COPD}, by family income and region")),
        ):  # fmt: skip
            self.assertTrue(named(a, b), (a, b))

    def test_a_slash_between_words_and_an_abbreviation(self):
        took = "Percentage of adults who took medication for mental health or received counseling"
        by = "Percentage by family income in the past 12 months"
        full = "attention-deficit/hyperactivity disorder"
        for a, b in (
            (f"{took} or therapy in the past 12 months", f"{took}/therapy"),
            (f"Diagnosis of anxiety at health center visits by adults with {full}: 2023",
             "Diagnosis of anxiety at health center visits by adults with ADHD"),
        ):  # fmt: skip
            self.assertTrue(named((a, by), (b, by)), (a, b))

    def test_what_does_not_make_it_another_chart(self):
        vaccine = "Percentage of adults who had an influenza vaccine in the past 12 months"
        parts = ("Any abnormal cholesterol", "Low HDL cholesterol", "High total cholesterol")
        for a, b in (
            ((vaccine, "Percent by sex and age group"), (f"{vaccine}, by sex and age group", "Percent")),
            (("; ".join(parts), "Percent"), (" / ".join(parts), "Percent")),
            ((f"{vaccine} (Figure 3)", "Percent"), (vaccine, "Percent")),
            ((f"{vaccine}, by income", "Percent"), ("Percentage of adults, by income", f"{vaccine}, by income (Less than 100% FPL)")),
        ):  # fmt: skip
            if "FPL" in b[1]:
                a = (a[0], "Percent by income (Less than 100% FPL)")
            self.assertTrue(named(a, b), (a, b))

    def test_other_charts_stay_apart(self):
        rate = "Age-adjusted death rate for Parkinson disease"
        yields = "Treasury constant maturity market yield"
        for a, b in (
            # another breakdown, group, age, measure, place, figure
            ((f"{COPD}, by family income", "x"), ("COPD by race", f"{COPD}, by race")),
            ((f"{rate} among men", "x"), ("Total", rate)),
            ((f"{rate} among men", "x"), (f"{rate} among women", "x")),
            ((f"{rate} among adults age 65 and older", "x"), (f"{rate}/population", "x")),
            ((f"Percent change in {rate}", "x"), ("Total", rate)),
            ((f"Figure 1. {rate}", "x"), ("Total", f"Figure 2. {rate}")),
            ((f"{rate} (Figure 1)", "x"), (f"{rate} (Figure 2)", "x")),
            ((f"{yields} 10-year", "x"), ("Total", yields)),
            (("Consumer price inflation all items less energy", "x"), ("Total", "Consumer price inflation all items")),
            (("Germany", "Consumer price inflation all items"), ("Consumer price inflation all items", "France")),
            # real figures of one report, which a first version of this rule took for each other
            ((f"{rate}, by sex: United States, 2014\u20132024", "x"), ("Total", f"{rate}, by state: United States, 2024")),
            (("Prevalence of severe obesity in adults, by sex and age", "x"), ("Total", "Prevalence of obesity in adults, by sex and age")),
            (("Prevalence of obesity in adults age 20 and older, by sex and age", "x"),
             ("Total", "Prevalence of obesity in adults age 20 and older, by sex and education level")),
            ((f"{rate}, by state: United States", "x"), ("Total", rate)),
            ((f"Trends in {rate}", "x"), ("Total", rate)),
            # what two charts show can be the same while their names differ
            (("AAPL", "price with its 50 and 200 day averages"), ("MSFT", "price with its 50 and 200 day averages")),
            (("AAPL/MSFT price relative since listing", "x"), ("AAPL MSFT price relative since listing day", "x")),
            (("Euro to dollar exchange rate monthly average", "x"), ("Total", "Dollar to euro exchange rate monthly average fixing")),
        ):  # fmt: skip
            x, y = titled(*a), titled(*b)
            self.assertEqual(merge.conflict(x, y), "symbol", (a, b))
            self.assertEqual(merge.conflict(y, x), "symbol", (b, a))

    def test_what_makes_a_title_narrower_counts_even_if_the_other_reading_mentions_it(self):
        rate, yields = "Death rate for Parkinson disease", "Treasury constant maturity market yield"
        for a, shows, b in (
            (f"{rate}, by sex", "Rates by sex and state", f"{rate}, by sex and state"),
            (yields, "2-year and 10-year lines", f"{yields} 10-year"),
            (rate, "Lines for men and women", f"{rate} among men"),
        ):
            self.assertFalse(numbers.same_chart_title(a, shows, b, ""), b)
            self.assertFalse(numbers.same_chart_title(b, "", a, shows), b)
        both = f"{rate} among men and women"  # everybody: nothing narrower
        self.assertTrue(numbers.same_chart_title(rate, "Lines for men and women", both, ""))

    def test_two_charts_with_long_titles_are_paired_with_their_own(self):
        by = ("by family income", "by race and origin")
        a = [titled(f"{COPD}, {x}", "Percent", (v, "bar label")) for x, v in zip(by, ("3.8", "4.1"), strict=True)]  # fmt: skip
        b = [titled(f"COPD prevalence {x}", f"{COPD}, {x}", (v, "bar label")) for x, v in zip(by, ("3.8", "4.1"), strict=True)]  # fmt: skip
        r = merged(a, b[::-1])
        self.assertEqual(len(r["charts"]), 2)
        for c in r["charts"]:
            self.assertEqual([x["status"] for x in c["levels"]], [CORROBORATED])

    def test_two_whole_titles_are_not_compared_as_symbols(self):
        births = "Distribution of births, by principal source of payment for delivery"
        for a, b in (
            (births, f"{births} and maternal age"),
            ("Prevalence of severe obesity in adults age 20 and older", "Prevalence of obesity in adults age 20 and older"),
        ):  # fmt: skip
            self.assertTrue(numbers.same_symbol(a, b))  # the rule for symbols can't tell
            self.assertFalse(named((a, "Percent"), (b, "Percent")))

    def test_two_names_for_one_chart_are_neither_confirmed_nor_disputed(self):
        a = [titled(f"{COPD}: United States", "Percentage of adults with COPD")]
        b = [titled("COPD prevalence", COPD)]
        self.assertEqual(merged(a, b)["charts"][0]["metadata"]["symbol"]["status"], UNCONFIRMED)


class PublishedReadings(unittest.TestCase):
    """The published readings of the external set, combined by the rules of today. The set is no blind test of them."""

    def setUp(self):
        self.pictures = external.load()["pictures"]

    def test_more_is_confirmed_and_nothing_wrong(self):
        path = os.path.join(external.HERE, "results", "external-answers.json")
        with open(path, encoding="utf-8") as fh:
            answers = json.load(fh)
        results = []
        for p in self.pictures:
            a = answers[p["id"]]
            results.append({**pipeline.combine(*a["readings"]), "sorted": a["sorted"]})
        got = external_score.summarise(self.pictures, results)["all"]
        right = got["confirmed numbers right"]
        self.assertEqual(
            (right["good"], right["of"]), (373, 373)
        )  # 279 of 279 with the rules of 0.2.1, 356 of 356 with those of 0.2.2

    def test_no_two_figures_of_the_set_are_one_chart(self):
        titles = [titled(f["title"], "") for p in self.pictures for f in p["panels"]]
        for a, b in itertools.permutations(titles, 2):
            self.assertFalse(merge.same_name(a, b), (a["symbol"], b["symbol"]))


if __name__ == "__main__":
    unittest.main()
