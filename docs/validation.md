# Validation

Three kinds of evidence, which answer different questions:

| Evidence | Question | Status |
|---|---|---|
| Live tests on private charts | how often is a confirmed number right? | done for 0.1, not yet for 0.2 |
| The same saved readings under old and new rules | do the new rules let fewer wrong numbers through? | done |
| Drawn charts with known answers | do the rules handle each kind of mistake? | simulated readers done; live readings not run |

Software tests with stand-ins show that the program does what it should. They say nothing about how well Claude reads.

## 1. Live tests of version 0.1

The target of 97.5% was fixed first. Each version read charts that it had not seen and that were not used to build it. Separate AI graders listed the marked numbers they could see before opening the tool's answer, then graded every entry against the picture. The person directing the project reviewed the method and results, not every number.

| Test | Charts | Graded | Right | 95% interval |
|---|---|---|---|---|
| 1. One reading | 40 | numbers and facts, right or flagged as unclear | 776 of 890 (87.2%) | 84.8 to 89.2% |
| 2. Two readings | 74 | confirmed numbers | 740 of 749 (98.8%) | 97.7 to 99.4% |
| 3. Second look | 48 | confirmed numbers | 558 of 580 (96.2%) | 94.3 to 97.5% |
| 4. Enlarged small pictures | 52 | confirmed numbers | 196 of 197 (99.5%) | 97.2 to 99.9% |

Test 4 also: facts such as symbol, dates and what is plotted, 242 of 256 (94.5%), below the target. Unconfirmed, 52 of 249 numbers (21%): 27 were right, 16 right but with unclear digits, 9 wrong. All 43 numbers that the second look confirmed were right.

**Why the rows can't be compared.** Row 1 mixes numbers with facts and counts flagged doubts as right; the others count confirmed numbers only. The sets were drawn separately and differ in difficulty: test 3 had more small, blurry pictures, which gave 21 of its 22 errors. On test 3's charts, version 2's method would have scored 96.8%, so its earlier pass was partly luck. Test 4 had fewer numbers and only one picture too unclear to use.

**Limits.** AI graders may share blind spots with the AI readers. Several numbers come from one picture, so the real uncertainty is wider than the intervals (Wilson, which assumes independent numbers). The charts are private, so others can't repeat this.

## 2. Old and new rules on the same saved readings

The original answers of both models from earlier tests were saved. Version 0.1 and 0.2 were run on the same ones and scored against the same gradings. No new AI calls. Only pictures with graded numbers are included (34 of the 52 in test 4: the others show none): 95 pictures, 1723 graded numbers.

| Pictures from | Pictures | Graded numbers | 0.1: confirmed and right | 0.2: confirmed and right | 0.1: share confirmed right | 0.2: share confirmed right |
|---|---|---|---|---|---|---|
| Test 2 sample | 27 | 745 | 534 of 542 (98.5%) | 455 of 460 (98.9%) | 71.7% | 61.1% |
| Test 3 set | 34 | 729 | 488 of 504 (96.8%) | 421 of 428 (98.4%) | 66.9% | 57.8% |
| Test 4 set | 34 | 249 | 173 of 175 (98.9%) | 127 of 128 (99.2%) | 69.5% | 51.0% |
| **All** | **95** | **1723** | **1195 of 1221 (97.9%)** | **1003 of 1016 (98.7%)** | **69.4%** | **58.2%** |

Wrong confirmations fell from 26 to 13. The price is that fewer numbers are confirmed: 69.4% of all graded numbers before, 58.2% now, not counting the second look. The rest are still listed, marked as unconfirmed or disputed.

For test 4, 0.1 confirms 175 here but confirmed 154 at this step during the test (197 less 43 by the second look). The readings are the same: 0.1's rules were loosened between that test and its release.

Read this with care. It covers the first comparison and the arithmetic, not the second look, which would need new calls. It is not a blind test: these charts had been seen, and while the wording rules were being written (which names mean the same timeframe, index or label), the number of refused matches in these sets was looked at. A number counts as right if it is in the picture, whatever chart it was put on, because the gradings don't record more.

## 3. Drawn charts

`benchmark/charts.py` draws pictures from instructions, so every label's true value, chart and kind is known without anyone reading it. There are 14 categories: plain, two panels, the same number on two panels, a ladder, two overlapping ladders, negative numbers, a cursor readout, small, wide, blurry, compressed, covered digits, a chart inside a screenshot, and pages without a chart.

- **Development set:** 84 pictures, for trying things out.
- **Holdout set:** 280 pictures. Its answers were locked with a checksum before it was first run. A test fails if they change, and nothing may be tuned on it.
- **This is the second holdout set.** A reviewer ran the first one before the rules were final, and what they found there (including a mistake in the simulator, below) led to changes. It was then no longer blind, so it was replaced.

**Scoring.** A confirmed number is right only with the right digits, on the right chart, as a kind of label it can be; each true label counts once. Everything listed is in a denominator, and so is every label that was missed. Confirming less therefore shows up at once as fewer labels confirmed, and leaving facts blank as fewer true facts given. If a symbol is wrong, all facts of that chart count as wrong.

### Simulated readers

`benchmark/simulate.py` makes two readings from the truth with made-up mistakes: misread digits, missed labels, numbers put on the wrong chart, the wrong kind of label, charts that aren't there, and mistakes both readers share. The rates were chosen by hand and are pessimistic. **This measures the rules, not Claude.**

Holdout set. It was run once on rules that were meant to be final. A last review, which had not seen the results, then found mistakes in the code; after fixing them it was run again, with exactly the same numbers:

| Measure (95% interval) | 0.1 | 0.2 |
|---|---|---|
| Confirmed numbers right | 1292 of 1405 (92.0%; 90.4 to 93.3%) | 1127 of 1143 (98.6%; 97.7 to 99.1%) |
| Wrong confirmations, of all listed numbers | 113 of 1549 (7.3%; 6.1 to 8.7%) | 16 of 1574 (1.0%; 0.6 to 1.6%) |
| True labels confirmed right | 1292 of 1555 (83.1%; 81.1 to 84.9%) | 1127 of 1555 (72.5%; 70.2 to 74.6%) |
| True labels listed right, any status | 1316 of 1555 (84.6%; 82.8 to 86.3%) | 1318 of 1555 (84.8%; 82.9 to 86.5%) |
| Listed but not confirmed | 144 of 1549 (9.3%; 7.9 to 10.8%) | 431 of 1574 (27.4%; 25.2 to 29.6%) |
| Worked-out numbers right | none | 35 of 37 (94.6%; 82.3 to 98.5%) |
| Facts given that are right | 1660 of 1754 (94.6%; 93.5 to 95.6%) | 1654 of 1754 (94.3%; 93.1 to 95.3%) |
| True facts given right | 1660 of 1800 (92.2%; 90.9 to 93.4%) | 1654 of 1800 (91.9%; 90.5 to 93.1%) |
| Facts left blank | 46 of 1800 (2.6%; 1.9 to 3.4%) | 58 of 1812 (3.2%; 2.5 to 4.1%) |
| Charts found that are charts | 260 of 260 (100.0%; 98.5 to 100.0%) | 260 of 260 (100.0%; 98.5 to 100.0%) |
| Charts found, of all | 260 of 260 (100.0%; 98.5 to 100.0%) | 260 of 260 (100.0%; 98.5 to 100.0%) |

| Kind of picture | 0.1: confirmed and right | 0.2: confirmed and right | 0.1: labels confirmed | 0.2: labels confirmed |
|---|---|---|---|---|
| plain | 71 of 84 | 64 of 65 | 71 of 89 | 64 of 89 |
| two panels | 143 of 154 | 124 of 129 | 143 of 162 | 124 of 162 |
| same number twice | 134 of 143 | 125 of 125 | 134 of 153 | 125 of 153 |
| ladder | 135 of 139 | 119 of 119 | 135 of 140 | 119 of 140 |
| two ladders | 237 of 258 | 216 of 216 | 237 of 280 | 216 of 280 |
| signs | 93 of 96 | 77 of 77 | 93 of 100 | 77 of 100 |
| cursor readout | 75 of 89 | 63 of 69 | 75 of 97 | 63 of 97 |
| small | 51 of 56 | 50 of 51 | 51 of 78 | 50 of 78 |
| wide | 76 of 80 | 65 of 66 | 76 of 85 | 65 of 85 |
| blurry | 45 of 52 | 41 of 41 | 45 of 79 | 41 of 79 |
| compressed | 52 of 54 | 45 of 46 | 52 of 75 | 45 of 75 |
| covered digits | 111 of 126 | 78 of 78 | 111 of 140 | 78 of 140 |
| screenshot | 69 of 74 | 60 of 61 | 69 of 77 | 60 of 77 |

Of the 16 confirmations that are still wrong, 14 are numbers that are in the picture but on another chart or kind of label, and 2 are numbers that are not in it. The simulator was written with 0.1's known weak spots in mind, so it favours 0.2; the size of the improvement on real charts is unknown.

The first version of the simulator had a mistake: it made both readers see a chart in every page without one, which lowered the scores of both versions. That was fixed before this run.

```bash
python -m benchmark.run                                      # development set
python -m benchmark.run --split holdout --compare bdb8981    # this table
```

### Live readings: not run

`python -m benchmark.run --split holdout --live` sends the drawn pictures through the real pipeline (sorting, two readings, second look) and grades them automatically. It needs `--yes-use-my-claude-account`, because it uses 560 to 1,120 requests, plus about 14 for sorting and any retries. A folder with answers from other pictures, models or code is refused. Answers are saved as they come, so it can be stopped and continued, and it gives no score until every picture is done. **It has not been run, so there are no live results for version 0.2.** When it is, drawn charts will still be cleaner than real ones: expect a better score than on real email.
