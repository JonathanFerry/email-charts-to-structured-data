"""End to end: the command line over a made-up mailbox, with its exit codes."""

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from email_charts import __main__ as cli
from email_charts import __version__, errors, fetch, pipeline, reader, store
from tests.support import Case, Claude, Gmail, mail, picture, png

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Commands(Case):
    def setUp(self):
        super().setUp()
        self.conf = os.path.join(self.dir, "config.toml")
        self.configure()
        self.gmail, self.ai = Gmail({"1": mail("a", png(picture(1)))}), Claude()
        for p in (
            mock.patch.object(fetch, "service", lambda: self.gmail),
            mock.patch.object(fetch, "CONF", self.dir),
            mock.patch.object(reader, "preflight", lambda m: "9.9"),
            mock.patch.object(pipeline.sort, "__defaults__", (self.answer,)),
            mock.patch.object(pipeline.read, "__defaults__", (None, self.answer)),
            mock.patch.object(pipeline.check, "__defaults__", (10, self.answer, None)),
        ):
            p.start()
            self.addCleanup(p.stop)

    def answer(self, *a, **k):
        return self.ai(*a, **k)

    def configure(self, consent=True, extra=""):
        with open(self.conf, "w") as fh:
            fh.write('senders = ["news@example.com"]\nafter = "2026/01/01"\n[reader]\n')
            fh.write(f"send_to_claude = {str(consent).lower()}\n{extra}")

    def main(self, *args):
        return cli.main([*args, "--config", self.conf])

    def test_a_whole_run_and_a_second_one(self):
        self.assertEqual(self.main(), errors.EXIT_OK)
        self.assertIn("Emails: 1 new", self.out.getvalue())
        calls = len(self.ai.calls)
        self.assertEqual(self.main(), errors.EXIT_OK)
        self.assertEqual(len(self.ai.calls), calls)
        runs = self.rows("runs.jsonl")
        self.assertEqual([r["exit_code"] for r in runs], [0, 0])
        self.assertEqual(runs[0]["claude_code"], "9.9")
        self.assertEqual(
            json.loads(self.text("results", "run.json"))["run"]["read"], {"read": 0, "failed": 0}
        )

    def test_nothing_is_sent_without_permission(self):
        self.configure(consent=False)
        for command in ("run", "sort", "read", "check"):
            self.assertEqual(self.main(command), errors.EXIT_SETUP)
        self.assertEqual((self.ai.calls, self.gmail.gets), ([], 0))
        self.assertIn("send_to_claude = true", self.err.getvalue())
        self.assertEqual(self.main("fetch"), errors.EXIT_OK)  # stays on this computer

    def test_nothing_is_sent_when_isolation_cannot_be_checked(self):
        with mock.patch.object(reader, "preflight", side_effect=errors.IsolationError("x")):
            self.assertEqual(self.main(), errors.EXIT_SETUP)
        self.assertEqual(self.ai.calls, [])

    def test_images_only(self):
        self.gmail.mails["1"] = mail("SUBJECT WORDS", png(picture(1)), text="BODY WORDS")
        for text, sent in (("false", False), ("true", True)):
            self.configure(
                extra=f"send_email_text = {text}\nworkspace_x = 1\n".replace(
                    "workspace_x = 1\n", ""
                )
            )
            seen = []
            real = self.ai

            def spy(model, imgs, prompt, schema, timeout=0, seen=seen, real=real):
                seen.append(prompt)
                return real(model, imgs, prompt, schema)

            self.ai = spy
            self.assertEqual(self.main(), 0)
            self.ai = real
            self.assertEqual(any("BODY WORDS" in p or "SUBJECT WORDS" in p for p in seen), sent)
            os.unlink(self.cfg.path("reads.jsonl"))

    def test_plan_changes_and_sends_nothing(self):
        self.assertEqual(self.main("fetch"), 0)
        before = {f: os.path.getmtime(self.cfg.path(f)) for f in os.listdir(self.cfg.workspace)}
        self.configure(consent=False)
        self.assertEqual(self.main("plan"), 0)
        after = {f: os.path.getmtime(self.cfg.path(f)) for f in os.listdir(self.cfg.workspace)}
        self.assertEqual((before, self.ai.calls), (after, []))
        self.assertIn("1 images to sort, in 1 requests to haiku", self.out.getvalue())
        self.assertIn("Allowed by you (send_to_claude): no", self.out.getvalue())

    def test_plan_before_anything_exists(self):
        os.rmdir(self.cfg.path("images"))
        os.rmdir(self.cfg.workspace)
        self.assertEqual(self.main("plan"), 0)
        self.assertFalse(os.path.exists(self.cfg.workspace))

    def test_exit_codes(self):
        self.gmail.mails["2"] = RuntimeError("x")
        self.assertEqual(self.main("fetch"), errors.EXIT_PARTIAL)
        self.ai.fail["read"] = errors.LimitError("limit")
        self.assertEqual(self.main("sort"), errors.EXIT_OK)
        self.assertEqual(self.main("read"), errors.EXIT_LATER)
        self.assertEqual(self.rows("runs.jsonl")[-1]["exit_code"], errors.EXIT_LATER)
        self.ai.fail["read"] = errors.ReaderError("x")
        self.assertEqual(self.main("read"), errors.EXIT_PARTIAL)
        self.ai.fail.clear()
        self.assertEqual(self.main("read"), errors.EXIT_OK)
        self.ai.fail["read"] = errors.ReaderError("x")
        self.assertEqual(self.main("check"), errors.EXIT_PARTIAL)
        self.assertEqual(cli.main(["report", "--config", "/nope.toml"]), errors.EXIT_USAGE)
        for args in (
            ["read", "--limit", "0"],
            ["report", "--limit", "1"],
            ["read", "--seed", "1"],
            ["fly"],
        ):
            with self.assertRaises(SystemExit) as e:
                self.main(*args)
            self.assertEqual(e.exception.code, errors.EXIT_USAGE)

    def test_check_says_what_it_did(self):
        self.main()
        self.assertEqual(self.main("check", "--seed", "3"), 0)
        said = self.out.getvalue()
        self.assertIn("Check (seed 3): 1 images read again, 0 failed", said)
        self.assertIn("This time: 7 of 7 (100.0%) facts agree", said)
        self.assertIn("not whether they are right", said)

    def test_damage_is_reported_not_papered_over(self):
        self.main()
        results = self.text("results", "charts.jsonl")
        with open(self.cfg.path("reads.jsonl"), "a") as fh:
            fh.write("BROKEN\n")
        self.assertEqual(self.main("report"), errors.EXIT_WORKSPACE)
        self.assertEqual(self.text("results", "charts.jsonl"), results)
        self.assertEqual(self.main("repair"), 0)
        self.assertEqual(self.main("report"), 0)
        self.assertIn("reads.jsonl: 1 damaged lines", self.out.getvalue())

    def test_a_second_run_at_the_same_time_is_refused(self):
        with store.WorkspaceLock(self.cfg.workspace):
            self.assertEqual(self.main("report"), errors.EXIT_WORKSPACE)

    def test_interrupting(self):
        with mock.patch.object(pipeline, "read", side_effect=KeyboardInterrupt):
            self.assertEqual(self.main(), errors.EXIT_INTERRUPTED)
        self.assertEqual(self.rows("runs.jsonl")[-1]["exit_code"], errors.EXIT_INTERRUPTED)

    def test_a_bug_does_not_print_email_content(self):
        with mock.patch.object(pipeline, "read", side_effect=KeyError("PRIVATE WORDS")):
            self.assertEqual(self.main(), cli.EXIT_BUG)
            self.assertNotIn("PRIVATE", self.err.getvalue())
            self.assertIn("KeyError", self.err.getvalue())
            with mock.patch.dict(os.environ, EMAIL_CHARTS_DEBUG="1"), self.assertRaises(KeyError):
                self.main()

    @unittest.skipIf(os.name == "nt", "Windows has no such permissions")
    def test_new_folders_are_private(self):
        os.rmdir(self.cfg.path("images"))
        os.rmdir(self.cfg.workspace)
        self.main()
        for p in (self.cfg.workspace, self.cfg.path("images"), self.cfg.path("results")):
            self.assertEqual(os.stat(p).st_mode & 0o777, 0o700)

    def test_as_a_program(self):
        p = subprocess.run(
            [sys.executable, "-m", "email_charts", "--version"],
            capture_output=True,
            text=True,
            cwd=HERE,
        )
        self.assertEqual(p.stdout.strip(), f"email-charts {__version__}")


if __name__ == "__main__":
    unittest.main()
