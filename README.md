# email-charts

Some newsletters and people send their best information as pictures of charts, which you can't search. This tool goes through the emails you choose, finds the charts, and writes down what each one says as Markdown (for you) and JSON (for programs). The next run only handles new email.

**Status: early version.** It has run on one real Gmail inbox: a second run fetched only the new emails, and none of the 17 images it set aside was a chart. For reading, 740 of 749 confirmed numbers were right (98.8%) on 74 charts it had not seen. About 27% of the numbers it finds are listed as unconfirmed, and those need checking against the picture. See [how accuracy was tested](#how-accuracy-was-tested).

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

The first run opens a Google page asking for read-only access. While your Google project is in testing mode, Google ends that access after 7 days, and the next run opens the page again.

## Use

```bash
.venv/bin/email-charts                  # fetch, sort, read, report
.venv/bin/email-charts read --limit 5   # read five more charts
.venv/bin/email-charts check --limit 20 # read 20 charts again and compare the two readings
```

`max_reads` caps how many charts one run reads, so a large backlog can't use up your plan. Stopping at any point is safe.

`check` measures agreement between two readings. That's a useful warning sign, but not proof: both can make the same mistake.

## How accuracy was tested

A set of charts was read by the tool, then graded by separate AI checkers. They listed the marked numbers they could see before opening the tool's answer, then graded every number and fact against the picture. The target was 97.5%.

| Test | Charts | What was graded | Result |
|---|---|---|---|
| First version, one reading | 40 | every number and fact, right or flagged as unclear | 776 of 890 (87.2%): **failed** |
| Two readings, fresh charts | 74 | numbers marked as confirmed | 740 of 749 (98.8%): **passed** |

The first test led to the main design change: read each chart twice with different models, and call a number confirmed only when both agree or arithmetic proves it. The two rows count different things, so they aren't a like-for-like comparison.

In the second test:

- **Unconfirmed numbers:** 282 of 1,031 (27%). Of these, 156 were right, 83 were right but had unclear digits, and 43 were wrong. Keeping them out of the confirmed list is what makes that list reliable.
- **Missed numbers:** 10 clearly legible numbers were not recorded at all.
- **Descriptions** (symbol, dates, what is plotted): 312 of 329 right (94.8%), below the target.

The test charts came from private email, so they aren't included here. The checkers were AI too, so they may share some blind spots with the readers.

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
