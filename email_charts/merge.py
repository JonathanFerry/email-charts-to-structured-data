"""Combine two independent readings of the same chart. Digits they agree on are kept; others become "?"."""
import re



def _plain(value):
    return re.sub(r'[\s,$]', '', value).lower()


def _apart(a, b):
    """Characters that differ between two values of equal length; None if they can't be the same label."""
    if len(a) != len(b) or any((x in '.(%)') != (y in '.(%)') for x, y in zip(a, b)):
        return None
    return sum(x != y for x, y in zip(a, b))


def _blend(a, b):
    """a's layout, with ? wherever the two readings show different digits."""
    other = iter(_plain(b))
    return ''.join(ch if re.match(r'[\s,$]', ch) else (ch if ch.lower() == o else '?')
                   for ch, o in ((ch, None if re.match(r'[\s,$]', ch) else next(other)) for ch in a))


def _numbers(value):
    return {n.replace(',', '') for n in re.findall(r'(?:(?<![\w.%)])-)?[\d?][\d?,]*(?:\.[\d?]+)?', value)}


def levels(a, b, seen_a=frozenset(), seen_b=frozenset()):
    """Return (levels, notes). seen_a and seen_b are all the numbers each reading gave for the whole image: the two may
    word a label differently or split a picture into charts differently."""
    left, out, notes = list(range(len(b))), [None] * len(a), []
    for i, x in enumerate(a):                           # same in both
        j = next((j for j in left if _plain(b[j]['value']) == _plain(x['value'])), None)
        if j is not None:
            out[i] = {**x, 'sure': '?' not in x['value']}
            left.remove(j)
    close = sorted((d, i, j) for i, x in enumerate(a) if out[i] is None for j in left
                   if (d := _apart(_plain(x['value']), _plain(b[j]['value']))) is not None
                   and d <= max(1, sum(c.isdigit() or c == '?' for c in _plain(x['value'])) // 3))
    for _, i, j in close:                               # same label, some digits differ
        if out[i] is None and j in left:
            out[i] = {**a[i], 'value': _blend(a[i]['value'], b[j]['value']), 'sure': False}
            notes.append(f'{out[i]["value"]}: read as {a[i]["value"]} and {b[j]["value"]}')
            left.remove(j)
    def backed(x, seen):
        n = _numbers(x['value'])
        return bool(n) and '?' not in x['value'] and '%(' not in _plain(x['value']) and n <= seen

    for i, x in enumerate(out):
        if x is None:
            out[i] = {**a[i], 'sure': backed(a[i], seen_b)}
    for j in left:
        if not backed(b[j], seen_a):                    # otherwise already listed, worded differently
            out.append({**b[j], 'sure': False})
    alone = [x['value'] for x in out if not x['sure'] and '?' not in x['value']]
    notes += [f'{v}: seen in only one of two readings' for v in alone]
    return out, notes


def _pairs(a, b):
    """Match up the charts in two readings by the numbers and symbol they share."""
    def score(x, y):
        vx, vy = ({_plain(l['value']) for l in c['levels']} for c in (x, y))
        return (len(vx & vy) / (len(vx | vy) or 1) + (_plain(x['symbol']) == _plain(y['symbol'])) * .5
                + (_plain(x['timeframe']) == _plain(y['timeframe'])) * .5)
    todo = sorted(((score(x, y), -abs(i - j), i, j) for i, x in enumerate(a) for j, y in enumerate(b)), reverse=True)
    pair, used = {}, set()
    for _, _, i, j in todo:
        if i not in pair and j not in used:
            pair[i] = j
            used.add(j)
    return pair, [j for j in range(len(b)) if j not in used]


def readings(a, b):
    """Merge two whole results. Text comes from the first; disagreements are listed under uncertain."""
    pair, extra = _pairs(a['charts'], b['charts'])
    seen_a, seen_b = (set().union(*(_numbers(l['value']) for c in r['charts'] for l in c['levels'])) for r in (a, b))
    charts = []
    for i, x in enumerate(a['charts']):
        c = dict(x)
        if i not in pair:
            c.update(first_year='', last_year='', direction='')
        if i in pair:
            y = b['charts'][pair[i]]
            c['levels'], notes = levels(x['levels'], y['levels'], seen_a, seen_b)
            for k in ('first_year', 'last_year', 'direction'):
                if x.get(k, '') != y.get(k, ''):
                    c[k] = ''
                    notes.append(f'{k.replace("_", " ")}: read as {x.get(k) or "none"} and {y.get(k) or "none"}')
            if x['chart_date'] != y['chart_date']:      # keep the part both agree on
                parts = []
                for p, q in zip(x['chart_date'].split('-'), y['chart_date'].split('-')):
                    if p != q:
                        break
                    parts.append(p)
                c['chart_date'] = '-'.join(parts)
                notes.append(f'chart date: read as {x["chart_date"] or "none"} and {y["chart_date"] or "none"}')
            for k in ('symbol', 'timeframe'):
                if re.sub(r'[^a-z0-9]', '', x[k].lower()) != re.sub(r'[^a-z0-9]', '', y[k].lower()):
                    notes.append(f'{k}: read as {x[k] or "none"} and {y[k] or "none"}')
            c['uncertain'] = list(x['uncertain']) + notes
        else:
            c['levels'], notes = levels(x['levels'], [], seen_a, seen_b)
            c['uncertain'] = list(x['uncertain']) + notes + ['this chart was described in only one of two readings']
        charts.append(c)
    for j in extra:
        c = {**b['charts'][j], 'first_year': '', 'last_year': '', 'direction': ''}
        c['levels'], notes = levels([], c['levels'], seen_a, seen_b)
        if not c['levels'] and b['charts'][j]['levels']:
            continue                                    # a panel the first reading put inside another chart
        c['uncertain'] = list(c['uncertain']) + ['this chart was described in only one of two readings']
        charts.append(c)
    return {'is_chart': bool(charts), 'charts': charts, 'sender_says': a['sender_says'] or b['sender_says']}
