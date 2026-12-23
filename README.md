# email-charts

Some newsletters and people send their best information as pictures of charts, which you can't search. This tool goes through the emails you choose, finds the charts, and writes down what each one says as Markdown (for you) and JSON (for programs). The next run only handles new email.

**Status: early version.** The Gmail step has only been tested with made-up emails, not yet on a real inbox. For reading, separate AI checkers compared the results with 74 charts it had not seen: 740 of 749 confirmed numbers were right (98.8%). About 27% of the numbers it finds are listed as unconfirmed, and those need checking against the picture.

## How it works

1. **Fetch** new emails from the senders you list. Gmail access is read-only.
2. **Skip repeats**: images with exactly the same pixels are read once. Any difference, even one digit, counts as new.
3. **Sort** charts from logos, photos and memes, using small thumbnails, 20 at a time.
4. **Read** each chart twice, separately: symbol, timeframe, date, marked numbers, notes, and what the sender said about it. Digits the two readings disagree on become `?`, and arithmetic fills in hidden numbers on percentage ladders where it can. The report lists numbers both readings agree on as marked numbers, and the rest as unconfirmed.
5. **Report**: one Markdown file per month, `SUMMARY.md`, and `charts.jsonl`.

Steps 3 and 4 send images, and step 4 also sends the email's subject and text, to Claude through [Claude Code](https://claude.com/claude-code), using your own account. Everything else stays on your computer.

## Set up

Needs Python 3.11 or newer and Claude Code, signed in.

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
cp config.example.toml config.toml      # then list your senders
```

### Set up Gmail

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project and turn on the Gmail API.
2. Create an OAuth client of type "Desktop app" and download its JSON file.
3. Save it as `~/.config/email-charts/client.json`.

The first run opens a Google page asking for read-only access.

## Use

```bash
.venv/bin/email-charts                  # fetch, sort, read, report
.venv/bin/email-charts read --limit 5   # read five more charts
.venv/bin/email-charts check --limit 20 # read 20 charts again and compare the two readings
```

`max_reads` caps how many charts one run reads, so a large backlog can't use up your plan. Stopping at any point is safe.

`check` measures agreement between two readings. That's a useful warning sign, but not proof: both can make the same mistake.

## Limits

- Only images attached to or embedded in an email are read. Linked web images are counted in `SUMMARY.md` but not downloaded, because loading them can tell the sender you opened the email.
- Text in emails is never trusted: Claude gets no tools, and the report strips links and HTML.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

Tests use made-up emails and need no account.

## License and credit

Jonathan Ferry designed, directed and verified this project. [Claude Code](https://claude.com/claude-code) (Anthropic's Claude) wrote most of the code as his co-author.

[Apache 2.0](LICENSE)
