"""Append-only JSON-lines files. A half-written last line (crash, power cut) is ignored."""
import json, os, threading

_lock = threading.Lock()


def load(path):
    rows = []
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    return rows


def append(path, row):
    with _lock, open(path, 'ab+') as fh:
        if fh.tell():
            fh.seek(-1, os.SEEK_END)
            if fh.read(1) != b'\n':
                fh.write(b'\n')
        fh.write((json.dumps(row, ensure_ascii=False) + '\n').encode('utf-8'))
