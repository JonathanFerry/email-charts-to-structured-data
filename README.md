# email-charts

Some newsletters and people send their best information as pictures of charts, which you can't search. This tool goes through the emails you choose, finds the charts, and writes down what each one says as Markdown (for you) and JSON (for programs). The next run only handles new email.

**Status: early version.** It has run on one real Gmail inbox: a second run fetched only the new emails, and none of the 17 images it set aside was a chart. For reading, 196 of 197 confirmed numbers were right (99.5%) on 52 charts it had not seen; an earlier version scored 96.2% on a harder set. About 21% of the numbers it finds are listed as unconfirmed, and those need checking against the picture. See [how accuracy was tested](#how-accuracy-was-tested).

## How it works

1. **Fetch** new emails from the senders you list. Gmail access is read-only.
2. **Skip repeats**: images with exactly the same pixels are read once. Any difference, even one digit, counts as new.
3. **Sort** charts from logos, photos and memes, using small thumbnails, 20 at a time.
4. **Read** each chart twice, separately: symbol, timeframe, date, marked numbers, notes, and what the sender said about it. Digits the two readings disagree on become `?`, and arithmetic fills in hidden numbers on percentage ladders where it can. Numbers only one reading listed get a second look: both models see each one mixed with altered copies, and it counts only if both pick the real one and reject the fakes. The report lists the numbers that pass as marked numbers, and the rest as unconfirmed. If the two readings clash on a third or more of a picture's numbers, none is confirmed.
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

Each version read charts it had not seen. Separate AI checkers then listed the marked numbers they could see before opening the tool's answer, and graded every number and fact against the picture. The target was 97.5%.

| Version | New charts | What was graded | Result |
|---|---|---|---|
| 1. One reading | 40 | every number and fact, right or flagged as unclear | 776 of 890 (87.2%): **failed** |
| 2. Two readings | 74 | confirmed numbers | 740 of 749 (98.8%): passed |
| 3. Second look added | 48 | confirmed numbers | 558 of 580 (96.2%): **failed** |
| 4. Small pictures enlarged, unclear ones set aside | 52 | confirmed numbers | 196 of 197 (99.5%): **passed** |

What the failures taught:

- **Version 1** made mistakes with nothing to show which numbers to doubt. So each chart is now read by two models, and a number is confirmed only when they agree, both pick it out on a second look, or arithmetic proves it.
- **Version 3** failed mostly on small, blurry pictures: 21 of its 22 errors. Version 2's method would have failed on the same charts too (96.8%), so its earlier pass was partly luck. Small pictures are now enlarged, and nothing is confirmed on a picture where the two readings clash too often.

In the last test:

- **Second look:** all 43 numbers it confirmed were right.
- **Unconfirmed numbers:** 52 of 249 (21%), against 27% in version 2. Of these, 27 were right, 16 were right but had unclear digits, and 9 were wrong.
- **Descriptions** (symbol, dates, what is plotted): 242 of 256 right (94.5%), below the target. Most errors were a first or last year, or a date, off by a little.

Reasons for caution: the sets differ in difficulty, and the last one had fewer numbers and only one picture too unclear to use. Expect lower accuracy on blurry pictures. The checkers were AI too, so they may share some blind spots with the readers. The test charts came from private email, so they aren't included here.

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
