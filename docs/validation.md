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
| 1. One reading | 40 | numbers and facts, right or flagged as unclear | 776 of 890 (87.2%) | @@W1@@ |
| 2. Two readings | 74 | confirmed numbers | 740 of 749 (98.8%) | @@W2@@ |
| 3. Second look | 48 | confirmed numbers | 558 of 580 (96.2%) | @@W3@@ |
| 4. Enlarged small pictures | 52 | confirmed numbers | 196 of 197 (99.5%) | @@W4@@ |

Test 4 also: facts such as symbol, dates and what is plotted, 242 of 256 (94.5%), below the target. Unconfirmed, 52 of 249 numbers (21%): 27 were right, 16 right but with unclear digits, 9 wrong. All 43 numbers that the second look confirmed were right.

**Why the rows can't be compared.** Row 1 mixes numbers with facts and counts flagged doubts as right; the others count confirmed numbers only. The sets were drawn separately and differ in difficulty: test 3 had more small, blurry pictures, which gave 21 of its 22 errors. On test 3's charts, version 2's method would have scored 96.8%, so its earlier pass was partly luck. Test 4 had fewer numbers and only one picture too unclear to use.

**Limits.** AI graders may share blind spots with the AI readers. Several numbers come from one picture, so the real uncertainty is wider than the intervals (Wilson, which assumes independent numbers). The charts are private, so others can't repeat this.

## 2. Old and new rules on the same saved readings

The original answers of both models from earlier tests were saved. Version 0.1 and 0.2 were run on the same ones and scored against the same gradings. No new AI calls. Only pictures with a graded report are included: @@RFILES@@.

@@RETRO@@

Read this with care. It covers the first comparison and the arithmetic, not the second look, which would need new calls. It is not a blind test: these charts had been seen, and while the wording rules were being written (which names mean the same timeframe, index or label), the number of refused matches in these sets was looked at. A number counts as right if it is in the picture, whatever chart it was put on, because the gradings don't record more.

## 3. Drawn charts

`benchmark/charts.py` draws pictures from instructions, so every label's true value, chart and kind is known without anyone reading it. There are 14 categories: plain, two panels, the same number on two panels, a ladder, two overlapping ladders, negative numbers, a cursor readout, small, wide, blurry, compressed, covered digits, a chart inside a screenshot, and pages without a chart.

- **Development set:** 84 pictures, for trying things out.
- **Holdout set:** 280 pictures. Its answers were locked with a checksum before it was first run. A test fails if they change, and nothing may be tuned on it.
- **This is the second holdout set.** A reviewer ran the first one before the rules were final, and what they found there (including a mistake in the simulator, below) led to changes. It was then no longer blind, so it was replaced.

**Scoring.** A confirmed number is right only with the right digits, on the right chart, as a kind of label it can be; each true label counts once. Everything listed is in a denominator, and so is every label that was missed. Confirming less therefore shows up at once as fewer labels confirmed, and leaving facts blank as fewer true facts given. If a symbol is wrong, all facts of that chart count as wrong.

### Simulated readers

`benchmark/simulate.py` makes two readings from the truth with made-up mistakes: misread digits, missed labels, numbers put on the wrong chart, the wrong kind of label, charts that aren't there, and mistakes both readers share. The rates were chosen by hand and are pessimistic. **This measures the rules, not Claude.**

Holdout set, run once on the final rules:

@@HOLDOUT@@

@@REMAIN@@

The first version of the simulator had a mistake: it made both readers see a chart in every page without one, which lowered the scores of both versions. That was fixed before this run.

```bash
python -m benchmark.run                                      # development set
python -m benchmark.run --split holdout --compare bdb8981    # this table
```

### Live readings: not run

`python -m benchmark.run --split holdout --live` sends the drawn pictures through the real pipeline (sorting, two readings, second look) and grades them automatically. It needs `--yes-use-my-claude-account`, because it uses up to 1,120 requests, plus about 14 for sorting. Answers are saved as they come, so it can be stopped and continued, and it gives no score until every picture is done. **It has not been run, so there are no live results for version 0.2.** When it is, drawn charts will still be cleaner than real ones: expect a better score than on real email.
