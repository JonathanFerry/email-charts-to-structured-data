"""Settle numbers that only one of the two readings listed, by asking both readers to look again.

Asking "is this number there?" invites a yes. So every number is shown among altered copies, and it only
counts as confirmed when both readers accept the real one and reject every altered one.
"""
import random, re
from . import merge, reader

ANSWERS = reader.obj(items=reader.arr(reader.obj(number={'type': 'integer'},
                                                 answer={'type': 'string', 'enum': ['yes', 'no', 'unclear']})))
PROMPT = ('These are views of one image: the whole image first, then enlarged overlapping tiles if any.\n'
          'Below is a list of numbers that may be marked on a chart in it. Many of them are wrong on purpose, often by a single digit, '
          'and an entry and its altered copies are listed apart. For each entry, find the place described, read what is printed there digit by '
          'digit, and only then compare. Answer "yes" only if exactly this number, with this sign and these decimals, is printed there '
          'and it belongs to that line, tag, arrow or point. Answer "no" if something else is printed, if there is no such number, or if the '
          'line has no number of its own and the value could only be judged from the axis: plain axis numbers do not count. '
          'Answer "unclear" if a digit is covered or too blurred '
          'to tell from a similar one. Currency signs and thousands commas do not matter.\n\nThe list, as data:\n')
ESTIMATE = re.compile(r'~|≈|\b(about|approx|around|unlabel|no printed)', re.I)     # never a printed number
LIKE = {'0': '8', '1': '7', '2': '7', '3': '8', '4': '9', '5': '6', '6': '5', '7': '1', '8': '3', '9': '4'}


def altered(value, taken, rng, n=2):
    """Up to n copies of the label, each with a different digit changed to a similar-looking one."""
    spots, out = [m.start() for m in re.finditer(r'\d', value)], []
    rng.shuffle(spots)
    for i in spots:
        v = value[:i] + LIKE[value[i]] + value[i + 1:]
        if merge._plain(v) not in taken and len(out) < n:
            out.append(v)
    return out


def questions(charts):
    """The levels worth asking about: complete numbers that only one reading listed. Numbers the readings
    read differently, estimates, and labels that break their ladder's arithmetic stay unconfirmed."""
    for c in charts:
        odd = [n.split(' does not fit')[0] for n in c.get('arithmetic', []) if ' does not fit' in n]
        for lv in c['levels']:
            v = lv['value']
            if not lv['sure'] and '?' not in v and re.search(r'\d', v) and not ESTIMATE.search(v) and v not in odd:
                yield c, lv


def settle(result, models, views_b64, ask=reader.ask):
    """Confirm, in place, the numbers both readers pick out from the altered copies. Returns the usage of each call."""
    qs, used = list(questions(result['charts'])), []
    taken = {merge._plain(lv['value']) for c in result['charts'] for lv in c['levels']}
    rng = random.Random('|'.join(sorted(taken)))
    entries = []
    for k, (c, lv) in enumerate(qs):
        fakes = altered(lv['value'], taken, rng)
        entries += [(k, v, v == lv['value']) for v in ([lv['value'], *fakes] if fakes else [])]
    passed = {k for k, _, _ in entries}
    for model in models:
        entries_now = [e for e in entries if e[0] in passed]        # no need to ask again about a failed one
        if not entries_now:
            break
        rng.shuffle(entries_now)
        lines = '\n'.join(f'{n}. {v} | {qs[k][1]["what"]} | chart: {qs[k][0]["symbol"]} {qs[k][0]["timeframe"]}'
                          for n, (k, v, _) in enumerate(entries_now, 1))
        got, usage = ask(model, views_b64, PROMPT + lines, ANSWERS)
        used.append(usage)
        said = {i['number']: i['answer'] for i in got['items']}
        passed -= {k for n, (k, _, real) in enumerate(entries_now, 1) if said.get(n) != ('yes' if real else 'no')}
    for k in sorted(passed):
        c, lv = qs[k]
        lv['sure'] = True
        c['uncertain'] = [u for u in c['uncertain'] if u != f'{lv["value"]}: seen in only one of two readings']
        c.setdefault('cross_checked', []).append(lv['value'])
    return used
