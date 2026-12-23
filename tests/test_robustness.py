"""Integration: one bad email, picture or file never blocks, hides or mixes up the others."""

import json
import os
import time
import unittest
from email.message import EmailMessage
from unittest import mock

from email_charts import __main__ as cli
from email_charts import (
    fetch,
    images,
    mailtext,
    pipeline,
    reader,
    report,
    store,
    workspace,
)
from email_charts.errors import LimitError, ReaderError, ServiceError, WorkspaceError
from email_charts.schema import SECOND_LOOK
from tests.support import (
    Case,
    Claude,
    Gmail,
    HttpError,
    chart,
    mail,
    picture,
    png,
    reading,
)

BROKEN = (
    b"From: news@example.com\r\nSubject: x\r\nMIME-Version: 1.0\r\nContent-Type: image/png\r\n"
    b"Content-Disposition: attachment; filename*0*=\r\nContent-Transfer-Encoding: base64\r\n\r\nAAAA\r\n"
)
ONE_SIDED = {
    "opus": reading(chart("AAA", "11.25", "57.25")),
    "sonnet": reading(chart("AAA", "11.25")),
}


def same_pixels(seed=1):
    """One picture in three files that differ."""
    im = picture(seed)
    out = []
    for note in ("a", "b", "c"):
        from io import BytesIO

        from PIL.PngImagePlugin import PngInfo

        info, buf = PngInfo(), BytesIO()
        info.add_text("note", note)
        im.save(buf, "PNG", pnginfo=info)
        out.append(buf.getvalue())
    return out


class HostilePictures(Case):
    def test_only_picture_formats_are_opened(self):
        eps = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 400 400\n%%EndComments\nshowpage\n"
        self.fetch({"1": mail("a", eps)})
        name = self.rows("emails.jsonl")[0]["images"][0]["file"]
        with mock.patch("subprocess.Popen", side_effect=AssertionError("started a program")):
            with self.assertRaises(images.ImageProblem) as e:
                images.open_rgb(self.cfg.path("images", name))
        self.assertEqual(e.exception.label, "unsupported")

    def test_any_failure_inside_the_library_is_that_picture_s_problem(self):
        for error in (RuntimeError, NotImplementedError, AttributeError, TypeError, MemoryError):
            with mock.patch("PIL.Image.open", side_effect=error):
                with self.assertRaises(images.ImageProblem) as e:
                    images.open_rgb(__file__)
            self.assertEqual(e.exception.label, "unreadable")

    def test_one_picture_that_spoils_a_sheet_ends_up_alone(self):
        self.fetch({str(i): mail("m", png(picture(i))) for i in range(1, 16)})
        poison = self.rows("emails.jsonl")[4]["images"][0]["file"]
        shown = []
        real = images.sheet

        def ask(model, imgs, text, schema, timeout=0):
            if poison in shown[-1]:
                raise ReaderError("refused")
            return Claude()(model, imgs, text, schema)

        opened = []

        def opening(cfg, name, original=pipeline._open):
            opened.append(name)
            return original(cfg, name)

        def sheet(ims):
            shown.append(opened[-len(ims) :])
            return real(ims)

        self.cfg.parallel = 1
        with (
            mock.patch.object(pipeline, "_open", opening),
            mock.patch.object(images, "sheet", sheet),
        ):
            failed = [pipeline.sort(self.cfg, ask) for _ in range(4)]
        self.assertEqual(failed, [15, 5, 1, 1])
        self.assertEqual(workspace.state(self.cfg).counts()[workspace.FAILED], 1)

    def test_old_failures_do_not_look_like_a_service_problem(self):
        self.fetch({str(i): mail("m", png(picture(i))) for i in range(1, 9)})
        pipeline.sort(self.cfg, Claude())
        bad = Claude(fail={"read": ReaderError("refused")})
        for _ in range(2):
            with self.assertRaises(ServiceError):
                pipeline.read(self.cfg, ask=bad)
        for f in workspace.state(self.cfg).first:  # now all of them have failed twice
            for _ in range(2):
                pipeline._problem(self.cfg, f, "read", "x")
        self.assertEqual(pipeline.read(self.cfg, ask=bad), (0, 8))


class HostileEmails(Case):
    def test_malformed_emails_do_not_block_the_rest(self):
        mails = {str(i): BROKEN for i in range(1, 7)} | {"7": mail("good")}
        with mock.patch.object(
            fetch, "parse", side_effect=[IndexError] * 6 + [fetch.parse(mail("good"), self.dir)]
        ):
            _, got = self.fetch(mails)
        self.assertEqual(got, (1, 6))
        self.assertIn("too malformed", self.out.getvalue())
        self.assertEqual(report.build(self.cfg)["emails_too_malformed_to_read"], 6)
        g = Gmail(mails)
        self.assertEqual((fetch.run(g, self.cfg), g.gets), ((0, 0), 0))
        with mock.patch.object(fetch, "__version__", "99"):  # a newer version tries them again
            fetch.run(g, self.cfg)
        self.assertEqual((g.gets, report.build(self.cfg)["emails_too_malformed_to_read"]), (6, 0))

    def test_a_broken_file_name_does_not_lose_the_picture(self):
        with mock.patch("email.message.EmailMessage.get_filename", side_effect=IndexError):
            got = fetch.parse(mail("a", png(picture(1))), self.cfg.path("images"))
        self.assertEqual((got["subject"], len(got["images"])), ("a", 1))

    def test_long_hostile_text_takes_no_time(self):
        n, start = 300_000, time.process_time()
        for bad in (
            "<img ",
            "<script>",
            "a",
            "<",
            "<!--",
            "a@",
            "a.",
            "&amp;",
            "<style>x</style",
            " src=",
        ):
            text = bad * (n // len(bad))
            mailtext.visible(text)
            mailtext.pictures_elsewhere(text)
            mailtext.slim(text, 4000)
            report.clean(text[:20_000])
        self.assertLess(time.process_time() - start, 20)

    def test_the_visible_text(self):
        html = (
            "<head><title>t</title></head><STYLE>p{}</STYLE><p>One <b>two</b></p><!-- <p>no</p> -->"
            "<script>if (a<b) x()</script>three<br>four <unfinished"
        )
        self.assertEqual(mailtext.visible(html).split(), ["One", "two", "three", "four"])
        self.assertEqual(mailtext.of({"text": " \n", "html": "<p>x"}).split(), ["x"])

    def test_pictures_that_are_not_attached_are_counted(self):
        html = (
            '<img src="https://a.example/1.png"><IMG alt="x" src=//a.example/2.png><img src="cid:3">'
            "<img src='data:image/png;base64,AAAA'><imgx src='https://a.example/4'>"
        )
        self.assertEqual(mailtext.pictures_elsewhere(html), 3)
        self.fetch({"1": mail("a", html=html)})
        self.assertEqual(report.build(self.cfg)["linked_images_not_downloaded"], 3)

    def test_attachments_without_a_type(self):
        m = EmailMessage()
        m["Subject"] = "x"
        m.set_content("x")
        pic = png(picture(1))
        for data, name in (
            (pic, None),
            (b"JFIF?", "a.jfif"),
            (b"other", "a.bin"),
            (b"other", None),
        ):
            m.add_attachment(data, maintype="application", subtype="octet-stream", filename=name)
        got = fetch.parse(m.as_bytes(), self.cfg.path("images"))
        self.assertEqual([i["file"].split(".")[1] for i in got["images"]], ["png", "jfif"])

    def test_nothing_that_identifies_you_is_sent(self):
        for bad in (
            "example.com/u?id=SECRET", "me&#64;example.com", "me&amp;#64;example.com", "https&#58;//x.example/S",
            "https&amp;#58;//x.example/S", "//x.example/SECRET", "me\uff20example.com", "HTTPS://X.EXAMPLE/S",
            "(www.x.example/S)", "x.Example/S", "1.2.3.4/u?id=S", "Site.Com:80/S", "example\u3002com/S", "Site.COM", "shop.Example.Info", "\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444",
        ):  # fmt: skip
            self.assertIn(mailtext.slim(bad, 99), ("[link]", "[address]"), bad)
        text = "Up 3.5% to 1,234.50, e.g. in the U.S. market.Then down @ 12 & flat"
        self.assertEqual(mailtext.slim(text, 99), text)


class Repeats(Case):
    def test_a_repeat_of_a_repeat_is_still_reported(self):
        a, b, c = same_pixels()
        self.fetch({"2": mail("A", a), "3": mail("B", b)})
        pipeline.sort(self.cfg, Claude(fail={"sort": ReaderError("x")}))
        self.fetch({"1": mail("C", c), "2": b"", "3": b""})
        pipeline.sort(self.cfg, Claude())
        pipeline.read(self.cfg, ask=Claude())
        got = report.build(self.cfg)
        self.assertEqual((got["chart_entries"], got["charts"], got["unfinished"]), (3, 1, 0))

    def test_a_repeat_of_a_picture_that_broke_takes_its_place(self):
        a, b, _ = same_pixels()
        self.fetch({"1": mail("A", a), "2": mail("B", b)})
        pipeline.sort(self.cfg, Claude(fail={"sort": ReaderError("x")}))
        first = next(e for e in self.rows("emails.jsonl") if e["id"] == "1")
        name = first["images"][0]["file"]
        os.unlink(self.cfg.path("images", name))
        pipeline.sort(self.cfg, Claude())
        pipeline.sort(self.cfg, Claude())
        pipeline.read(self.cfg, ask=Claude())
        got = report.build(self.cfg)
        self.assertEqual(
            (got["chart_entries"], got["images"][workspace.CHART], got["unfinished"]), (1, 1, 1)
        )

    def test_pointing_in_a_circle_does_not_hang(self):
        x, y = "a" * 64 + ".png", "b" * 64 + ".png"
        s = workspace.State(
            [], {x: {"label": "repeat", "of": y}, y: {"label": "repeat", "of": x}}, {}, {}
        )
        s.first = {x: {}, y: {}}
        self.assertEqual(sorted(s.unsorted()), [x, y])


class SavedPictures(Case):
    def setUp(self):
        super().setUp()
        self.gmail, _ = self.fetch({"1": mail("a", png(picture(1)))})
        self.path = self.cfg.path("images", self.rows("emails.jsonl")[0]["images"][0]["file"])

    def test_missing_cut_off_or_swapped_files_are_noticed_and_fetched_again(self):
        whole = open(self.path, "rb").read()
        for damage in (None, whole[:-50], png(picture(2)), bytes(len(whole))):
            os.unlink(self.path)
            if damage is not None:
                with open(self.path, "wb") as fh:
                    fh.write(damage)
            pipeline.sort(self.cfg, Claude())
            done = report.build(self.cfg)
            self.assertEqual(done["images"][workspace.UNAVAILABLE], 1)
            self.assertEqual(done["unfinished"], 1)
            self.assertEqual(fetch.run(self.gmail, self.cfg), (0, 0))
            self.assertEqual(open(self.path, "rb").read(), whole)
        self.assertEqual(len(self.rows("emails.jsonl")), 1)

    def test_an_email_deleted_from_gmail_is_not_a_service_problem(self):
        os.unlink(self.path)
        self.gmail.mails = {"1": HttpError(404)}
        with mock.patch.object(fetch, "IN_A_ROW", 1):
            self.assertEqual(fetch.run(self.gmail, self.cfg), (0, 1))


class TwoEmails(Case):
    def test_a_first_reading_is_not_mixed_with_another_email(self):
        a, b, _ = same_pixels()
        del b
        self.fetch({"9": mail("later", a, text="nine")})
        pipeline.sort(self.cfg, Claude())
        fail = {("read", "sonnet"): ReaderError("x")}
        pipeline.read(
            self.cfg, ask=Claude(reading(chart("AAA", "5"), sender_says="nine"), fail=fail)
        )
        self.fetch({"2": mail("earlier", a, text="two"), "9": b""})
        ai = Claude(reading(chart("AAA", "5"), sender_says="two"))
        pipeline.read(self.cfg, ask=ai)
        row = self.rows("reads.jsonl")[0]
        self.assertEqual(
            (row["email"], row["result"]["sender_says_readings"]), ("2", ["two", "two"])
        )
        self.assertEqual(ai.count("read"), 2)


class SecondLookAgain(Case):
    def test_a_failed_second_look_is_unfinished_and_repeated_without_reading_again(self):
        bad = Claude(ONE_SIDED, fail={"look": ReaderError("x")})
        self.assertEqual(self.process({"1": mail("a", png(picture(1)))}, bad), (0, 1))
        got = report.build(self.cfg)
        self.assertEqual((got["unfinished"], got["second_looks_failed"], got["charts"]), (1, 1, 1))
        ai = Claude(ONE_SIDED, real=["57.25"])
        self.assertEqual(pipeline.read(self.cfg, ask=ai), (1, 0))
        self.assertEqual((ai.count("read"), ai.count("look")), (0, 2))
        got = report.build(self.cfg)
        self.assertEqual(
            (got["unfinished"], got["second_looks_failed"], got["numbers"][SECOND_LOOK]), (0, 0, 1)
        )

    def test_a_check_with_a_failed_second_look_is_not_recorded(self):
        self.process({"1": mail("a", png(picture(1)))}, Claude(ONE_SIDED))
        before = len(self.rows("partial.jsonl"))
        for error in (ReaderError("x"), LimitError("x")):
            try:
                pipeline.check(self.cfg, 1, ask=Claude(ONE_SIDED, fail={"look": error}))
            except LimitError:
                pass
        self.assertEqual((self.rows("checks.jsonl"), len(self.rows("partial.jsonl"))), ([], before))


class Killed(BaseException):
    """Stands for the process ending at once: nothing in the program handles it."""


class FinishedReadingsAreSafe(Case):
    def test_readings_survive_a_kill_at_any_point(self):
        self.fetch({"1": mail("a", png(picture(1)))})
        self.cfg.parallel = 1
        pipeline.sort(self.cfg, Claude())
        for stage, saved in ((("read", "sonnet"), 1), ("look", 2)):
            with self.assertRaises(Killed):
                pipeline.read(self.cfg, ask=Claude(ONE_SIDED, fail={stage: Killed()}))
            self.assertEqual(len(self.rows("partial.jsonl")), saved)
        ai = Claude(ONE_SIDED)
        self.assertEqual(pipeline.read(self.cfg, ask=ai), (1, 0))
        self.assertEqual(ai.count("read"), 0)

    def test_one_models_second_look_is_not_asked_for_again(self):
        bad = Claude(ONE_SIDED, real=["57.25"], fail={("look", "sonnet"): ReaderError("x")})
        self.process({"1": mail("a", png(picture(1)))}, bad)
        self.assertEqual(sum(c == ("look", "opus") for c in bad.calls), 1)
        ai = Claude(ONE_SIDED, real=["57.25"])
        self.assertEqual(pipeline.read(self.cfg, ask=ai), (1, 0))
        self.assertEqual(ai.calls, [("look", "sonnet")])
        self.assertEqual(report.build(self.cfg)["numbers"][SECOND_LOOK], 1)

    def test_one_reading_never_replaces_two(self):
        self.process(
            {"1": mail("a", png(picture(1)))}, Claude(ONE_SIDED, fail={"look": ReaderError("x")})
        )
        before = self.text("reads.jsonl")
        self.cfg.second_model = ""
        self.assertEqual(pipeline.read(self.cfg, ask=Claude()), (0, 0))
        self.assertEqual(self.text("reads.jsonl"), before)
        self.assertIn("second_model", self.out.getvalue())


class Disk(Case):
    def test_every_row_is_forced_to_the_disk(self):
        with mock.patch("os.fsync") as sync:
            store.append(self.cfg.path("x.jsonl"), {})
        self.assertEqual(sync.call_count, 1)

    def test_a_full_disk_is_a_workspace_problem(self):
        with mock.patch("os.fsync", side_effect=OSError(28, "No space left")):
            with self.assertRaises(WorkspaceError):
                store.append(self.cfg.path("x.jsonl"), {})

    @unittest.skipIf(os.name == "nt", "Windows has no such permissions")
    def test_older_open_folders_are_closed(self):
        store.append(self.cfg.path("emails.jsonl"), {})
        os.chmod(self.cfg.workspace, 0o755)
        workspace.prepare(self.cfg)
        self.assertEqual(os.stat(self.cfg.workspace).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(self.cfg.path("emails.jsonl")).st_mode & 0o777, 0o600)

    def test_a_workspace_inside_a_repository_is_ignored_by_git(self):
        workspace.prepare(self.cfg)
        self.assertEqual(self.text(".gitignore"), "*\n")


class Damage(Case):
    def write(self, name, text):
        with open(self.cfg.path(name), "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_workspace_json(self):
        for bad in ('{"schema": 2}', "{", "[]", '{"schema": 2, "account": "", "salt": "x"}'):
            self.write("workspace.json", bad)
            with self.assertRaisesRegex(WorkspaceError, "repair"):
                workspace.claim(self.cfg, "other@example.com")
            self.assertEqual(cli._repair(self.cfg), 0)
            self.assertEqual(workspace.identity(self.cfg), {})
        self.assertNotIn("Nothing was damaged", self.out.getvalue())

    def test_repair_leaves_a_newer_workspace_alone(self):
        self.write("workspace.json", '{"schema": 99}')
        self.write("reads.jsonl", '{"schema": 99, "new": 1}\n')
        with self.assertRaisesRegex(WorkspaceError, "newer version"):
            cli._repair(self.cfg)
        with self.assertRaisesRegex(WorkspaceError, "newer version"):
            report.build(self.cfg)
        self.assertEqual(self.text("reads.jsonl"), '{"schema": 99, "new": 1}\n')

    def test_a_reading_with_something_missing_is_damage(self):
        self.process({"1": mail("a", png(picture(1)))}, Claude())
        good = self.rows("reads.jsonl")[0]
        for path in (("email",), ("result", "is_chart"), ("second_look",), ("models",), ("result", "charts", 0, "symbol"),
                     ("result", "charts", 0, "levels", 0, "value"), ("result", "charts", 0, "levels", 0, "evidence")):  # fmt: skip
            row = json.loads(json.dumps(good))
            at = row
            for k in path[:-1]:
                at = at[k]
            del at[path[-1]]
            self.write("reads.jsonl", json.dumps(row) + "\n")
            with self.assertRaisesRegex(WorkspaceError, "line 1", msg=path):
                workspace.state(self.cfg)
        part = self.rows("partial.jsonl")[0]
        for key in ("asked", "model", "prompt", "email", "call", "reading"):
            self.write(
                "partial.jsonl", json.dumps({k: v for k, v in part.items() if k != key}) + "\n"
            )
            with self.assertRaisesRegex(WorkspaceError, "line 1", msg=key):
                workspace.rows(self.cfg, "partial.jsonl")
        self.write(
            "checks.jsonl",
            json.dumps({"schema": 2, "file": good["file"], "same": 1, "all": 1}) + "\n",
        )
        with self.assertRaisesRegex(WorkspaceError, "line 1"):
            workspace.rows(self.cfg, "checks.jsonl")
        for name in ("reads.jsonl", "sorted.jsonl"):
            row = {**good, "file": "../../x", "label": "chart"}
            self.write(name, json.dumps(row) + "\n")
            with self.assertRaises(WorkspaceError):
                workspace.rows(self.cfg, name)


class Counting(Case):
    def test_a_success_resets_the_failure_count(self):
        mails = {str(i): HttpError(500) if i % 5 else mail("ok") for i in range(1, 13)}
        with mock.patch("random.shuffle"):
            self.assertEqual(self.fetch(mails)[1], (2, 10))

    def test_emails_that_never_download_do_not_block_the_rest_for_ever(self):
        g = Gmail({str(i): HttpError(500) for i in range(1, 6)} | {"6": mail("good")})
        for _ in range(60):  # each run has a good chance of reaching it
            try:
                fetch.run(g, self.cfg)
            except ServiceError:
                pass
        self.assertEqual([e["id"] for e in self.rows("emails.jsonl")], ["6"])

    def test_nothing_is_written_to_a_damaged_workspace(self):
        with open(self.cfg.path("emails.jsonl"), "w") as fh:
            fh.write("damaged\n")
        conf = os.path.join(self.dir, "c.toml")
        with open(conf, "w") as fh:
            fh.write('senders = ["news@example.com"]\nafter = "2026/01/01"\n')
        self.assertEqual(cli.main(["report", "--config", conf]), 5)
        self.assertFalse(os.path.exists(self.cfg.path("runs.jsonl")))

    def test_a_limit_says_what_is_left(self):
        g = Gmail({str(i): mail("m") for i in range(1, 6)})
        fetch.run(g, self.cfg, 2)
        self.assertIn("3 more emails", self.out.getvalue())

    def test_images_that_could_not_be_sorted_make_the_run_partial(self):
        self.fetch({"1": mail("a", png(picture(1)))})
        conf = os.path.join(self.dir, "c.toml")
        with open(conf, "w") as fh:
            fh.write(
                'senders = ["news@example.com"]\nafter = "2026/01/01"\n[reader]\nsend_to_claude = true\n'
            )
        with (
            mock.patch.object(reader, "preflight", lambda m: "9.9"),
            mock.patch.object(reader, "ask", Claude(fail={"sort": ReaderError("x")})),
        ):
            self.assertEqual(cli.main(["sort", "--config", conf]), 1)

    def test_a_sign_in_that_allows_more_is_not_used(self):
        path = os.path.join(self.dir, "token.json")
        body = {"client_id": "a", "client_secret": "b", "refresh_token": "c"}
        for scopes, usable in (
            (fetch.SCOPES, True),
            ([*fetch.SCOPES, "https://mail.google.com/"], False),
            (["https://mail.google.com/"], False),
        ):
            with open(path, "w") as fh:
                json.dump({**body, "scopes": scopes}, fh)
            self.assertEqual(fetch._saved(path) is not None, usable)

    def test_claude_runs_in_an_empty_folder(self):
        seen = []

        def run(cmd, **kw):
            seen.append((kw["cwd"], os.listdir(kw["cwd"])))
            raise OSError

        with mock.patch("subprocess.run", run):
            with self.assertRaises(Exception):  # noqa: B017 - any failure will do here
                reader.ask("haiku", [], "x", reader.SORT)
        self.assertEqual(seen[0][1], [])
        self.assertNotEqual(os.path.realpath(seen[0][0]), os.path.realpath(os.getcwd()))


if __name__ == "__main__":
    unittest.main()
