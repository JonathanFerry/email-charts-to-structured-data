"""Write the results: one Markdown file per month, a summary, and charts.jsonl for programs."""
import collections, datetime, json, os, re
from . import pipeline


def clean(s):
    """Email text is not trusted: no HTML, links, images or line breaks may survive into the Markdown."""
    s = re.sub(r'\s+', ' ', str(s)).strip()
    s = re.sub(r'([\\`*_\[\]<>|#!])', r'\\\1', s)
    return re.sub(r'(?i)\b(https?|ftp|file|javascript|data):', r'\1&#58;', s)


def _write(path, text):
    with open(path + '.part', 'w', encoding='utf-8') as fh:
        fh.write(text)
    os.replace(path + '.part', path)


def build(cfg):
    emails, _, done, reads = pipeline.state(cfg)
    out = cfg.path('results')
    os.makedirs(out, exist_ok=True)
    months, rows, symbols = collections.defaultdict(list), [], collections.Counter()
    for e in sorted(emails, key=lambda e: -e['date_ms']):
        when = datetime.datetime.fromtimestamp(e['date_ms'] / 1000, datetime.timezone.utc)
        part, seen = [], set()
        for im in e['images']:
            r = done.get(im['file'], {})
            name = r.get('of', im['file'])
            if name in seen or name not in reads or not reads[name]['result']['is_chart']:
                continue
            seen.add(name)
            res = reads[name]['result']
            first = reads[name]['email'] == e['id']
            for c in res['charts']:
                rows.append({'email_id': e['id'], 'email_time_utc': when.isoformat(), 'image': name,
                             'repeat': not first, **c, 'sender_says': res['sender_says'] if first else ''})
                symbols[c['symbol']] += 1
                title = clean(c['symbol']) or 'Chart'
                part.append(f'### {title}' + (f' ({clean(c["timeframe"])})' if c['timeframe'] else '') + '\n')
                part.append(clean(c['shows']) + (' *(sent before)*' if not first else '') + '\n')
                a, b = c.get('first_year'), c.get('last_year')
                years = a if a == b else f'{a}–{b}' if a and b else f'from {a}' if a else f'to {b}' if b else ''
                ends = {'up': 'ends higher than it starts', 'down': 'ends lower than it starts', 'flat': 'ends about where it starts'}
                for label, v in (('Covers', years), ('Direction', ends.get(c.get('direction'))), ('Chart date', c['chart_date']), ('Source', c['source']),
                                 ('Sender says', res['sender_says'] if first else '')):
                    if v:
                        part.append(f'- **{label}:** {clean(v)}')
                for label, sure in (('Marked numbers', True), ('Unconfirmed numbers', False)):
                    v = [x for x in c['levels'] if x.get('sure', '?' not in x['value']) == sure]
                    if v:
                        part.append(f'- **{label}:** ' + '; '.join(f'{clean(x["value"])} ({clean(x["what"])})' for x in v))
                for label, v in (('Notes on the chart', c['written_notes']), ('Indicators', c['indicators']), ('Unclear', c['uncertain']),
                                 ('Checked by arithmetic', c.get('arithmetic'))):
                    if v:
                        part.append(f'- **{label}:** ' + '; '.join(map(clean, v)))
                part.append(f'- **Image:** {name[:12]}\n')
        if part:
            months[when.strftime('%Y-%m')] += [f'## {when:%Y-%m-%d %H:%M} UTC: {clean(e["subject"]) or "(no subject)"}\n', *part]
    for m, p in months.items():
        _write(os.path.join(out, f'{m}.md'), f'# Charts received in {m}\n\n' + '\n'.join(p) + '\n')
    _write(os.path.join(out, 'charts.jsonl'), ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))
    labels = collections.Counter(r['label'] for r in done.values())
    left = len(pipeline.waiting(cfg))
    _write(os.path.join(out, 'SUMMARY.md'), '\n'.join([
        '# Charts from email\n', f'- Emails: {len(emails)}', f'- Charts read: {sum(r["result"]["is_chart"] for r in reads.values())}',
        f'- Waiting to be read: {left}', f'- Not charts: {labels["not_chart"] + labels["skipped"]}', f'- Repeats: {labels["repeat"]}',
        f'- Linked web images, not downloaded: {sum(e.get("linked_images", 0) for e in emails)}\n',
        '## By month\n', *(f'- [{m}]({m}.md)' for m in sorted(months, reverse=True)), '\n## Most common\n',
        *(f'- {clean(s) or "(unnamed)"}: {n}' for s, n in symbols.most_common(20)), '']))
    return len(rows), left
