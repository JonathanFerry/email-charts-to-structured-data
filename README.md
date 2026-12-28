# email-charts-to-structured-data

[![tests](https://github.com/JonathanFerry/email-charts-to-structured-data/actions/workflows/tests.yml/badge.svg)](https://github.com/JonathanFerry/email-charts-to-structured-data/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.11%20to%203.14-blue)](.github/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/JonathanFerry/email-charts-to-structured-data)](https://github.com/JonathanFerry/email-charts-to-structured-data/releases/latest)
[![license](https://img.shields.io/github/license/JonathanFerry/email-charts-to-structured-data)](LICENSE)

Some newsletters and people send their best information as pictures of charts, which you can't search. This command-line tool goes through the emails you choose, finds the charts, and writes down what each one says as Markdown (for you) and JSON (for programs).

AI misreads numbers, and a wrong number looks just like a right one. So most of this project is about knowing which numbers to trust: two models read each chart separately, a set of rules compares them, and every number carries a status and the evidence behind it.

## At a glance

Results of the [latest external test](docs/external-validation-3.md), on 65 new charts from three publishers, with the code after release 0.2.2:

- **All 685 confirmed numbers were right.** That doesn't mean there are never wrong ones: earlier tests found some.
- **91.1% of the printed numbers were confirmed** (685 of 752; target 75%). Release 0.2.2 confirmed 60.4% of the same numbers, and 3 wrong ones.
- **99.6% of the printed numbers were listed correctly**, confirmed or not (749 of 752).
- **The answers were not made by AI.** They come from the publishers' own documents and data, among them two US health agencies, NCHS and AHRQ.
- **Two models agreeing is no proof.** Both can make the same mistake, and on charts with raised footnotes they did in earlier tests. [All results and limits](#how-accurate-is-it)

The software itself has 470 tests, which cover 99% of the code, branches included.

```mermaid
flowchart LR
    G[Gmail<br>read-only] --> F[Fetch new emails] --> S[Sort charts from<br>other pictures]
    S --> A[Model 1 reads] --> M[Compare by chart,<br>label and number]
    S --> B[Model 2 reads] --> M
    M --> L[Arithmetic check] --> N[Raised footnotes,<br>checked in the pixels] --> X[Second look among<br>altered copies] --> R[Markdown and JSON<br>with evidence]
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
0.00% (480.00)    corroborated  two models read the same
23.60% (432.80)   corroborated  two models read the same
38.20% (403.60)   corroborated  two models read the same
50.00% (380.00)   corroborated  two models read the same
100.00% (280.00)  corroborated  two models read the same
61.80% (356.40)   inferred      worked out from the other levels
455.10            disputed      the readings call it different things
311.75            second_look   both models picked it out from altered copies

--- 4. The evidence behind one second look: altered copies that had to be rejected
opus    371.75  altered  no
opus    311.76  altered  no
opus    311.75  real     yes
sonnet  311.75  real     yes
sonnet  311.76  altered  no
sonnet  371.75  altered  no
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

The target, set before the first test, is that 97.5% of confirmed numbers are right.

### Real published charts

**The program was tested three times on real published charts it had not seen. The first two times it met six of seven criteria and missed the same one: too few numbers confirmed. After a change it met all seven.** The answers come from the publishers' own documents and data, not from an AI. The charts, the scoring and the criteria were locked first.

In the [third test](docs/external-validation-3.md), release 0.2.2 and the changed version read the same 65 charts:

| Same new charts | Needed | 0.2.2 | After the change | Difference |
|---|---|---|---|---|
| Confirmed numbers right (precision) | 97.5% | 454 of 457 (99.3%) | **685 of 685** | +0.7 points (0.0 to 2.3): could be chance |
| Printed numbers confirmed (recall) | 75% | 454 of 752 (60.4%): **missed** | **685 of 752 (91.1%; 83.5 to 97.0%)** | **+30.7 points (12.6 to 48.3)** |
| Printed numbers listed right, confirmed or not | 90% | 728 of 752 (96.8%) | 749 of 752 (99.6%) | +2.8 points (0.0 to 6.8): could be chance |

The two tests before:

| Real published charts | Needed | [Second set](docs/external-validation-2.md), with the fixes after 0.2.1 | [First set](docs/external-validation.md), 0.2.1 |
|---|---|---|---|
| Publishers | | NCHS, AHRQ, Our World in Data | NCHS |
| Confirmed numbers right (precision) | 97.5% | **418 of 424 (98.6%; 94.9 to 100.0%)** | 281 of 283 (99.3%; 97.6 to 100.0%) |
| Printed numbers confirmed (recall) | 75% | **418 of 617 (67.8%; 51.3 to 82.5%): missed** | 281 of 446 (63.0%; 43.8 to 80.8%): **missed** |
| Printed numbers listed right, confirmed or not | 90% | 596 of 617 (96.6%; 92.0 to 100.0%) | 446 of 446 (100%) |

In brackets: 95% intervals by picture. In the second set, the one for confirmed numbers goes down to 94.9%, so the true share may be below the target. Don't compare the columns: the charts differ. NCHS and AHRQ are the US National Center for Health Statistics and the Agency for Healthcare Research and Quality.

- **Still check confirmed numbers on charts with raised footnotes.** On those, 6 of 29 were wrong in the second test, such as 161.4 for ¹61.4. In the third, 0.2.2 had 3 of 116 wrong and the changed version none of 128. That is 12 pictures, too few to call it solved.
- **The gain comes from copying the printed title and writing raised digits as such.** The new check in the pixels corrected nothing in the third test and held back 21 right numbers.
- The third test has the same publishers as the second, so it says little about charts in another style.
- The second run was interrupted by a crash, fixed in 0.2.2. The picture that caused it counts as a failure.
- These charts are clean, so this says little about small or blurry ones.

### Drawn charts

**Claude reading 300 new drawn pictures, 280 of them with charts:** all 1655 confirmed numbers were right (95% interval: 99.8 to 100.0%), and they cover 96.7% of the 1712 labels. All eight criteria, fixed beforehand, were met. These charts are clean, so expect worse on real email. The rules of 0.1 do nearly as well on them (1702 of 1704 right). [Every answer is published](benchmark/results/README.md).

### Older experiments

Version 0.1 was tested four times on private email charts, and two of the four tests failed. Version 0.2 has stricter rules for what counts as confirmed: they let fewer wrong numbers through, but also confirm fewer right ones.

<details>
<summary>All results of version 0.1, and the old and new rules compared</summary>

Four versions were tested, each on charts it had not seen:

| Test | New charts | What was graded | Result |
|---|---|---|---|
| 1. One reading | 40 | every number and fact | 776 of 890 (87.2%): failed |
| 2. Two readings | 74 | confirmed numbers | 740 of 749 (98.8%): passed |
| 3. Second look added | 48 | confirmed numbers | 558 of 580 (96.2%): **failed** |
| 4. Small pictures enlarged | 52 | confirmed numbers | 196 of 197 (99.5%): passed |

In test 4, 52 of 249 numbers (21%) were left unconfirmed, and 242 of 256 facts such as symbols and dates (94.5%) were right.

Don't compare the rows with each other: the sets differ in difficulty, and row 1 counts something else. The graders were AI too: they compared each entry with its picture, and Jonathan Ferry reviewed the method and the results, not every number. The charts are private, so nobody else can repeat these four tests.

**Old and new rules on the same readings:**

| Same readings, old and new rules | 0.1: confirmed numbers right | 0.2: confirmed numbers right | Share of all numbers confirmed right |
|---|---|---|---|
| Saved AI readings of 95 private pictures, before the second look | 1195 of 1221 (97.9%) | 988 of 1001 (98.7%) | 69.4% → 57.3% |
| Simulated readings of 300 drawn pictures (a test of the rules, not of Claude) | 1433 of 1556 (92.1%) | 1249 of 1258 (99.3%) | 83.7% → 73.0% |

On real readings the new rules let half as many wrong numbers through (13 instead of 26), but they also confirm 17% fewer right ones. Those are still listed, just not as confirmed. The gain in accuracy itself is small, this comparison was not blind, and it counts a number as right on whichever chart of the picture it was put.

</details>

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
### DEMO (Daily)

- **Shows:** Price.
- **Covers:** 2024–2026
- **Direction:** ends higher than it starts
- **Chart date:** 2026-01-05
- **Sender says:** The sender expects a pullback to the 38.2% level.
- **Confirmed numbers:** 0.00% (480.00) (ladder level); 23.60% (432.80) (ladder level); 38.20% (403.60) (ladder level); 50.00% (380.00) (ladder level); 100.00% (280.00) (ladder level); 311.75 (line)
- **Worked out by arithmetic, not read:** 61.80% (356.40) (ladder level)
- **Disputed numbers:** 455.10 (last price)
- **Unclear:** 455.10: read as last price and cursor readout
- **Arithmetic:** 61.80% (356.40) worked out from the other levels; read as 61.80% (3?6.40)
- **Chart ID:** df14609b4cc400b0-1
```

## Privacy and limits

- Gmail access is read-only. The pictures, and unless you turn it off the email's subject and text, go to Claude under your own account. Everything else stays on your computer. [Details](docs/security.md)
- Text and pictures in emails are treated as hostile: Claude is started without any tools, and its start-up report is checked for that before every run.
- If both readings take a raised footnote number for a digit in the same way, such as 161.4 for ¹61.4, and the check in the pixels misses the mark, the wrong value is confirmed.
- Confirmed means that two AI models agree under strict rules. They come from the same company and see the same picture, so both can be wrong in the same way, most likely on small or blurry pictures.
- Only pictures attached to or embedded in an email are read. Linked web pictures are counted, not loaded.
- It is a personal research tool, not validated for regulated use, and not financial advice.

## Tests

470 tests cover 99% of the code, branches included. They need no account and no network. CI runs them on Linux (Python 3.11 to 3.14), macOS and Windows, along with lint, type, package, dependency and private-data checks. [Testing strategy and defects found](docs/testing.md)

## More

[Architecture and design decisions](docs/architecture.md) · [Output format](docs/output.md) · [Validation](docs/validation.md) · External validation [1](docs/external-validation.md), [2](docs/external-validation-2.md) and [3](docs/external-validation-3.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [How to cite](CITATION.cff)

[Apache 2.0](LICENSE). Please keep the [NOTICE](NOTICE) if you pass it on.
