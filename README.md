# email-charts

[![tests](https://github.com/JonathanFerry/email-charts-to-structured-data/actions/workflows/tests.yml/badge.svg)](https://github.com/JonathanFerry/email-charts-to-structured-data/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.11%20to%203.14-blue)](.github/workflows/tests.yml)
[![license](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

Some newsletters and people send their best information as pictures of charts, which you can't search. This command-line tool goes through the emails you choose, finds the charts, and writes down what each one says as Markdown (for you) and JSON (for programs).

AI misreads numbers, and a wrong number looks just like a right one. So most of this project is about knowing which numbers to trust: two models read each chart separately, a set of rules compares them, and every number carries a status and the evidence behind it.

```mermaid
flowchart LR
    G[Gmail<br>read-only] --> F[Fetch new emails] --> S[Sort charts from<br>other pictures]
    S --> A[Model 1 reads] --> M[Compare by chart,<br>label and number]
    S --> B[Model 2 reads] --> M
    M --> L[Arithmetic check] --> X[Second look among<br>altered copies] --> R[Markdown and JSON<br>with evidence]
```

Jonathan Ferry designed, directed and verified this project. [Claude Code](https://claude.com/claude-code) (Anthropic's Claude) wrote most of the code as co-author.

## Try it offline

No Gmail, Claude account or network needed:

```bash
git clone https://github.com/JonathanFerry/email-charts-to-structured-data.git && cd email-charts-to-structured-data
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
python examples/demo.py
```

The demo runs the real pipeline on made-up emails, with scripted stand-ins for Gmail and Claude. It shows how the software behaves, not how accurately Claude reads. Part of its [output](docs/demo.txt):

```text
--- 3. How sure each number is, and why
@@DEMO3@@

--- 4. The evidence behind one second look: altered copies that had to be rejected
@@DEMO4@@
```

## What it does

- **Reads only new things.** Emails, pictures and finished readings are saved as it goes. A picture sent twice is read once, and each email keeps its own entry.
- **Says how sure it is.** A number is confirmed if both models agree on it (`corroborated`) or if both find it in a second look (`second_look`). Otherwise it is worked out by arithmetic (`inferred`), contradicted (`disputed`), seen once or hard to read (`unconfirmed`), or not compared (`observed`). [Details](docs/output.md#how-sure-a-number-is)
- **Compares facts, not just digits.** The same number on another chart, or on another kind of label, doesn't count as agreement.
- **Tests its own second look.** Both models must pick the real number out from copies with one digit changed.
- **Can be traced.** Each number links to the email, the picture's checksum, both original readings, the exact models and the settings.
- **Survives trouble.** Stopping, crashes, usage limits and bad answers lose at most the requests under way. Damaged files are reported, never skipped silently.
- **Asks first.** Nothing goes to Claude until you allow it, and `email-charts plan` shows what would be sent.

## How accurate is it?

The target, set before the first test, is that 97.5% of confirmed numbers are right. Four versions were tested, each on charts it had not seen:

| Test | New charts | What was graded | Result |
|---|---|---|---|
| 1. One reading | 40 | every number and fact | 776 of 890 (87.2%): failed |
| 2. Two readings | 74 | confirmed numbers | 740 of 749 (98.8%): passed |
| 3. Second look added | 48 | confirmed numbers | 558 of 580 (96.2%): **failed** |
| 4. Small pictures enlarged | 52 | confirmed numbers | 196 of 197 (99.5%): passed |

In test 4, 52 of 249 numbers (21%) were left unconfirmed, and 242 of 256 facts such as symbols and dates (94.5%) were right.

**These results are for version 0.1.** Version 0.2 has stricter rules for what counts as confirmed, and they have not yet been tested with new live readings. Don't compare the rows with each other either: the sets differ in difficulty, and row 1 counts something else. The graders were AI too, checked against the pictures, and the charts are private, so nobody else can repeat these four tests.

What could be measured without new readings:

@@MEASURED@@

[How this was tested, with all numbers](docs/validation.md)

## Use it on your own email

You need Claude Code, signed in, and a free Google project of your own ([setup](docs/setup.md), about 10 minutes).

```bash
cp config.example.toml config.toml      # list your senders
email-charts fetch                      # stays on your computer
email-charts plan                       # what would be sent to Claude?
email-charts                            # after setting send_to_claude = true
```

`max_reads` caps how many pictures one run reads, so a backlog can't use up your plan. [Commands, settings, exit codes and recovery](docs/usage.md)

A result looks like this (from the demo):

```markdown
@@DEMO8@@
```

## Privacy and limits

- Gmail access is read-only. The pictures, and unless you turn it off the email's subject and text, go to Claude under your own account. Everything else stays on your computer. [Details](docs/security.md)
- Text and pictures in emails are treated as hostile: Claude gets no tools, and that is checked before every run.
- Confirmed means that two AI models agree under strict rules. Both can still be wrong in the same way, most likely on small or blurry pictures.
- Only pictures attached to or embedded in an email are read. Linked web pictures are counted, not loaded.
- It is a personal research tool, not validated for regulated use, and not financial advice.

## Tests

@@TESTS@@ They need no account and no network. CI runs them on Linux (Python 3.11 to 3.14), macOS and Windows, along with lint, type, package, dependency and private-data checks. [Testing strategy and defects found](docs/testing.md)

## More

[Architecture and design decisions](docs/architecture.md) · [Output format](docs/output.md) · [Validation](docs/validation.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [How to cite](CITATION.cff)

[Apache 2.0](LICENSE). Please keep the [NOTICE](NOTICE) if you pass it on.
