"""Failure injection: interrupted writes, damaged files and competing runs."""

import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from email_charts import store
from email_charts.errors import WorkspaceError

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Files(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir, self.path = t.name, os.path.join(t.name, "x.jsonl")

    def put(self, data):
        with open(self.path, "wb") as fh:
            fh.write(data)

    def raw(self, path=None):
        with open(path or self.path, "rb") as fh:
            return fh.read()

    def test_every_possible_cut_loses_at_most_the_last_row(self):
        rows = [{"id": 1, "t": "é ✓"}, {"id": 2, "t": "½"}]
        for r in rows:
            store.append(self.path, r)
        whole = self.raw()
        first = whole.index(b"\n") + 1
        for cut in range(first, len(whole) + 1):
            self.put(whole[:cut])
            got = store.load(self.path)
            self.assertIn(got, (rows[:1], rows))
            store.append(self.path, {"id": 3})
            self.assertEqual(store.load(self.path), [*got, {"id": 3}], cut)

    def test_a_cut_off_line_is_set_aside_not_deleted(self):
        self.put(b'{"id": 1}\n{"id": 2, "t": "\xc3')
        store.append(self.path, {"id": 3})
        self.assertEqual(self.raw(), b'{"id": 1}\n{"id": 3}\n')
        self.assertEqual(self.raw(self.path + ".recovered"), b'{"id": 2, "t": "\xc3\n')

    def test_damage_in_the_middle_stops_and_names_the_line(self):
        for bad in (b'{"id": 2, BROKEN', b"5", b"\xff\xfe", b"[]", b"null"):
            self.put(b'{"id": 1}\n' + bad + b'\n{"id": 3}\n')
            before = self.raw()
            with self.assertRaisesRegex(WorkspaceError, "damaged at line 2"):
                store.load(self.path)
            self.assertEqual(self.raw(), before)

    def test_a_row_that_fails_its_check_is_damage(self):
        self.put(b'{"id": 1}\n{"other": 1}\n')
        with self.assertRaisesRegex(WorkspaceError, "line 2"):
            store.load(self.path, lambda r: type(r["id"]) is int)

    def test_repair_keeps_good_lines_and_moves_the_rest(self):
        self.put(b'{"id": 1}\n{BAD\n{"id":3}\n{"id": 4')
        self.assertEqual(store.repair(self.path), 2)
        self.assertEqual(self.raw(), b'{"id": 1}\n{"id":3}\n')
        self.assertEqual(self.raw(self.path + ".recovered"), b'{BAD\n{"id": 4\n')
        self.assertEqual(store.repair(self.path), 0)
        self.assertEqual(store.repair(self.path + ".missing"), 0)

    def test_a_failed_replacement_leaves_the_old_file(self):
        store.write(self.path, "old")
        with mock.patch("os.replace", side_effect=OSError("disk")), self.assertRaises(OSError):
            store.write(self.path, "new")
        self.assertEqual(self.raw(), b"old")
        self.assertEqual(os.listdir(self.dir), ["x.jsonl"])

    def test_a_file_briefly_in_use_is_replaced_after_a_wait(self):
        real, calls = os.replace, []

        def busy(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError
            real(a, b)

        with mock.patch("os.replace", busy), mock.patch("time.sleep"):
            store.write(self.path, "new")
        self.assertEqual(self.raw(), b"new")

    def test_threads_do_not_mix_lines(self):
        jobs = [
            threading.Thread(target=store.append, args=(self.path, {"n": n, "t": "x" * 5000}))
            for n in range(40)
        ]
        for j in jobs:
            j.start()
        for j in jobs:
            j.join()
        self.assertEqual(sorted(r["n"] for r in store.load(self.path)), list(range(40)))

    def test_unpaired_surrogates_do_not_stop_a_run(self):
        store.append(self.path, {"t": "a\ud800b"})
        self.assertEqual(store.load(self.path), [{"t": "a?b"}])

    def test_one_run_at_a_time_and_a_crash_frees_the_lock(self):
        code = (
            "import sys, time; from email_charts import store\n"
            "store.WorkspaceLock(sys.argv[1]).__enter__(); print('locked', flush=True); time.sleep(60)"
        )
        p = subprocess.Popen(
            [sys.executable, "-c", code, self.dir], stdout=subprocess.PIPE, cwd=HERE
        )
        try:
            self.assertEqual(p.stdout.readline().strip(), b"locked")
            with self.assertRaisesRegex(WorkspaceError, "another email-charts run"):
                store.WorkspaceLock(self.dir).__enter__()
        finally:
            p.kill()
            p.wait()
            p.stdout.close()
        with store.WorkspaceLock(self.dir):
            pass


if __name__ == "__main__":
    unittest.main()
