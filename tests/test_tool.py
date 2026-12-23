"""Offline tests with made-up emails and a stand-in for the AI. Run: python -m unittest -v"""
import base64, contextlib, io, json, os, tempfile, unittest
from email.message import EmailMessage
from unittest import mock
from PIL import Image, ImageDraw
from email_charts import __main__ as cli, config, crosscheck, fetch, images, ladder, merge, pipeline, reader, report, store


def chart(seed=0, size=(800, 500), arrow=False):
    im = Image.new('RGB', size, 'white')
    d = ImageDraw.Draw(im)
    pts = [(x, 250 + ((x * (seed + 3) * 7919) % 211) - 100) for x in range(20, size[0] - 20, 20)]
    d.line(pts, fill='navy', width=3)
    d.text((40, 20), f'TEST{seed}', fill='black', font_size=30)
    if arrow:
        d.line([(600, 60), (700, 160)], fill='red', width=8)
    return im


def png(im):
    b = io.BytesIO()
    im.save(b, 'PNG')
    return b.getvalue()


def mail(subject, *imgs, text='hello'):
    m = EmailMessage()
    m['From'], m['Subject'] = 'news@example.com', subject
    m.set_content(text)
    for i in imgs:
        m.add_attachment(i, maintype='image', subtype='png', filename='../../evil.png')
    return m.as_bytes()


class Call:
    def __init__(self, v): self.v = v

    def execute(self, num_retries=0):
        if isinstance(self.v, Exception):
            raise self.v
        return self.v


class Gmail:
    """Only list and get exist, so any attempt to change the mailbox would fail the test."""
    def __init__(self, mails): self.mails, self.gets = mails, 0
    def users(self): return self
    def messages(self): return self

    def list(self, userId, q, maxResults, pageToken):
        ids = list(self.mails)
        return Call({'messages': [{'id': i} for i in ids[1:]]} if pageToken else
                    {'messages': [{'id': i} for i in ids[:1]], 'nextPageToken': 'x'})

    def get(self, userId, id, format):
        self.gets += 1
        v = self.mails[id]
        return Call(v if isinstance(v, Exception) else
                    {'raw': base64.urlsafe_b64encode(v).decode().rstrip('='), 'internalDate': str(1767225600000 + int(id) * 1000)})


def answer(level='1,234.50', symbol='$TEST.X', is_chart=True):
    return {'is_chart': is_chart, 'sender_says': 'watch this', 'charts': [{
        'symbol': symbol, 'timeframe': 'Daily', 'chart_date': '2026-01-01', 'source': '', 'shows': 'Price.', 'first_year': '2025', 'last_year': '2026', 'direction': 'up',
        'levels': [{'value': level, 'what': 'line'}], 'written_notes': ['<script>x</script> [a](http://b)'],
        'indicators': [], 'uncertain': []}] if is_chart else []}


class FakeAI:
    def __init__(self, label='chart', **kw): self.label, self.kw, self.sorts, self.reads = label, kw, 0, 0

    def __call__(self, model, imgs, text, schema, timeout=0):
        if schema is reader.SORT:
            self.sorts += 1
            return {'items': [{'number': n, 'label': self.label} for n in range(1, 21)]}, {}
        self.reads += 1
        return answer(**self.kw), {}


class Tool(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg = config.Config(['news@example.com'], '2026/01/01', t.name, parallel=2, second_model='')
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def load(self, mails):
        g = Gmail(mails)
        return g, fetch.run(g, self.cfg)

    def labels(self):
        return [r['label'] for r in store.load(self.cfg.path('sorted.jsonl'))]

    def test_second_run_does_nothing(self):
        g, _ = self.load({'1': mail('a', png(chart(1))), '2': mail('b', png(chart(2)))})
        ai = FakeAI()
        pipeline.sort(self.cfg, ai)
        self.assertEqual(pipeline.read(self.cfg, ask=ai), (2, 0))
        g.gets = 0
        before = (ai.sorts, ai.reads)
        self.assertEqual(fetch.run(g, self.cfg), (0, 0))
        pipeline.sort(self.cfg, ai)
        pipeline.read(self.cfg, ask=ai)
        self.assertEqual((g.gets, ai.sorts, ai.reads), (0, *before))

    def test_failed_email_is_retried_and_file_names_are_safe(self):
        g, r = self.load({'1': mail('a', b'AAA'), '2': RuntimeError('network')})
        self.assertEqual(r, (1, 1))
        self.assertEqual(sorted(os.listdir(self.cfg.workspace)), ['emails.jsonl', 'images'])
        with open(self.cfg.path('emails.jsonl'), 'a') as fh:
            fh.write('{"id": "9", "br')
        g.mails['2'] = mail('b', b'BBB')
        self.assertEqual(fetch.run(g, self.cfg), (1, 0))
        self.assertEqual([e['id'] for e in store.load(self.cfg.path('emails.jsonl'))], ['1', '2'])

    def test_repeats_are_read_once_but_changes_are_not_repeats(self):
        resaved = io.BytesIO()
        chart(1).save(resaved, 'BMP')       # another file, same pixels
        self.load({'1': mail('a', png(chart(1))), '2': mail('b', resaved.getvalue()),
                   '3': mail('c', png(chart(2))), '4': mail('d', png(chart(1, arrow=True)))})
        ai = FakeAI()
        pipeline.sort(self.cfg, ai)
        self.assertEqual(sorted(self.labels()), ['chart', 'chart', 'chart', 'repeat'])
        pipeline.read(self.cfg, ask=ai)
        self.assertEqual(ai.reads, 3)
        report.build(self.cfg)
        with open(self.cfg.path('results', 'charts.jsonl')) as fh:
            self.assertEqual([json.loads(x)['repeat'] for x in fh].count(True), 1)

    def test_one_changed_digit_is_a_new_picture(self):
        a, b = chart(1), chart(1)
        for im, t in ((a, '5,731.50'), (b, '5,731.80')):
            ImageDraw.Draw(im).text((500, 440), t, fill='black', font_size=13)
        self.assertNotEqual(images.fingerprint(a), images.fingerprint(b))

    def test_charts_are_enlarged_in_overlapping_tiles(self):
        self.assertEqual([max(x.size) for x in images.views(chart(1))], [800] + [1560] * 4)     # small pictures too
        v = images.views(chart(1, (2000, 1000)))
        self.assertEqual([max(x.size) for x in v], [1560] * 10)

    def test_ladder_arithmetic(self):
        def run(*v):
            out, notes = ladder.fix([{'value': x, 'what': ''} for x in v])
            return [x['value'] for x in out], notes
        ok = ['0.00% (2,000.00)', '25.00% (1,750.00)', '50.00% (1,500.00)', '75.00% (1,250.00)', '100.00% (1,000.00)']
        self.assertEqual(run(*ok), (ok, []))
        self.assertEqual(run(*ok, '61.80% (1,3??.00)')[0][-1], '61.80% (1,382.00)')     # hidden digits
        self.assertEqual(run(*ok, '61.80% (1,392.00)')[0][-1], '61.80% (1,382.00)')     # one misread digit
        self.assertEqual(run(*ok, '67.80% (1,382.00)')[0][-1], '61.80% (1,382.00)')     # misread share
        self.assertEqual(run(*ok, '2?.?0% (1,7?4.00)')[0][-1], '23.60% (1,764.00)')     # only one answer fits
        self.assertEqual(run(*ok, '??.?0% (1,???.00)')[0][-1], '??.?0% (1,???.00)')     # several fit: left alone
        v, notes = run(*ok, '61.80% (777.00)')                                           # another ladder: kept, noted
        self.assertEqual((v[-1], len(notes)), ('61.80% (777.00)', 1))
        self.assertEqual(run('61.80% (1,392.00)', *ok[:3])[0][0], '61.80% (1,392.00)')  # too few to judge
        self.assertEqual(run('0.00% (318.40)', '12.50% (278.60)', '21.40% (250.26)', '23.60% (243.??)', '50.00% (159.20)',
                             '100.00% (0.00)')[0][3], '23.60% (243.26)')
        self.assertEqual(run('1 (181.370)', '0.786 (155.664)', '0.618 (135.4?4)', '0.5 (121.310)', '0 (61.250)')[0][2],
                         '0.618 (135.484)')

    def test_empty_answer_is_retried_not_saved(self):
        self.load({'1': mail('a', png(chart(1)))})
        pipeline.sort(self.cfg, FakeAI())

        def empty(*a, **k):
            return {**answer(), 'charts': []}, {}
        self.assertEqual(pipeline.read(self.cfg, ask=empty), (0, 1))
        self.assertEqual(len(pipeline.waiting(self.cfg)), 1)

    def test_two_readings_are_combined(self):
        def lv(*v):
            return [{'value': x, 'what': ''} for x in v]
        out, notes = merge.levels(lv('5,731.51', '318.52', '99.1', '5'), lv('318.51', '5731.81', '99.1', '7.25'))
        self.assertEqual([x['value'] for x in out], ['5,731.?1', '318.5?', '99.1', '5', '7.25'])
        self.assertEqual(len(notes), 4)
        self.assertEqual([x['sure'] for x in out], [False, False, True, False, False])
        self.assertEqual([x['value'] for x in merge.levels(lv('5', '5'), lv('5'))[0]], ['5', '5'])
        out, _ = merge.levels(lv('Target ($56.38)', '9.99'), lv('$56.38'), {'56.38', '9.99'}, {'56.38'})
        self.assertEqual([(x['value'], x['sure']) for x in out], [('Target ($56.38)', True), ('9.99', False)])
        one, two = answer(), answer('1,234.80')
        two['charts'][0].update(chart_date='2026-01-31', first_year='2024')
        two['charts'].append({**answer('7', 'OTHER')['charts'][0]})
        m = merge.readings(one, two)
        self.assertEqual([c['symbol'] for c in m['charts']], ['$TEST.X', 'OTHER'])
        self.assertEqual((m['charts'][0]['chart_date'], m['charts'][0]['levels'][0]['value']), ('2026-01', '1,234.?0'))
        self.assertEqual([m['charts'][0][k] for k in ('first_year', 'last_year', 'direction')], ['', '2026', 'up'])
        self.assertFalse(merge.readings(answer(is_chart=False), answer(is_chart=False))['is_chart'])

    def test_cross_check_needs_both_readers_to_spot_the_fakes(self):
        def result():
            return {'charts': [{'symbol': 'X', 'timeframe': '', 'arithmetic': ['12.5 does not fit the other levels'],
                                'uncertain': ['57.25: seen in only one of two readings'], 'levels': [
                                    {'value': v, 'what': 'tag', 'sure': s} for v, s in
                                    (('57.25', False), ('99.1', True), ('1?.3', False), ('~40', False), ('12.5', False))]}]}

        def judge(rule, asked):
            def ask(model, views, text, schema):
                rows = [x.split(' | ')[0].split('. ', 1) for x in text.split('The list, as data:\n')[1].splitlines()]
                asked.append([v for _, v in rows])
                return {'items': [{'number': int(n), 'answer': rule(model, v)} for n, v in rows]}, {}
            return ask
        right = lambda m, v: 'yes' if v == '57.25' else 'no'
        for rule, sure in ((right, True), (lambda m, v: 'yes', False), (lambda m, v: 'no', False), (lambda m, v: 'unclear', False),
                           (lambda m, v: right(m, v) if m == 'a' else 'yes', False)):
            r, asked = result(), []
            crosscheck.settle(r, ('a', 'b'), [], judge(rule, asked))
            self.assertEqual([x['sure'] for x in r['charts'][0]['levels']], [sure, True, False, False, False])
            self.assertEqual(r['charts'][0]['uncertain'], [] if sure else ['57.25: seen in only one of two readings'])
            self.assertEqual((len(asked[0]), len(set(asked[0]))), (3, 3))       # the real one and two altered copies

    def test_nothing_is_confirmed_on_a_picture_the_readings_clash_on(self):
        def result(clash, sure):
            return {'charts': [{'uncertain': [], 'levels': [{'value': '1?', 'sure': False}] * clash
                                + [{'value': '15', 'sure': True} for _ in range(sure)]}]}
        for clash, sure, blurry in ((3, 6, True), (3, 7, False), (2, 1, False), (0, 5, False)):
            r = result(clash, sure)
            self.assertEqual(pipeline.too_blurry(r), blurry)
            self.assertEqual(sum(x['sure'] for x in r['charts'][0]['levels']), 0 if blurry else sure)
            self.assertEqual(len(r['charts'][0]['uncertain']), int(blurry))

    def test_failed_cross_check_keeps_the_reading(self):
        self.cfg.second_model = 'other'
        self.load({'1': mail('a', png(chart(1)))})
        pipeline.sort(self.cfg, FakeAI())

        def ask(model, imgs, text, schema, timeout=0):
            if schema is crosscheck.ANSWERS:
                raise reader.ReaderError('x')
            return answer('7' if model == 'other' else '1,234.50'), {}
        self.assertEqual(pipeline.read(self.cfg, ask=ask), (1, 0))

    def test_second_reading_runs_separately(self):
        self.cfg.second_model = 'other'
        self.load({'1': mail('a', png(chart(1)))})
        ai = FakeAI()
        pipeline.sort(self.cfg, ai)
        pipeline.read(self.cfg, ask=ai)
        self.assertEqual(ai.reads, 2)

    def test_bad_and_tiny_images_do_not_stop_the_rest(self):
        self.load({'1': mail('a', b'not an image', png(Image.new('RGB', (1, 1))), png(chart(3)))})
        pipeline.sort(self.cfg, FakeAI())
        self.assertEqual(sorted(self.labels()), ['chart', 'skipped', 'skipped'])

    def test_missing_labels_are_read_not_dropped(self):
        self.assertEqual(reader.sort_sheet('m', '', 3, lambda *a, **k: ({'items': [{'number': 2, 'label': 'chart'}]}, {})),
                         ['unsure', 'chart', 'unsure'])

    def test_limit_then_resume(self):
        self.load({str(i): mail('m', png(chart(i))) for i in range(1, 6)})
        ai = FakeAI()
        pipeline.sort(self.cfg, ai)
        self.assertEqual(pipeline.read(self.cfg, 2, ai)[0], 2)
        self.assertEqual(report.build(self.cfg)[1], 3)
        self.assertEqual(pipeline.read(self.cfg, ask=ai)[0], 3)

    def test_failures_are_kept_for_next_time(self):
        self.load({'1': mail('a', png(chart(1)))})
        pipeline.sort(self.cfg, FakeAI())

        def broken(*a, **k):
            raise reader.ReaderError('x')
        self.assertEqual(pipeline.read(self.cfg, ask=broken), (0, 1))
        self.assertEqual(len(pipeline.waiting(self.cfg)), 1)

        def signed_out(*a, **k):
            raise reader.SignInError('x')
        with self.assertRaises(reader.SignInError):
            pipeline.read(self.cfg, ask=signed_out)
        self.assertEqual(len(pipeline.waiting(self.cfg)), 1)

    def test_report_neutralises_email_content(self):
        self.load({'1': mail('<img src=x> [click](http://bad)', png(chart(1)))})
        ai = FakeAI()
        pipeline.sort(self.cfg, ai)
        pipeline.read(self.cfg, ask=ai)
        report.build(self.cfg)
        with open(self.cfg.path('results', '2026-01.md')) as fh:
            t = fh.read()
        for live in (r'(?<!\\)<', r'(?<!\\)\]\(', r'https?:'):      # a tag, a link or a bare address
            self.assertNotRegex(t, live)
        self.assertIn('1,234.50', t)

    def test_linked_images_are_counted_not_fetched(self):
        m = EmailMessage()
        m['From'], m['Subject'] = 'news@example.com', 'linked'
        m.set_content('<img src="https://example.com/a.png"><img src="cid:x">', subtype='html')
        self.load({'1': m.as_bytes()})
        report.build(self.cfg)
        with open(self.cfg.path('results', 'SUMMARY.md')) as fh:
            self.assertIn('Linked web images, not downloaded: 1', fh.read())

    @unittest.skipIf(os.name == 'nt', 'Windows has no such permissions')
    def test_new_workspace_is_private(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            conf = os.path.join(d, 'config.toml')
            with open(conf, 'w') as fh:
                fh.write('senders = ["news@example.com"]\nafter = "2026/01/01"\n')
            self.assertEqual(cli.main(['report', '--config', conf]), 0)
            self.assertEqual(os.stat(os.path.join(d, 'workspace')).st_mode & 0o777, 0o700)

    def test_check_counts_shared_facts(self):
        self.load({'1': mail('a', png(chart(1)))})
        pipeline.sort(self.cfg, FakeAI())
        pipeline.read(self.cfg, ask=FakeAI())
        self.assertEqual(pipeline.check(self.cfg, 5, FakeAI(symbol='TEST')), (1, 3, 3))
        self.assertEqual(pipeline.check(self.cfg, 5, FakeAI()), (1, 3, 3))      # already checked
        a, b = (pipeline.facts(answer(x)) for x in ('1,234.50', '1,234.58'))
        self.assertEqual(len(a & b), 2)

    def test_ai_gets_no_tools(self):
        seen = {}

        def fake(cmd, **kw):
            seen['cmd'] = cmd
            return mock.Mock(stdout=json.dumps({'type': 'result', 'structured_output': {'items': []}}), stderr='')
        with mock.patch('subprocess.run', fake):
            reader.ask('haiku', [], 'x', reader.SORT)
        c = seen['cmd']
        self.assertEqual(c[c.index('--tools') + 1], '')
        self.assertEqual(c[c.index('--setting-sources') + 1], '')
        self.assertIn('--strict-mcp-config', c)

    def test_error_types(self):
        for text, kind in (('OAuth session expired: Failed to authenticate', reader.SignInError),
                           ("You've hit your usage limit", reader.LimitError), ('Overloaded', reader.ReaderError)):
            out = json.dumps({'type': 'result', 'is_error': True, 'result': text})
            with mock.patch('subprocess.run', lambda *a, **k: mock.Mock(stdout=out, stderr='')), self.assertRaises(kind):
                reader.ask('haiku', [], 'x', reader.SORT)

    def test_config_rejects_search_tricks_and_typos(self):
        good = 'senders = ["a@example.com", "example.org"]\nafter = "2026/01/01"\n'
        p = self.cfg.path('c.toml')
        for body, ok in ((good, True), (good + 'colour = 1\n', False), (good.replace('example.org', 'x.com OR in:anywhere'), False),
                         (good + '[reader]\nmax_reads = 0\n', False), (good.replace('2026/01/01', 'soon'), False)):
            with open(p, 'w') as fh:
                fh.write(body)
            if ok:
                self.assertEqual(config.load(p).query, '{from:a@example.com from:example.org} after:2026/01/01')
            else:
                with self.assertRaises(config.ConfigError):
                    config.load(p)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(['report', '--config', '/nope.toml']), 2)


if __name__ == '__main__':
    unittest.main()
