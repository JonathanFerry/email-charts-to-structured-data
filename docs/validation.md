# Validation

Four kinds of evidence, which answer different questions:

| Evidence | Question | Status |
|---|---|---|
| Live tests on private charts | how often is a confirmed number right? | done for 0.1 |
| The same saved private readings under old and new rules | do the new rules let fewer wrong numbers through? | done |
| Drawn charts, simulated readers | do the rules handle each kind of mistake? | done |
| Drawn charts, live readings | how well does Claude read clean charts with known answers? | done once in full, on an earlier state of 0.2; [the final test is not run yet](#final-live-test-not-run-yet) |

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
| Test 2 sample | 27 | 745 | 534 of 542 (98.5%) | 450 of 455 (98.9%) | 71.7% | 60.4% |
| Test 3 set | 34 | 729 | 488 of 504 (96.8%) | 415 of 422 (98.3%) | 66.9% | 56.9% |
| Test 4 set | 34 | 249 | 173 of 175 (98.9%) | 123 of 124 (99.2%) | 69.5% | 49.4% |
| **All** | **95** | **1723** | **1195 of 1221 (97.9%)** | **988 of 1001 (98.7%)** | **69.4%** | **57.3%** |

Wrong confirmations fell from 26 to 13. The price is that fewer numbers are confirmed: 69.4% of all graded numbers before, 57.3% now, not counting the second look. The rest are still listed, marked as unconfirmed or disputed.

For test 4, 0.1 confirms 175 here but confirmed 154 at this step during the test (197 less 43 by the second look). The readings are the same: 0.1's rules were loosened between that test and its release.

Read this with care. It covers the first comparison and the arithmetic, not the second look, which would need new calls. It is not a blind test: these charts had been seen, and while the wording rules were being written (which names mean the same timeframe, index or label), the number of refused matches in these sets was looked at. The same happened after the second audit: rules that turned out to refuse many right matches here were loosened again. A number counts as right if it is in the picture, whatever chart it was put on, because the gradings don't record more.

## 3. Drawn charts

`benchmark/charts.py` draws pictures from instructions, so every label's true value, chart and kind is known without anyone reading it. There are 15 categories: plain, two panels, the same number on two panels, the same symbol on two panels, a ladder, two overlapping ladders, negative numbers, a cursor readout, small, wide, blurry, compressed, covered digits, a chart inside a screenshot, and pages without a chart.

- **Development set:** 90 pictures, for trying things out.
- **Holdout set:** 300 pictures. Its answers were locked with a checksum before it was first run. A test fails if they change, and nothing may be tuned on it.
- **This is the third holdout set.** The first was run by a reviewer before the rules were final. The second was used for the live test below, and its results led to changes. Neither was blind any more, so each was replaced.

**Scoring.** A confirmed number is right only with the right digits, on the right chart, as a kind of label it can be. Each true label, panel and fact counts once, so a copy can't earn credit twice. Everything listed is in a denominator, and so is every label, panel and fact that was missed. Confirming less therefore shows up at once as fewer labels confirmed. Three things are counted separately: pictures (is there a chart?), panels (was each chart found?) and sorting (did the first step pass the picture on?).

Sorting has four outcomes. *Passed on*: labelled a chart, or unsure. *Left out*: labelled not a chart, or too small or too large to be one; for a true chart that is a miss. *Not usable*: the file is missing, damaged or of an unsupported format; nothing was decided, so it earns no credit. *Repeat*: it shares the outcome of the picture it repeats. Every picture stays in the denominator, whatever happened to it.

### Simulated readers

`benchmark/simulate.py` makes two readings from the truth with made-up mistakes: misread digits, missed labels, numbers put on the wrong chart, the wrong kind of label, charts that aren't there, and mistakes both readers share. The rates were chosen by hand and are pessimistic: live readings on the second set were far better. **This measures the rules, not Claude.**

Third holdout set, run once, after the last change to the rules:

| Measure (95% interval) | 0.1 | 0.2 |
|---|---|---|
| Confirmed numbers right | 1433 of 1556 (92.1%; 90.6 to 93.3%) | 1249 of 1258 (99.3%; 98.7 to 99.6%) |
| Confirmed numbers that are somewhere in the picture | 1548 of 1556 (99.5%; 99.0 to 99.7%) | 1256 of 1258 (99.8%; 99.4 to 100.0%) |
| Wrong confirmations, of all listed numbers | 123 of 1701 (7.2%; 6.1 to 8.6%) | 9 of 1747 (0.5%; 0.3 to 1.0%) |
| True labels confirmed right | 1433 of 1712 (83.7%; 81.9 to 85.4%) | 1249 of 1712 (73.0%; 70.8 to 75.0%) |
| True labels listed right, any status | 1446 of 1712 (84.5%; 82.7 to 86.1%) | 1457 of 1712 (85.1%; 83.3 to 86.7%) |
| Listed but not confirmed | 145 of 1701 (8.5%; 7.3 to 10.0%) | 489 of 1747 (28.0%; 25.9 to 30.1%) |
| Worked-out numbers right | none | 41 of 43 (95.3%; 84.5 to 98.7%) |
| Facts given that are right | 1894 of 1992 (95.1%; 94.0 to 96.0%) | 1891 of 1993 (94.9%; 93.8 to 95.8%) |
| True facts given right | 1894 of 2040 (92.8%; 91.6 to 93.9%) | 1891 of 2040 (92.7%; 91.5 to 93.8%) |
| Facts left blank | 48 of 2040 (2.4%; 1.8 to 3.1%) | 77 of 2070 (3.7%; 3.0 to 4.6%) |
| Panels found | 326 of 340 (95.9%; 93.2 to 97.5%) | 328 of 340 (96.5%; 93.9 to 98.0%) |
| Charts listed that are a real panel | 326 of 340 (95.9%; 93.2 to 97.5%) | 328 of 345 (95.1%; 92.2 to 96.9%) |
| Pictures said to have a chart that do | 280 of 280 (100.0%; 98.7 to 100.0%) | 280 of 280 (100.0%; 98.7 to 100.0%) |
| Pictures with a chart that were noticed | 280 of 280 (100.0%; 98.7 to 100.0%) | 280 of 280 (100.0%; 98.7 to 100.0%) |

| Kind of picture | 0.1: confirmed and right | 0.2: confirmed and right | 0.1: labels confirmed | 0.2: labels confirmed |
|---|---|---|---|---|
| plain | 69 of 78 | 61 of 62 | 69 of 84 | 61 of 84 |
| two panels | 132 of 142 | 116 of 119 | 132 of 150 | 116 of 150 |
| same number twice | 141 of 151 | 135 of 135 | 141 of 168 | 135 of 168 |
| same symbol twice | 131 of 146 | 105 of 105 | 131 of 152 | 105 of 152 |
| ladder | 129 of 137 | 114 of 114 | 129 of 140 | 114 of 140 |
| two ladders | 257 of 280 | 234 of 234 | 257 of 280 | 234 of 280 |
| signs | 93 of 96 | 77 of 77 | 93 of 100 | 77 of 100 |
| cursor readout | 73 of 85 | 64 of 68 | 73 of 95 | 64 of 95 |
| small | 49 of 53 | 48 of 48 | 49 of 79 | 48 of 79 |
| wide | 74 of 77 | 65 of 65 | 74 of 83 | 65 of 83 |
| blurry | 46 of 51 | 42 of 43 | 46 of 78 | 42 of 78 |
| compressed | 57 of 60 | 47 of 47 | 57 of 83 | 47 of 83 |
| covered digits | 113 of 124 | 80 of 80 | 113 of 140 | 80 of 140 |
| screenshot | 69 of 76 | 61 of 61 | 69 of 80 | 61 of 80 |

Of the 9 confirmations that are still wrong, 7 are numbers that are in the picture but on another chart or kind of label, and 2 are numbers that are not in it. The simulator was written with 0.1's known weak spots in mind, so it favours 0.2.

**What this doesn't show.** The code from before the second audit (`860d0cd`) and from before the third (`3abe249`) gives exactly the same numbers here, because the simulated readers don't make the kinds of mistakes those audits were about: one model under two names, near-identical names, "2-day" for "2-year". Those fixes are covered by [tests](testing.md#defects-found-by-the-third-audit), not by this table.

All numbers of this run, with the commit and checksums: [`benchmark/results/simulated-holdout.json`](../benchmark/results/simulated-holdout.json).

```bash
python -m benchmark.run                                      # development set
python -m benchmark.run --split holdout --compare bdb8981    # this table
```

### Live readings, 2026-12-23

The 280 pictures of the second holdout set went through the real pipeline once (sorting, two readings, second look), with Claude Opus 5 and Claude Sonnet 5: 522 requests for reading and 14 for sorting. No model had read these pictures before. The program was version 0.2 before the second audit, apart from two repairs to the benchmark itself.

| Measure (95% interval) | As it ran |
|---|---|
| Confirmed numbers right | 1459 of 1459 (100.0%; 99.7 to 100.0%) |
| True labels confirmed right | 1459 of 1555 (93.8%; 92.5 to 94.9%) |
| True labels listed right, any status | 1528 of 1555 (98.3%; 97.5 to 98.8%) |
| Worked-out numbers right | 14 of 14 (100.0%; 78.5 to 100.0%) |
| Facts given that are right | 1788 of 1799 (99.4%; 98.9 to 99.7%) |
| Panels found | 300 of 300 (100.0%; 98.7 to 100.0%) |
| Sorting: charts passed on; other pictures left out | 260 of 260; 20 of 20 |

Nearly all labels that weren't confirmed have covered digits: 45 of 140 were confirmed there, against 1414 of 1415 elsewhere.

**How to read this.**
- **The charts are drawn, clean and alike.** Real email charts are harder. Expect worse there: test 3 above is the warning.
- **On these charts 0.1 did almost as well.** Its rules on the same answers, without the second look, confirm 1533 of 1540 right (99.6%) and 98.6% of all labels. All 7 mistakes are covered digits. So this run shows that Claude reads clean charts well, more than it shows that 0.2 is better.
- **The model names came from Claude Code's start-up report.** Since the second audit they are taken from the answer itself, so this run can't prove which model answered.
- **The current rules were not what ran.** Applied afterwards to the same saved answers, they confirm 1513 of 1513 right, 97.3% of all labels and 100 of 140 covered ones. That is not a blind result: the rules were changed after this run was known.

### Practice run, 2026-12-23

The 90 pictures of the development set went through commit `3abe249`, before the third audit: 168 reading requests and 5 for sorting. The answers named `claude-opus-5` and `claude-sonnet-5`. All 497 confirmed numbers were right (99.2 to 100.0%), and they cover 497 of 509 labels (97.6%). 611 of 612 facts were right, and sorting was right for all 90. The other 12 labels have covered digits. The rules of 0.1 confirm 506 of 507 right on the same answers. Today's rules, applied afterwards to the saved answers, give the same result as the run.

This is a set for trying things out, so it is no proof. The final test on the third holdout set was then started on the same commit, and stopped when the third audit asked for changes. 88 of its 300 pictures had been read. Those answers were neither scored nor looked at, and will not be used.

### Final live test: not run yet

It uses only drawn charts, and it needs the account owner's approval because of the usage. Program and criteria are fixed before it starts.

| Stage | Pictures | Requests | Decides |
|---|---|---|---|
| 1. Development set | 90 | 180 to 360, and about 5 for sorting | whether everything works; mistakes may be looked at and fixed |
| 2. Holdout set, once | 300 | 600 to 1,200, and about 15 for sorting | pass or fail |

Two are needed per picture, and two more where a second look is needed. Failed requests are tried again and come on top.

Fixed beforehand, in `benchmark/run.py`, and all needed: at least 97.5% of confirmed numbers right, 75% of labels confirmed, 90% of labels listed, 95% of facts right, 90% of true facts given, 95% of panels found, and 95% each for noticing charts and for not seeing charts that aren't there. None of them has changed since they were set. The 97.5% is the original target; the others were set after the first live run, before the third set was run by anything. The rules of 0.1 would be scored on the same answers. A miss is published like a pass. The simulated readers above would miss three of these (75% confirmed, 90% listed, 95% of facts right), as they make more mistakes than Claude did.

`python -m benchmark.run --split holdout --live` prints the number of requests and stops, unless `--yes-use-my-claude-account` is added. A folder with answers from other pictures, models or code is refused, answers are saved as they come, and there is no score until every picture is done. The result file (`--json`) records the commit, checksums of the program and of the pictures, the models asked for and those that answered, and every measure with its interval.
