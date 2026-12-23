import random, re
from concurrent.futures import ThreadPoolExecutor, as_completed
from . import crosscheck, images, ladder, merge, reader, store

SHEET = 20
STOP = (reader.SignInError, reader.LimitError)


def state(cfg):
    emails = store.load(cfg.path('emails.jsonl'))
    first = {}
    for e in sorted(emails, key=lambda e: e['date_ms']):
        for im in e['images']:
            first.setdefault(im['file'], e)
    return (emails, first, {r['file']: r for r in store.load(cfg.path('sorted.jsonl'))},
            {r['file']: r for r in store.load(cfg.path('reads.jsonl'))})


def _img(cfg, name):
    return images.open_rgb(cfg.path('images', name))


def sort(cfg, ask=reader.ask):
    """Label every new image: repeat, skipped, chart, not_chart or unsure."""
    _, first, done, _ = state(cfg)
    out, queue = cfg.path('sorted.jsonl'), []
    known = {r['pixels']: r['file'] for r in done.values() if r.get('pixels')}
    for name in (f for f in first if f not in done):
        try:
            im = _img(cfg, name)
        except Exception as e:
            store.append(out, {'file': name, 'label': 'skipped', 'why': f'cannot open ({type(e).__name__})'})
            continue
        if min(im.size) < images.MIN_SIDE:
            store.append(out, {'file': name, 'label': 'skipped', 'why': 'too small to be a chart'})
            continue
        pixels = images.fingerprint(im)
        if pixels in known:
            store.append(out, {'file': name, 'label': 'repeat', 'of': known[pixels]})
            continue
        known[pixels] = name
        queue.append((name, pixels))

    def one(batch):
        s = images.b64png(images.sheet([_img(cfg, n) for n, _ in batch]))
        return batch, reader.sort_sheet(cfg.sort_model, s, len(batch), ask)

    failed = 0
    batches = [queue[i:i + SHEET] for i in range(0, len(queue), SHEET)]
    for (batch, labels), err in _each(one, batches, cfg.parallel):
        if err:
            failed += 1
            continue
        for (name, pixels), label in zip(batch, labels):
            store.append(out, {'file': name, 'label': label, 'pixels': pixels})
    return failed


def _each(fn, items, parallel):
    """Run in parallel; yield (result, error). A sign-in or limit problem stops everything at once."""
    with ThreadPoolExecutor(parallel) as ex:
        futs = [ex.submit(fn, i) for i in items]
        try:
            for f in as_completed(futs):
                try:
                    yield f.result(), None
                except reader.ReaderError as e:
                    print('  one request failed, will retry next run:', e)
                    yield (None, None), e
        except BaseException:
            for f in futs:
                f.cancel()
            raise


def waiting(cfg):
    _, first, done, reads = state(cfg)
    return sorted((f for f, r in done.items() if r['label'] in ('chart', 'unsure') and f not in reads),
                  key=lambda f: -first[f]['date_ms'])


def _read(cfg, name, e, ask):
    v = [images.b64png(x) for x in images.views(_img(cfg, name))]
    text = e['text'] or re.sub(r'<[^>]+>', ' ', re.sub(r'(?is)<(script|style).*?</\1>', ' ', e['html']))
    one, used = reader.read_chart(cfg.read_model, v, e['subject'], text, ask)
    if cfg.second_model:
        two, more = reader.read_chart(cfg.second_model, v, e['subject'], text, ask)     # never shown the first answer
        both = combine(one, two)
        if too_blurry(both):
            return both, {'first': used, 'second': more, 'again': []}, [one, two]
        try:
            again = crosscheck.settle(both, (cfg.read_model, cfg.second_model), v, ask)
        except reader.ReaderError as e:
            print('  second look failed, those numbers stay unconfirmed:', e)
            again = []
        return both, {'first': used, 'second': more, 'again': again}, [one, two]
    return combine(one), used, [one]


def combine(one, two=None):
    one = merge.readings(one, two) if two else {**one, 'charts': [dict(c) for c in one['charts']]}
    for c in one['charts']:
        c['levels'], c['arithmetic'] = ladder.fix([{'sure': '?' not in x['value'], **x} for x in c['levels']])
    return one


def too_blurry(result):
    """When the readings clash on a third of a picture's numbers, the ones they agree on are often wrong too: confirm none."""
    levels = [x for c in result['charts'] for x in c['levels']]
    clash = sum('?' in x['value'] for x in levels)
    if clash < 3 or 3 * clash < clash + sum(x['sure'] for x in levels):
        return False
    for x in levels:
        x['sure'] = False
    for c in result['charts']:
        c['uncertain'] = ['picture too unclear: the two readings disagree on many numbers, so none is confirmed', *c['uncertain']]
    return True


def read(cfg, limit=None, ask=reader.ask):
    first = state(cfg)[1]
    todo = waiting(cfg)[:cfg.max_reads if limit is None else limit]
    ok = failed = 0

    def one(name):
        return name, _read(cfg, name, first[name], ask)

    for (name, res), err in _each(one, todo, cfg.parallel):
        if err:
            failed += 1
            continue
        store.append(cfg.path('reads.jsonl'), {'file': name, 'email': first[name]['id'], 'model': cfg.read_model,
                                               'result': res[0], 'usage': res[1], 'raw': res[2]})
        ok += 1
    return ok, failed


def _sym(s):
    return re.sub(r'^[$@]|\.X$', '', s.strip().upper())


def facts(result):
    """The checkable facts in one reading: what the chart is, and every number on it."""
    out = set()
    for c in result['charts']:
        out.add(('symbol', _sym(c['symbol'])))
        out.add(('timeframe', re.sub(r'[^a-z0-9]', '', c['timeframe'].lower())))
        for lv in c['levels']:
            for n in re.findall(r'-?\d[\d,]*\.?\d*', lv['value']):
                out.add(('number', n.replace(',', '').rstrip('.')))
    return out or {('not a chart', '')}


def check(cfg, sample=10, ask=reader.ask, seed=None):
    """Read a random sample again, blind, and report how many facts both readings share."""
    _, first, _, reads = state(cfg)
    seen = {r['file'] for r in store.load(cfg.path('checks.jsonl'))}
    pool = sorted(f for f in reads if f not in seen)
    todo = random.Random(seed).sample(pool, min(sample, len(pool)))
    for (name, res), err in _each(lambda n: (n, _read(cfg, n, first[n], ask)), todo, cfg.parallel):
        if not err:
            a, b = facts(reads[name]['result']), facts(res[0])
            store.append(cfg.path('checks.jsonl'), {'file': name, 'same': len(a & b), 'all': len(a | b),
                                                    'only_first': sorted(a - b), 'only_second': sorted(b - a)})
    rows = store.load(cfg.path('checks.jsonl'))
    return len(rows), sum(r['same'] for r in rows), sum(r['all'] for r in rows)
