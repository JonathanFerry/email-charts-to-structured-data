"""Integration: Gmail is read, never changed, and one workspace holds one account."""

import ast
import json
import os
import re
import sys
import types
import unittest
from email.message import EmailMessage
from unittest import mock

from email_charts import fetch, store, workspace
from email_charts.errors import LimitError, ServiceError, SignInError, WorkspaceError
from tests.support import Case, Gmail, HttpError, mail, picture, png


class Fetching(Case):
    def test_a_failed_email_is_retried_and_names_are_safe(self):
        g, r = self.fetch({"1": mail("a", b"AAA"), "2": RuntimeError("private words")})
        self.assertEqual(r, (1, 1))
        self.assertNotIn("private words", self.out.getvalue())
        self.assertEqual([len(f) for f in os.listdir(self.cfg.path("images"))], [68])
        with open(self.cfg.path("emails.jsonl"), "a") as fh:
            fh.write('{"id": "9", "br')
        g.mails["2"] = mail("b", b"BBB")
        self.assertEqual(fetch.run(g, self.cfg), (1, 0))
        self.assertEqual([e["id"] for e in self.rows("emails.jsonl")], ["1", "2"])

    def test_second_run_fetches_nothing(self):
        g, _ = self.fetch({"1": mail("a"), "2": mail("b")})
        g.gets = 0
        self.assertEqual((fetch.run(g, self.cfg), g.gets), ((0, 0), 0))

    def test_limit(self):
        g = Gmail({str(i): mail("m") for i in range(1, 6)})
        self.assertEqual(fetch.run(g, self.cfg, 2), (2, 0))
        self.assertEqual(fetch.run(g, self.cfg), (3, 0))

    def test_errors_that_stop_everything(self):
        for error, kind in (
            (HttpError(401), SignInError),
            (HttpError(403), LimitError),
            (HttpError(429), LimitError),
        ):
            with self.assertRaises(kind) as e:
                self.fetch({"1": error, "2": mail("b")})
            self.assertNotIn("secret", str(e.exception))
        self.assertEqual(self.rows("emails.jsonl"), [])

    def test_many_failures_in_a_row_are_a_service_problem(self):
        with self.assertRaises(ServiceError):
            self.fetch({str(i): HttpError(500) for i in range(1, 10)})

    def test_a_listing_failure_is_explained(self):
        g = Gmail({})
        with mock.patch.object(
            g, "list", lambda **k: mock.Mock(execute=mock.Mock(side_effect=OSError))
        ):
            with self.assertRaises(ServiceError):
                fetch.run(g, self.cfg)

    def test_a_full_disk_stops_the_run(self):
        with mock.patch("email_charts.store.write", side_effect=OSError(28, "full")):
            workspace.claim, old = (lambda *a: ""), workspace.claim
            self.addCleanup(setattr, workspace, "claim", old)
            with self.assertRaises(WorkspaceError):
                self.fetch({"1": mail("a", b"AAA")})

    def test_unlabelled_pictures_and_odd_text(self):
        m = EmailMessage()
        m["Subject"] = "x"
        m.set_content("caf\u00e9", charset="latin-1")
        m.add_attachment(
            png(picture()), maintype="application", subtype="octet-stream", filename="C.PNG"
        )
        m.add_attachment(b"zz", maintype="application", subtype="octet-stream", filename="C.exe")
        raw = m.as_bytes().replace(b"iso-8859-1", b"no-such-set")
        got = fetch.parse(raw, self.cfg.path("images"))
        self.assertEqual([i["file"][-4:] for i in got["images"]], [".png"])
        self.assertIn("caf", got["text"])

    def test_linked_images_are_counted_not_fetched(self):
        got = fetch.parse(
            mail("x", html='<img src="https://example.com/a.png"><img src="cid:x">'),
            self.cfg.path("images"),
        )
        self.assertEqual((got["linked_images"], got["images"]), (1, []))


class Accounts(Case):
    def test_another_account_is_refused(self):
        self.fetch({"1": mail("a")})
        with self.assertRaisesRegex(WorkspaceError, "different Gmail account"):
            self.fetch({"5": mail("z")}, address="other@example.com")
        self.assertEqual(len(self.rows("emails.jsonl")), 1)
        self.fetch({"2": mail("b")}, address="ME@example.com ")

    def test_the_address_is_not_stored(self):
        self.fetch({"1": mail("a")})
        self.assertNotIn("me@example.com", self.text("workspace.json"))

    def test_a_changed_search_is_mentioned(self):
        self.fetch({"1": mail("a")})
        self.cfg.senders.append("two@example.com")
        self.fetch({"1": mail("a")})
        self.assertIn("start date changed", self.out.getvalue())

    def test_a_workspace_from_before_accounts_were_noted(self):
        self.fetch({"1": mail("a")})
        os.unlink(self.cfg.path("workspace.json"))
        with self.assertRaisesRegex(WorkspaceError, "none of this workspace"):
            self.fetch({"7": mail("z")}, address="other@example.com")
        self.fetch({"1": mail("a")})  # the right account is accepted
        self.assertTrue(workspace.identity(self.cfg)["account"])

    def test_a_damaged_or_newer_workspace_is_refused(self):
        for text in ("{", "[]", "{}", json.dumps({"schema": 99})):
            store.write(self.cfg.path("workspace.json"), text)
            with self.assertRaises(WorkspaceError):
                workspace.identity(self.cfg)


class ReadOnly(unittest.TestCase):
    def test_the_only_permission_is_reading(self):
        self.assertEqual(fetch.SCOPES, ["https://www.googleapis.com/auth/gmail.readonly"])

    def test_the_code_calls_nothing_that_changes_a_mailbox(self):
        """Every method reached through svc.users() is on a short list of reading methods."""
        with open(fetch.__file__, encoding="utf-8") as fh:
            source = fh.read()
        used = set(re.findall(r"(?:messages|users)\(\)(?=\.(\w+)\()", source))
        self.assertEqual(used, {"messages", "getProfile", "list", "get"})
        folder = os.path.dirname(fetch.__file__)
        for f in os.listdir(folder):
            if f.endswith(".py") and f != "fetch.py":
                with open(os.path.join(folder, f), encoding="utf-8") as fh:
                    names = {
                        n.attr
                        for n in ast.walk(ast.parse(fh.read()))
                        if isinstance(n, ast.Attribute)
                    }
                self.assertNotIn("messages", names, f)


class FakeCreds:
    def __init__(self, valid=True, error=None, scopes=None):
        self.valid, self.error, self.refresh_token, self.granted_scopes = valid, error, "r", scopes

    def refresh(self, request):
        if self.error:
            raise self.error
        self.valid = True

    def to_json(self):
        return json.dumps({"scopes": fetch.SCOPES, "token": "SECRET"})


class SignIn(Case):
    def setUp(self):
        super().setUp()
        self.conf = os.path.join(self.dir, "conf")
        os.makedirs(self.conf)
        self.token, self.client = (
            os.path.join(self.conf, f) for f in ("token.json", "client.json")
        )
        for p in (
            mock.patch.object(fetch, "CONF", self.conf),
            mock.patch("googleapiclient.discovery.build", lambda *a, **k: "service"),
        ):
            p.start()
            self.addCleanup(p.stop)

    def connect(self, saved=None, flow=None, tty=True):
        made = types.SimpleNamespace(run_local_server=lambda **k: flow)
        if isinstance(flow, Exception):
            made.run_local_server = mock.Mock(side_effect=flow)
        with (
            mock.patch.object(fetch, "_saved", lambda p: saved),
            mock.patch(
                "google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file",
                lambda *a: made,
            ),
            mock.patch.object(sys, "stdin", mock.Mock(isatty=lambda: tty)),
        ):
            return fetch.service()

    def mode(self, path):
        return os.stat(path).st_mode & 0o777

    @unittest.skipIf(os.name == "nt", "Windows has no such permissions")
    def test_sign_in_files_are_closed_to_others(self):
        for p in (self.token, self.client):
            with open(p, "w") as fh:
                fh.write("{}")
            os.chmod(p, 0o644)
        self.assertEqual(self.connect(flow=FakeCreds()), "service")
        self.assertEqual((self.mode(self.token), self.mode(self.client)), (0o600, 0o600))

    def test_saved_sign_ins_that_cannot_be_used(self):
        self.assertIsNone(fetch._saved(self.token))
        for body in ("{", "[]", json.dumps({"scopes": ["https://mail.google.com/"], "token": "x"}),
                     json.dumps({"scopes": fetch.SCOPES})):  # fmt: skip
            with open(self.token, "w") as fh:
                fh.write(body)
            self.assertIsNone(fetch._saved(self.token))
        good = {
            "scopes": fetch.SCOPES,
            "client_id": "a",
            "client_secret": "b",
            "refresh_token": "c",
        }
        with open(self.token, "w") as fh:
            json.dump(good, fh)
        self.assertEqual(fetch._saved(self.token).refresh_token, "c")

    def test_refreshing(self):
        from google.auth.exceptions import RefreshError, TransportError

        self.assertEqual(self.connect(FakeCreds(valid=False)), "service")
        with self.assertRaises(ServiceError):  # no network: the sign-in is kept
            self.connect(FakeCreds(valid=False, error=TransportError("x")))
        with self.assertRaisesRegex(SignInError, "client.json is missing"):
            self.connect(FakeCreds(valid=False, error=RefreshError("x")))

    def test_signing_in_needs_a_person(self):
        open(self.client, "w").close()
        with self.assertRaisesRegex(SignInError, "in a terminal"):
            self.connect(tty=False)
        with self.assertRaisesRegex(SignInError, "did not finish"):
            self.connect(flow=RuntimeError("x"))
        with self.assertRaisesRegex(SignInError, "read-only"):
            self.connect(flow=FakeCreds(scopes=["https://mail.google.com/"]))
        self.assertFalse(os.path.exists(self.token))


if __name__ == "__main__":
    unittest.main()
