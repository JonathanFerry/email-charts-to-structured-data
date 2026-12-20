"""Check percentage ladders (Fibonacci levels such as "61.80% (138.20)") with arithmetic instead of AI.

Every price on one ladder is start + share x range, so a misread digit stands out and a hidden one can be
worked out. A value is only changed when at least four other labels agree on the ladder and the change
explains a misreading: every visible digit fits, or all but one. Anything else is left alone.
"""
import re

LABEL = re.compile(r'^\s*(-?[\d?]+(?:\.[\d?]+)?)\s*(%?)\s*\(\s*(-?[\d?][\d?,]*(?:\.[\d?]+)?)\s*\)\s*$')
USUAL = (0, 12.5, 14.6, 20, 21.4, 23.6, 25, 33.33, 38.2, 50, 60, 61.8, 66.66, 70.7, 75, 76.4, 78.6, 80, 87.5, 88.6, 100,
         127.2, 138.2, 141.4, 150, 161.8, 200, 261.8, 361.8, 423.6)


def _parse(value):
    m = LABEL.match(value)
    if not m or (not m[2] and '.' not in m[1] and m[1] not in ('0', '1', '2')):
        return None
    price = m[3].replace(',', '')
    return {'share': m[1], 'pct': m[2], 'price': price, 'dp': len(price.partition('.')[2]), 'commas': ',' in m[3],
            'known': '?' not in m[1] + price}


def _lines(rows):
    """Lines through two labels that at least two more labels also fit, best supported first."""
    pts = [(float(r['share']), float(r['price']), k) for k, r in rows if r['known']]
    unit, found = (100 if rows[0][1]['pct'] else 1), []
    while True:
        best = None
        for a in range(len(pts)):
            for b in range(a + 1, len(pts)):
                (x1, y1, _), (x2, y2, _) = pts[a], pts[b]
                if x1 == x2 or y1 == y2:
                    continue
                slope = (y2 - y1) / (x2 - x1)
                base, tol = y1 - slope * x1, 1.5 * 10 ** -rows[0][1]['dp'] + abs(slope) * unit * 0.0001  # rounding only
                fits = [(x, y, k) for x, y, k in pts if abs(base + slope * x - y) <= tol]
                n = len({x for x, _, _ in fits})
                if n >= 4 and (best is None or n > best[0]):
                    best = (n, base, slope, tol, fits)
        if not best:
            return found
        n, _, _, tol, fits = best       # redraw through the two widest labels: least rounding error
        (x1, y1, _), (x2, y2, _) = min(fits), max(fits)
        slope = (y2 - y1) / (x2 - x1)
        found.append((n, y1 - slope * x1, slope, tol, fits))
        pts = [p for p in pts if p not in best[4]]      # each label belongs to one ladder


def _misread(seen, true):
    """How many visible characters differ; hidden ones (?) match anything. None if the lengths differ."""
    return sum(a != b and a != '?' for a, b in zip(seen, true)) if len(seen) == len(true) else None


def fix(levels):
    """Return (levels, notes). Corrected entries keep what was read in the note."""
    out, notes = [dict(x) for x in levels], []
    for pct in ('%', ''):
        rows = [(k, r) for k, r in ((k, _parse(x['value'])) for k, x in enumerate(levels)) if r and r['pct'] == pct]
        if len(rows) < 5:
            continue
        lines = _lines(rows)
        good = {k for f in lines for _, _, k in f[4]}
        for k, r in rows:
            if k in good:
                continue
            own = float(r['share']) if '?' not in r['share'] else None
            usual = own is not None and any(abs(own - (u if pct else u / 100)) < 0.011 for u in USUAL)
            shares = {f'{u if pct else u / 100:.{len(r["share"].partition(".")[2])}f}' for u in USUAL} | ({r['share']} if usual else set())
            options = {}
            for _, base, slope, tol, _ in lines:
                for share in shares:
                    price = f'{base + slope * float(share):.{r["dp"]}f}'
                    if '?' not in r['price'] and abs(float(price) - float(r['price'])) <= tol:
                        price = r['price']
                    a, b = _misread(r['share'], share), _misread(r['price'], price)
                    seen = sum(ch.isdigit() for ch in r['share'] + r['price'])
                    if a is not None and b is not None and a + b <= 1 and seen >= 4:
                        options.setdefault(a + b, set()).add((share, price))
            answers = options[min(options)] if options else set()
            if len(answers) == 1:
                share, price = answers.pop()
                if r['commas']:
                    price = f'{float(price):,.{r["dp"]}f}'
                out[k]['value'] = f'{share}{pct} ({price})'
                out[k]['sure'] = True
                notes.append(f'{out[k]["value"]} worked out from the other levels; read as {levels[k]["value"]}')
            elif lines and r['known']:
                notes.append(f'{levels[k]["value"]} does not fit the other levels; may be misread or from another ladder')
    return out, notes
