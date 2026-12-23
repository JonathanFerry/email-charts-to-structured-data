"""Unit: nothing malformed from Claude or from config.toml gets through."""

import copy
import json
import os
import tempfile
import unittest

from email_charts import config, schema
from email_charts.errors import InvalidAnswer
from tests.support import chart, reading


class Readings(unittest.TestCase):
    def test_a_good_reading_passes_unchanged(self):
        r = reading(chart("AAA", "1,234.50"), sender_says="up")
        self.assertEqual(schema.reading(copy.deepcopy(r)), r)
        self.assertEqual(schema.reading(reading()), reading())

    def test_structural_problems_are_refused(self):
        good = reading(chart("AAA", "1"))

        def broken(change):
            r = copy.deepcopy(good)
            change(r, r["charts"][0])
            return r

        cases = {
            "not an object": [],
            "field missing": broken(lambda r, c: r.pop("sender_says")),
            "chart field missing": broken(lambda r, c: c.pop("symbol")),
            "flag not a boolean": broken(lambda r, c: r.update(is_chart="true")),
            "flag says no, charts say yes": broken(lambda r, c: r.update(is_chart=False)),
            "flag says yes, no charts": broken(lambda r, c: r.update(charts=[])),
            "charts not a list": broken(lambda r, c: r.update(charts={"0": c})),
            "symbol not text": broken(lambda r, c: c.update(symbol=5)),
            "unknown direction": broken(lambda r, c: c.update(direction="sideways")),
            "level not an object": broken(lambda r, c: c.update(levels=["5"])),
            "value is a number": broken(lambda r, c: c.update(levels=[{"value": 5, "what": ""}])),
            "endless value": broken(
                lambda r, c: c.update(levels=[{"value": "5" * 99, "what": ""}])
            ),
            "endless list": broken(
                lambda r, c: c.update(levels=[{"value": "5", "what": ""}] * 999)
            ),
        }
        for name, r in cases.items():
            with self.subTest(name), self.assertRaises(InvalidAnswer) as e:
                schema.reading(r)
            self.assertNotIn("AAA", str(e.exception))  # never quotes the content

    def test_impossible_dates_and_years_are_blanked_and_noted(self):
        for field, bad in (
            ("chart_date", "2026-02-30"),
            ("chart_date", "01/02/2026"),
            ("chart_date", "2026-13"),
            ("first_year", "26"),
            ("last_year", "9999"),
        ):
            c = schema.reading(reading(chart("AAA", **{field: bad})))["charts"][0]
            self.assertEqual(c[field], "")
            self.assertIn(bad, c["uncertain"][0])
        c = schema.reading(reading(chart("AAA", first_year="2027", last_year="2020")))["charts"][0]
        self.assertEqual((c["first_year"], c["last_year"]), ("", ""))
        for good in ("2026", "2026-02", "2024-02-29", ""):
            c = schema.reading(reading(chart("AAA", chart_date=good)))["charts"][0]
            self.assertEqual((c["chart_date"], c["uncertain"]), (good, []))

    def test_disguised_text(self):
        c = schema.reading(reading(chart("A\u202eAA", "１２．５", " ", "10²")))["charts"][0]
        self.assertEqual(c["symbol"], "A AA")
        self.assertEqual(
            [x["value"] for x in c["levels"]], ["12.5", "10²"]
        )  # ² is not turned into 2
        self.assertIn("without a number", c["uncertain"][0])


class NumberedAnswers(unittest.TestCase):
    def labels(self, *items, n=3):
        return schema.sort_labels({"items": [{"number": k, "label": v} for k, v in items]}, n)

    def test_missing_duplicate_and_out_of_range(self):
        self.assertEqual(self.labels((2, "chart")), ["unsure", "chart", "unsure"])
        self.assertEqual(self.labels((1, "chart"), (1, "not_chart"))[0], "unsure")
        self.assertEqual(self.labels((1, "not_chart"), (1, "not_chart"))[0], "not_chart")
        self.assertEqual(self.labels((0, "chart"), (4, "chart"), (-1, "chart")), ["unsure"] * 3)

    def test_wrong_types_are_refused(self):
        for bad in (None, {}, {"items": None}, {"items": [5]}, {"items": [{"number": 1}]},
                    {"items": [{"number": "1", "label": "chart"}]}, {"items": [{"number": True, "label": "chart"}]},
                    {"items": [{"number": 1, "label": "maybe"}]}):  # fmt: skip
            with self.assertRaises(InvalidAnswer):
                schema.sort_labels(bad, 3)
        with self.assertRaises(InvalidAnswer):
            schema.verdicts({"items": [{"number": 1, "answer": "YES"}]}, 1)


GOOD = 'senders = ["a@example.com", "example.org"]\nafter = "2026/01/01"\n'


class Config(unittest.TestCase):
    def load(self, body):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.toml")
            with open(p, "wb") as fh:
                fh.write(body if isinstance(body, bytes) else body.encode())
            return config.load(p)

    def test_defaults(self):
        c = self.load(GOOD)
        self.assertEqual(c.query, "{from:a@example.com from:example.org} after:2026/01/01")
        self.assertEqual(os.path.basename(c.workspace), "workspace")
        self.assertFalse(c.send_to_claude)  # nothing is sent until the user says so

    def test_everything_wrong_is_a_config_error(self):
        for body in (
            GOOD + "colour = 1\n",
            GOOD + "workspace = 3\n",
            GOOD + 'workspace = ""\n',
            GOOD + 'workspace = "~"\n',
            GOOD + 'workspace = "/"\n',
            GOOD + "reader = 3\n",
            GOOD.replace("example.org", "x.com OR in:anywhere"),
            GOOD.replace('"example.org"', "5"),
            'senders = "a@example.com"\nafter = "2026/01/01"\n',
            'senders = []\nafter = "2026/01/01"\n',
            'after = "2026/01/01"\n',
            GOOD.replace('"2026/01/01"', "2026-01-01"),
            GOOD.replace("2026/01/01", "2026/02/30"),
            "senders = [",
            b"\xff\xfe",
            *(
                GOOD + "[reader]\n" + line
                for line in (
                    "max_reads = 0",
                    "max_reads = true",
                    'max_reads = "5"',
                    "parallel = 99",
                    'read_model = ""',
                    'read_model = "--tools"',
                    "sort_model = 5",
                    'second_model = "opus"',
                    'send_to_claude = "yes"',
                    "send_email_text = 1",
                    "speed = 1",
                )
            ),
        ):
            with self.subTest(body), self.assertRaises(config.ConfigError):
                self.load(body)
        with self.assertRaises(config.ConfigError):
            config.load("/nope.toml")

    def test_one_reading_is_allowed(self):
        self.assertEqual(self.load(GOOD + '[reader]\nsecond_model = ""\n').second_model, "")

    def test_identity_follows_settings_that_change_results(self):
        a = self.load(GOOD)
        self.assertEqual(a.identity, self.load(GOOD + "[reader]\nparallel = 1\n").identity)
        self.assertNotEqual(a.identity, self.load(GOOD + '[reader]\nread_model = "x"\n').identity)

    def test_the_example_file_is_valid(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        c = config.load(os.path.join(here, "config.example.toml"))
        self.assertFalse(c.send_to_claude)
        self.assertEqual(json.loads(json.dumps(c.senders)), ["newsletter@example.com"])


if __name__ == "__main__":
    unittest.main()
