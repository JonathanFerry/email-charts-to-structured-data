"""Unit: arithmetic may infer or contradict a label, but never pass for reading it."""

import time
import unittest
from decimal import Decimal

from email_charts import ladder, merge, pipeline
from email_charts.schema import CORROBORATED, DISPUTED, INFERRED, UNCONFIRMED
from tests.support import chart, reading

OK = [
    "0.00% (2,000.00)",
    "25.00% (1,750.00)",
    "50.00% (1,500.00)",
    "75.00% (1,250.00)",
    "100.00% (1,000.00)",
]


def run(sure, unsure=()):
    rows = [merge.observation({"value": v, "what": "ladder level"}, CORROBORATED) for v in sure]
    rows += [merge.observation({"value": v, "what": "ladder level"}, UNCONFIRMED) for v in unsure]
    notes = ladder.apply(rows)
    return [(x["value"], x["status"]) for x in rows], notes, rows


class Inference(unittest.TestCase):
    def test_fills_in_only_what_has_one_answer(self):
        for seen, want in (
            ("61.80% (1,3??.00)", "61.80% (1,382.00)"),  # hidden digits
            ("61.80% (1,392.00)", "61.80% (1,382.00)"),  # one digit misread
            ("67.80% (1,382.00)", "61.80% (1,382.00)"),  # misread share
            ("2?.?0% (1,7?4.00)", "23.60% (1,764.00)"),
        ):
            got, notes, rows = run(OK, [seen])
            self.assertEqual(got[-1], (want, INFERRED))
            self.assertFalse(rows[-1]["sure"])  # inferred is never confirmed
            self.assertEqual(rows[-1]["evidence"][-1]["read_as"], seen)
            self.assertEqual(len(notes), 1)

    def test_rounding_never_overrides_a_digit_that_was_read(self):
        # Computed 1,381.97; printed one unit away, with another digit hidden.
        base = ["0.00% (2,000.00)", "25.00% (1,749.99)", "50.00% (1,499.97)", "100.00% (999.95)"]
        self.assertEqual(run(base, ["61.80% (1,3?1.98)"])[0][-1], ("61.80% (1,381.98)", INFERRED))

    def test_a_digit_that_rounding_leaves_open_is_not_filled_in(self):
        base = ["0% (1,000.00)", "25% (1,500.00)", "50% (2,000.00)", "100% (3,000.00)"]
        for hidden in ("66.66% (2,333.3?)", "61.80% (2,236.0?)"):
            self.assertEqual(run(base, [hidden])[0][-1], (hidden, UNCONFIRMED))

    def test_it_may_choose_between_two_readings_but_not_overrule_both(self):
        base = [
            (v, "ladder level")
            for v in ("0% (100.00)", "23.60% (123.60)", "50% (150.00)", "100% (200.00)")
        ]

        def last(x, y):
            r = pipeline.combine(
                reading(chart("AAA", *base, (x, "ladder level"))),
                reading(chart("AAA", *base, (y, "ladder level"))),
            )
            return r["charts"][0]["levels"][-1]

        got = last("61.80% (162.80)", "61.80% (165.80)")
        self.assertEqual((got["value"], got["status"]), ("61.80% (16?.80)", DISPUTED))
        got = last("61.80% (161.80)", "61.80% (165.80)")
        self.assertEqual((got["value"], got["status"]), ("61.80% (161.80)", INFERRED))

    def test_leaves_ambiguous_labels_alone(self):
        self.assertEqual(run(OK, ["??.?0% (1,???.00)"])[0][-1], ("??.?0% (1,???.00)", UNCONFIRMED))

    def test_other_number_formats(self):
        got = run(
            ["0.00% (318.40)", "12.50% (278.60)", "50.00% (159.20)", "100.00% (0.00)"],
            ["23.60% (2?3.26)"],
        )
        self.assertEqual(got[0][-1], ("23.60% (243.26)", INFERRED))
        got = run(
            ["1 (181.370)", "0.786 (155.664)", "0.5 (121.310)", "0 (61.250)"], ["0.618 (1?5.484)"]
        )
        self.assertEqual(got[0][-1], ("0.618 (135.484)", INFERRED))

    def test_negative_prices(self):
        got = run(["0% (-100.00)", "25% (-75.00)", "50% (-50.00)", "100% (0.00)"], ["75% (-2?.00)"])
        self.assertEqual(got[0][-1], ("75% (-25.00)", INFERRED))


class Anchors(unittest.TestCase):
    def test_unconfirmed_labels_cannot_define_a_ladder(self):
        got, notes, _ = run([], [*OK, "61.80% (1,392.00)"])
        self.assertEqual(got[-1], ("61.80% (1,392.00)", UNCONFIRMED))
        self.assertEqual(notes, [])

    def test_three_anchors_are_too_few(self):
        self.assertEqual(run(OK[:3], ["61.80% (1,392.00)"])[0][-1][1], UNCONFIRMED)

    def test_a_repeated_label_counts_once(self):
        self.assertEqual(run([*OK[:3], OK[0]], ["61.80% (1,392.00)"])[0][-1][1], UNCONFIRMED)

    def test_flat_or_vertical_lines_define_nothing(self):
        flat = [f"{p}% (100.00)" for p in (0, 25, 50, 75, 100)]
        self.assertEqual(ladder.lines([(n, ladder.parse(v)) for n, v in enumerate(flat)]), [])


class Contradictions(unittest.TestCase):
    def test_a_confirmed_label_that_contradicts_is_disputed_and_kept(self):
        got, notes, rows = run([*OK, "61.80% (777.00)"])
        self.assertEqual(got[-1], ("61.80% (777.00)", DISPUTED))
        self.assertFalse(rows[-1]["sure"])
        self.assertIn("contradicts", notes[0])

    def test_a_confirmed_label_is_never_rewritten(self):
        got, _, rows = run([*OK, "61.80% (1,392.00)"])
        self.assertEqual(got[-1], ("61.80% (1,392.00)", DISPUTED))
        self.assertEqual(rows[-1]["evidence"][-1]["suggested"], "61.80% (1,382.00)")

    def test_agreeing_labels_are_untouched(self):
        got, notes, _ = run(OK)
        self.assertEqual((got, notes), ([(v, CORROBORATED) for v in OK], []))


class TwoLadders(unittest.TestCase):
    SECOND = [
        "0.00% (500.00)",
        "25.00% (400.00)",
        "50.00% (300.00)",
        "75.00% (200.00)",
        "100.00% (100.00)",
    ]

    def test_overlapping_ladders_are_told_apart(self):
        got, notes, _ = run(OK + self.SECOND)
        self.assertEqual({s for _, s in got}, {CORROBORATED})
        self.assertEqual(notes, [])

    def test_a_hidden_price_that_fits_two_ladders_is_left_alone(self):
        up = ["0% (3,000.00)", "25% (3,250.00)", "50% (3,500.00)", "100% (4,000.00)"]
        self.assertEqual(run(OK + up, ["61.80% (?,???.00)"])[0][-1][1], UNCONFIRMED)

    def test_an_unseen_price_is_not_made_up(self):
        self.assertEqual(run(OK, ["61.80% (?,???.??)"])[0][-1][1], UNCONFIRMED)

    def test_repeated_percentage_may_be_another_ladder(self):
        got, notes, _ = run([*OK, "50.00% (900.00)"])
        self.assertEqual(got[-1][1], CORROBORATED)  # nothing contradicts it
        self.assertIn("repeats a percentage", notes[0])


class Rounding(unittest.TestCase):
    def test_prices_are_exact_decimals(self):
        label = ladder.parse("61.80% (1,382.10)")
        self.assertEqual(Decimal(label.price), Decimal("1382.10"))

    def test_tolerance_is_a_unit_and_a_half_of_the_last_digit(self):
        base = ["0% (100.0)", "25% (125.0)", "50% (150.0)", "100% (200.0)"]
        self.assertEqual(run([*base, "75% (175.1)"])[0][-1][1], CORROBORATED)
        self.assertEqual(run([*base, "75% (175.3)"])[0][-1][1], DISPUTED)

    def test_very_many_labels_take_no_time(self):
        many = [
            (n, ladder.parse(f"{n / 7:.2f}% ({(n * 37) % 101 + n / 9:.2f})")) for n in range(1, 400)
        ]
        start = time.process_time()
        ladder.lines(many)
        self.assertLess(time.process_time() - start, 15)

    def test_a_wide_range_of_prices(self):
        for low, high in ((1000, 7000), (15000, 25000), (60000, 108000)):
            step = Decimal(high - low) / 100
            sure = [f"{s:.2f}% ({low + s * step:,.2f})" for s in (0, 25, 50, 75, 100)]
            price = f"{low + Decimal('61.8') * step:,.2f}"
            r, _, _ = run(sure, [f"61.80% ({price[:-5]}?{price[-4:]})"])
            self.assertEqual(r[-1], (f"61.80% ({price})", INFERRED))

    def test_other_text_is_not_a_ladder(self):
        for v in ("100", "5 (Jan)", "15 (200)", "abc", "61.8%"):
            self.assertIsNone(ladder.parse(v), v)


class DoesNotHideClashes(unittest.TestCase):
    def test_a_picture_is_judged_before_arithmetic_fills_anything_in(self):
        a = reading(
            chart("AAA", *OK, "61.80% (1,382.00)", "23.60% (1,764.00)", "38.20% (1,618.00)")
        )
        b = reading(
            chart("AAA", *OK, "61.80% (1,352.00)", "23.60% (1,734.00)", "38.20% (1,318.00)")
        )
        r = pipeline.combine(a, b)
        self.assertTrue(r["unclear"])
        self.assertFalse(any(x["sure"] for x in r["charts"][0]["levels"]))
        self.assertIn("picture too unclear", r["charts"][0]["uncertain"][0])


if __name__ == "__main__":
    unittest.main()
