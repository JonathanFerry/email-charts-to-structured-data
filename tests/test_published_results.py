"""The published live results can be worked out again from the published answers, without asking a model."""

import json
import unittest
from pathlib import Path
from typing import Any

from benchmark import run
from email_charts import pipeline

RESULTS = Path(run.__file__).parent / "results"


def load(name: str) -> Any:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


class LiveResults(unittest.TestCase):
    def test_the_answers_give_the_published_numbers(self):
        for split in ("dev", "holdout"):
            published, answers = load(f"live-{split}.json"), load(f"live-{split}-answers.json")
            items = run.chosen(split, None)
            self.assertEqual(set(answers), {i.id for i in items})
            results = []
            for a in (answers[i.id] for i in items):
                read = pipeline.combine(*a["readings"]) if "readings" in a else {"charts": []}
                results.append({**read, "sorted": a["sorted"]})
            again = json.loads(json.dumps(run.graded(items, results)["all"]))
            self.assertEqual(again, published["this version"]["all"], split)

    def test_they_name_what_was_run(self):
        for split, pictures in (("dev", 90), ("holdout", 300)):
            r = load(f"live-{split}.json")
            self.assertEqual((r["split"], r["pictures"]), (split, pictures))
            self.assertRegex(r["commit"], r"^[0-9a-f]{40}$")
            self.assertTrue(r["answers"]["requests by model asked for -> model that answered"])


if __name__ == "__main__":
    unittest.main()
