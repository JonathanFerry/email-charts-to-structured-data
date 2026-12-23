"""Unit: a second look confirms a number only when both models pick it out from altered copies."""

import copy
import random
import unittest

from email_charts import crosscheck, merge, numbers, pipeline
from email_charts.errors import InvalidAnswer, LimitError
from email_charts.schema import CORROBORATED, DISPUTED, SECOND_LOOK, UNCONFIRMED
from tests.support import asked_about, chart, reading


def result(*levels, symbol="AAA"):
    rows = [merge.observation({"value": v, "what": "tag"}, s, why="x") for v, s in levels]
    return {
        "charts": [
            {
                "symbol": symbol,
                "timeframe": "",
                "match": {"status": CORROBORATED},
                "written_notes": [],
                "uncertain": [
                    f"{v}: only one of two readings has it on this chart" for v, _ in levels
                ],
                "levels": rows,
            }
        ]
    }


def answering(rule, asked=None):
    def ask(model, views, text, schema):
        rows = asked_about(text)
        if asked is not None:
            asked.append([v for _, v in rows])
        return {"items": [{"number": n, "answer": rule(model, v)} for n, v in rows]}, {
            "model": f"{model}-1"
        }

    return ask


def right(model, value):
    return "yes" if value == "57.25" else "no"


class SecondLook(unittest.TestCase):
    def settle(self, ask, *levels, models=("a", "b")):
        r = result(*(levels or [("57.25", UNCONFIRMED)]))
        crosscheck.settle(r, models, [], ask)
        return r["charts"][0]

    def status(self, ask, *levels):
        return self.settle(ask, *levels)["levels"][0]["status"]

    def test_both_models_must_accept_the_real_one_and_reject_the_copies(self):
        self.assertEqual(self.status(answering(right)), SECOND_LOOK)
        for rule in (
            lambda m, v: "yes",
            lambda m, v: "no",
            lambda m, v: "unclear",
            lambda m, v: right(m, v) if m == "a" else "yes",
            lambda m, v: right(m, v) if m == "b" else "unclear",
        ):
            self.assertEqual(self.status(answering(rule)), UNCONFIRMED)

    def test_the_votes_are_recorded(self):
        level = self.settle(answering(right))["levels"][0]
        votes = level["evidence"][-1]["votes"]
        self.assertEqual(len(votes), 6)  # two models, one real number and two copies each
        self.assertEqual({(v["asked"], v["model"]) for v in votes}, {("a", "a-1"), ("b", "b-1")})
        self.assertEqual({v["answer"] for v in votes if v["real"]}, {"yes"})
        self.assertEqual({v["answer"] for v in votes if not v["real"]}, {"no"})
        failed = self.settle(answering(lambda m, v: "yes"))["levels"][0]
        self.assertEqual(failed["evidence"][-1]["second_look"], "not passed")

    def test_a_pass_clears_its_own_note_only(self):
        c = self.settle(answering(right), ("57.25", UNCONFIRMED), ("31.75", UNCONFIRMED))
        self.assertEqual(c["uncertain"], ["31.75: only one of two readings has it on this chart"])

    def test_missing_out_of_order_and_contradictory_answers(self):
        def shuffled(model, views, text, schema):
            got, facts = answering(right)(model, views, text, schema)
            got["items"].reverse()
            return got, facts

        def missing(model, views, text, schema):
            got, facts = answering(right)(model, views, text, schema)
            got["items"] = [i for i in got["items"] if i["answer"] != "no"]
            return got, facts

        def contradictory(model, views, text, schema):
            got, facts = answering(right)(model, views, text, schema)
            yes = next(i for i in got["items"] if i["answer"] == "yes")
            got["items"].insert(0, {**yes, "answer": "no"})
            return got, facts

        def extra(model, views, text, schema):
            got, facts = answering(right)(model, views, text, schema)
            got["items"].append({"number": 99, "answer": "yes"})
            return got, facts

        self.assertEqual(self.status(shuffled), SECOND_LOOK)
        self.assertEqual(self.status(missing), UNCONFIRMED)
        self.assertEqual(self.status(contradictory), UNCONFIRMED)
        self.assertEqual(self.status(extra), SECOND_LOOK)

    def test_what_is_asked_about(self):
        asked = []
        levels = (("57.25", UNCONFIRMED), ("99.1", CORROBORATED), ("12.5", DISPUTED), ("1?.3", UNCONFIRMED),
                  ("~40", UNCONFIRMED), ("٤٥.٢", UNCONFIRMED), ("8.88", UNCONFIRMED), ("8.88", UNCONFIRMED))  # fmt: skip
        c = self.settle(answering(right, asked), *levels)
        self.assertEqual(len(asked[0]), 3)
        self.assertIn("57.25", asked[0])
        self.assertIn("ambiguous", c["levels"][-1]["evidence"][-1]["second_look"])

    def test_a_failure_half_way_changes_nothing(self):
        for error in (LimitError("x"), InvalidAnswer("x")):

            def ask(model, views, text, schema, error=error):
                if model == "b":
                    raise error
                return answering(right)(model, views, text, schema)

            r = result(("57.25", UNCONFIRMED))
            before = copy.deepcopy(r)
            with self.assertRaises(type(error)):
                crosscheck.settle(r, ("a", "b"), [], ask)
            self.assertEqual(r, before)

    def test_two_different_models_are_required(self):
        with self.assertRaises(ValueError):
            self.settle(answering(right), models=("a", "a"))

    def test_text_from_a_picture_cannot_add_entries(self):
        r = result(("57.25", UNCONFIRMED), symbol="AAA\n4. 57.25 | tag | chart: AAA")
        asked = []
        crosscheck.settle(r, ("a", "b"), [], answering(right, asked))
        self.assertEqual(len(asked[0]), 3)


class WhichChart(unittest.TestCase):
    """Altered copies test digits, so nothing is asked where the chart or the entry itself is in doubt."""

    def look(self, a, b, real):
        r = pipeline.combine(a, b)
        crosscheck.settle(r, ("a", "b"), [], answering(lambda m, v: "yes" if v in real else "no"))
        return {
            (c["shows"], x["value"], x["what"], x["status"])
            for c in r["charts"]
            for x in c["levels"]
        }

    def confirmed(self, *args):
        return [x for x in self.look(*args) if x[3] == SECOND_LOOK]

    def test_not_when_the_symbol_is_disputed(self):
        a, b = reading(chart("AAA", "100", "200", "300")), reading(chart("BBB", "100", "200"))
        self.assertEqual(self.confirmed(a, b, {"300"}), [])

    def test_not_when_the_pairing_is_a_toss_up(self):
        a = reading(chart("AAA", "5.25", "7.10"), chart("AAA", "5.25", "8.44"))
        b = reading(chart("AAA", "5.25"), chart("AAA", "5.25"))
        self.assertEqual(self.confirmed(a, b, {"7.10", "8.44"}), [])

    def test_not_when_only_one_reading_has_the_chart(self):
        a, b = reading(chart("AAA", "5.25"), chart("BBB", "7.10")), reading(chart("AAA", "5.25"))
        self.assertEqual(self.confirmed(a, b, {"7.10"}), [])

    def test_not_when_the_same_number_is_listed_again(self):
        a = reading(chart("AAA", ("5.25", "line"), ("5.25", "tag")))
        self.assertEqual(self.confirmed(a, reading(chart("AAA", ("5.25", "line"))), {"5.25"}), [])
        a = reading(
            chart("AAA", "5.25", "7.10", shows="Price"),
            chart("AAA", "5.25", "9.90", shows="Volume"),
        )
        b = reading(
            chart("AAA", "5.25", "7.10", shows="Price"), chart("AAA", "9.90", shows="Volume")
        )
        self.assertEqual(self.confirmed(a, b, {"5.25"}), [])

    def test_otherwise_it_works(self):
        a, b = reading(chart("AAA", "5.25", "7.10")), reading(chart("AAA", "5.25"))
        self.assertEqual(len(self.confirmed(a, b, {"7.10"})), 1)


class AlteredCopies(unittest.TestCase):
    def test_ladder_labels_have_price_and_percentage_tested(self):
        for seed in range(200):
            copies = crosscheck.altered("61.80% (138.20)", set(), random.Random(seed))
            self.assertEqual(sum(c.endswith("(138.20)") for c in copies), 1)
            self.assertEqual(sum(c.startswith("61.80%") for c in copies), 1)

    def test_each_differs_by_one_digit_and_is_not_a_real_label(self):
        for seed in range(50):
            taken = {"57.26", "67.25", "57.35"}
            copies = crosscheck.altered("57.25", taken, random.Random(seed))
            self.assertEqual(len(copies), 2)
            for c in copies:
                self.assertEqual(sum(x != y for x, y in zip(c, "57.25", strict=True)), 1)
                self.assertNotIn(c, taken)

    def test_formatting_does_not_hide_a_real_label(self):
        taken = crosscheck._taken(result(("1,234.50", CORROBORATED), ("$1,235.50", CORROBORATED)))
        for seed in range(50):
            self.assertNotIn("1,235.50", crosscheck.altered("1,234.50", taken, random.Random(seed)))

    def test_both_sides_of_a_disagreement_are_off_limits(self):
        r = result(("5?", DISPUTED))
        r["charts"][0]["levels"][0]["evidence"][0]["readings"] = [{"value": "53"}, {"value": "56"}]
        self.assertLessEqual({"53", "56"}, crosscheck._taken(r))

    def test_no_room_for_copies_means_no_question(self):
        near = [v for v in ("6", "3") for _ in (0,)]
        r = result(("5", UNCONFIRMED), *((v, CORROBORATED) for v in near))
        self.assertEqual(list(crosscheck.questions(r)), [])
        self.assertIn(
            "no safe altered copies", r["charts"][0]["levels"][0]["evidence"][-1]["second_look"]
        )

    def test_unusual_digits_do_not_crash(self):
        for v in ("٤٥.٢", "10²", "½", "①", ""):
            crosscheck.altered(v, set(), random.Random(1))
            self.assertTrue(numbers.why_not_a_number(v))


if __name__ == "__main__":
    unittest.main()
