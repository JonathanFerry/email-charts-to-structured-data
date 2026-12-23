import argparse, os, sys
from . import config, fetch, pipeline, reader, report


def main(argv=None):
    ap = argparse.ArgumentParser(prog='email-charts', description=__doc__ or 'Find the charts in your email and write down what they say.')
    ap.add_argument('command', choices=['run', 'fetch', 'sort', 'read', 'check', 'report'], nargs='?', default='run',
                    help='run = fetch, sort, read and report (default); check = read a random sample again and compare')
    ap.add_argument('--config', default='config.toml')
    ap.add_argument('--limit', type=int, help='most emails to fetch, charts to read, or charts to check')
    a = ap.parse_args(argv)
    if a.limit is not None and a.limit < 1:
        ap.error('--limit must be 1 or more')
    try:
        cfg = config.load(a.config)
    except config.ConfigError as e:
        print('Config problem:', e, file=sys.stderr)
        return 2
    os.makedirs(cfg.workspace, mode=0o700, exist_ok=True)       # holds your emails, so closed to other accounts
    os.makedirs(cfg.path('images'), exist_ok=True)
    bad = 0
    try:
        if a.command in ('run', 'fetch'):
            n, f = fetch.run(fetch.service(), cfg, a.limit if a.command == 'fetch' else None)
            bad += f
            print(f'Emails: {n} new, {f} failed')
        if a.command in ('run', 'sort'):
            f = pipeline.sort(cfg)
            bad += f
            print(f'Sorting: done, {f} sheets of up to {pipeline.SHEET} images failed' if f else 'Sorting: done')
        if a.command in ('run', 'read'):
            n, f = pipeline.read(cfg, a.limit)
            bad += f
            print(f'Charts: {n} read, {f} failed')
        if a.command == 'check':
            n, same, total = pipeline.check(cfg, a.limit or 10)
            print(f'Check: {n} charts read twice; {same} of {total} facts agree'
                  + (f' ({100 * same / total:.1f}%)' if total else '') + '. Details: checks.jsonl')
    except (reader.SignInError, FileNotFoundError) as e:
        print('Stopped, setup needed:', e, file=sys.stderr)
        return 3
    except reader.LimitError as e:
        print('Stopped, usage limit reached; run again later:', e, file=sys.stderr)
        return 4
    finally:
        n, left = report.build(cfg)
        print(f'Results: {n} chart entries, {left} images still to read. See {cfg.path("results", "SUMMARY.md")}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
