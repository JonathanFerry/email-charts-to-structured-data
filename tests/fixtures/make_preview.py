"""How preview_860d0cd.json was made: by the code of that commit itself, on made-up pictures.

    git archive 860d0cd | tar -x -C /tmp/preview
    cd /tmp/preview && python .../tests/fixtures/make_preview.py > .../tests/fixtures/preview_860d0cd.json

Image names are hashes, which can depend on the version of the picture library. So they are replaced by
"{picture 1}" and so on, and a test puts in the names of the pictures it has drawn itself.
"""

import hashlib
import json
import os
import sys

sys.path.insert(0, os.getcwd())

from email_charts import workspace
from email_charts.errors import ReaderError
from tests.support import Case, Claude, chart, mail, picture, png, reading

TWO = {
    "opus": reading(chart("AAA", "11.25", "57.25"), sender_says="up"),
    "sonnet": reading(chart("AAA", "11.25"), sender_says="up"),
}
SAME = reading(chart("BBB", ("90.50", "cursor readout"), "88"))


class Make(Case):
    def runTest(self):
        def step(n, ai, *more):
            self.process({str(n): mail(f"email {n}", png(picture(n)), *more)}, ai)

        step(1, Claude(TWO, real=["57.25"]), png(picture(1).resize((40, 25))))  # and one too small
        step(4, Claude(label="not_chart"))
        step(5, Claude(SAME))
        broken = ReaderError("out of order")
        step(2, Claude(TWO, fail={"look": broken}))  # second look still to do
        step(3, Claude(TWO, fail={"look": broken, ("read", "sonnet"): broken}))  # one reading
        self.fetch({"6": mail("email 6", png(picture(6)))})  # not sorted yet
        text = {}
        for name in (*workspace.CHECKS, "workspace.json"):
            if os.path.exists(self.cfg.path(name)):
                text[name] = self.text(name)
        for n in range(1, 7):
            sha = hashlib.sha256(png(picture(n))).hexdigest()
            text = {k: v.replace(sha, f"{{picture {n}}}") for k, v in text.items()}
        sha = hashlib.sha256(png(picture(1).resize((40, 25)))).hexdigest()
        text = {k: v.replace(sha, "{small picture}") for k, v in text.items()}
        json.dump({k: v.splitlines() for k, v in text.items()}, sys.__stdout__, indent=1)
        sys.__stdout__.write("\n")


case = Make()
result = case.run()
if result is not None and not result.wasSuccessful():
    sys.exit(str(result.errors + result.failures))
