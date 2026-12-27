# External validation on real published charts

How well does version 0.2 read charts that this project did not draw, with answers that no AI gave? The part of this page before the [result](#result-2026-12-27) was written, and the set, the scoring and the criteria were locked, before the pipeline read any of these pictures.

## The charts

50 charts in 43 pictures, published by the US National Center for Health Statistics (NCHS) in its [Data Briefs](https://www.ncbi.nlm.nih.gov/books/NBK605976/) 529 to 576: births, deaths, suicide, overdoses, vaccination, chronic disease, nutrition, use of care.

| Kind | Pictures | Printed values | What it tests |
|---|---|---|---|
| Labelled: bars, stacked bars, one map | 28 | 295 | reading printed values, many with raised footnote numbers |
| Trends: lines over 8 to 11 years | 8 | none | nothing may be confirmed here; years and dates |
| Two charts: two figures of one brief on one page | 7 | 151 | putting numbers on the right chart |

**Licence.** Every brief used says: "All material appearing in this report is in the public domain and may be reproduced or copied without permission; citation as to source, however, is appreciated." The builder refuses a brief without that sentence. The pictures come from the [open-access archive](https://ftp.ncbi.nlm.nih.gov/pub/litarch/68/bd/) of the NCBI Bookshelf. This repository holds no pictures, so it has their address and checksums instead.

**The pages with two charts are put together by this project.** NCHS publishes one chart per figure, so there is no original page with two. The charts on them are unchanged. The files of briefs 529 to 535 (six of the seven pages) show no title; there the published title is drawn above. These pages are reported separately as well.

## The reference answers

No AI model gave, chose or changed an answer. [A program](../benchmark/external_build.py) compares two things that NCHS published:

1. the text layer of the brief's PDF, inside the figure: what is printed on the chart;
2. the brief's data table for that figure: what the value is.

A figure is used only if every value printed on it is also in its data table, as often as it is printed. Otherwise it is left out, with the reason in [`external_set.json`](../benchmark/external_set.json): of 313 entries, 241 were usable. Titles, years and sources come from the same files.

**Choice.** A rule decides, not a person: the newest briefs first, one picture for each brief, and the figure by a checksum with a fixed seed. A test repeats the choice.

**One look.** Before the lock, each picture was compared by eye with its list, by Claude, the AI that wrote this code. That found a value the program had skipped ("-8%"), a stray "Table 1." in a title and the files without a title. The rules were corrected; no answer was edited.

## Scoring

[The rules](../benchmark/external_score.py) follow those for the drawn charts.

- **Right:** exactly the printed digits, on the right chart, each printed value used once. A raised footnote 1 before 58.2 that is read as 158.2 is wrong.
- **Wrong:** any other confirmed number, also a true one that belongs to an axis.
- **Facts:** first and last year, date of the data, source, topic. A blank is not wrong, but counts as missing where the fact is needed. Topic is right if at least half of the words of the title's subject are given: a rough measure.
- **Not scored:** which bar a value belongs to. Version 0.2 doesn't record that.

**Uncertainty.** Numbers in one picture are not independent. So each result has an interval from drawing whole pictures again 10,000 times. If every picture is perfect, that shows no spread; the share of perfect pictures with an exact interval (Clopper and Pearson) is given too, and holds however strongly the numbers of a picture depend on each other.

**Criteria**, the same thresholds as for the drawn charts: 97.5% of confirmed numbers right, 75% of labels confirmed, 90% listed, 95% of given facts right, 90% of needed facts given right, 95% of panels found, 95% of pictures noticed. The eighth, on pictures without a chart, doesn't apply. It is also reported whether the lower end of the interval reaches 97.5%. The set runs once, and the result is published whatever it is.

## Result, 2026-12-27

**Six of seven criteria were met, so the set as a whole was not passed: 0.2 confirmed too little.** The 43 pictures went once through the pipeline at commit `5c8b4c5`, whose program is that of 0.2.0. All answers came from `claude-opus-5` and `claude-sonnet-5`: 92 requests, and Claude Haiku 4.5 for sorting. Nothing was changed or run again afterwards.

| Measure | Needed | Result | 95% interval, by picture | |
|---|---|---|---|---|
| Confirmed numbers right | 97.5% | 281 of 283 (99.3%) | 97.6 to 100.0% | met |
| Labels confirmed right | 75% | 281 of 446 (63.0%) | 43.8 to 80.8% | **not met** |
| Labels listed right, any status | 90% | 446 of 446 (100.0%) | no spread | met |
| Facts given that are right | 95% | 164 of 167 (98.2%) | 94.6 to 100.0% | met |
| Needed facts given right | 90% | 156 of 166 (94.0%) | 89.7 to 97.6% | met |
| Panels found | 95% | 50 of 50 (100.0%) | no spread | met |
| Pictures with a chart noticed | 95% | 43 of 43 (100.0%) | no spread | met |

| Kind | Confirmed numbers right | Labels confirmed right | Needed facts given right |
|---|---|---|---|
| Labelled | 157 of 159 (98.7%) | 157 of 295 (53.2%) | 78 of 84 (92.9%) |
| Two charts | 124 of 124 (100.0%) | 124 of 151 (82.1%) | 38 of 42 (90.5%) |
| Trends | none confirmed, as it should be | no labels | 40 of 40 (100.0%) |

- **Wrong confirmations: 2 of 283**, both in one picture. Of the 27 pictures with confirmed numbers, 26 have no wrong one (96.3%; exact interval 81.0 to 99.9%). That last interval is the careful answer to "how often is a picture free of wrong confirmations?"
- **Not confirmed: 165 of 446 labels (37.0%).** All 165 are listed with the right digits, marked as unconfirmed or disputed. Of the 35 pictures with labels, 18 were confirmed completely and 8 not at all.
- **Panels:** all 281 right numbers are on the right chart, 124 of them on pages with two charts. One page got a third, extra chart.
- **Facts:** every fact given for a chart that exists was right. The 3 wrong ones belong to the extra chart. The 10 missing ones are dates of the data left blank.

### The two wrong confirmations

In `db551f4`, raised footnote numbers became part of the value: "1–3" before 4.7 was read as `1–34.7`, and "5,6" before 6.9 as `5,66.9`. One model read them so, the other read 4.7 and 6.9. The second look then confirmed all four. So **the second look can't tell a glued-on footnote from a digit**: it changes digits, and the glued-on form does look like the picture. Seven pictures have at least one such reading (19 entries, against 819 correct ones by both models); only here did it get confirmed. This is a defect of 0.2.0 and 0.2.1.

### Why so much was not confirmed

| Labels | Pictures | Reason given by the program |
|---|---|---|
| 59 | 2 | only one reading had the chart: Sonnet saw none in the map (54 labels), and one chart was not matched with its twin |
| 55 | 6 | the readings name the chart in different words, which counts as "disagree on the symbol" |
| 35 | 8 | one reading kept the raised footnote number and the other did not |
| 12 | 1 | the readings differ so much that the picture was judged too unclear |
| 4 | 1 | only one of the readings has that number |

The strict rules of 0.2 were made for charts with a trading symbol. Real public health charts have long titles instead, which two readers shorten differently. One map holds a third of the unconfirmed labels, which is also why the interval is so wide.

## What this does and doesn't show

- **One publisher, one style.** NCHS charts are clean, large and alike. The result does not carry over to charts of other publishers, small or blurry pictures, or newsletters.
- **Easier than average in one way:** figures whose printed values and data table differ, or whose values are whole numbers, were left out.
- **The models may know some of the numbers.** The briefs are public, dated 2025 and 2026. The newest were used first, but that proves nothing about what the models were trained on.
- **43 pictures are few.** Take the intervals by picture, not the ones that treat each number as independent. The latter are in the result file for comparison.
- **The pages with two charts are arranged by this project**, one above the other. Crowded real pages can be harder.
- **The project's author and Claude made this set, and Claude wrote the scoring.** The answers are independent of them; the choice of publisher and rules is not. Nobody outside has reviewed it.
- It is no validation for clinical, regulatory or any other regulated use.

This set has now been used. The rules were changed after 0.2.1 [because of it](testing.md#defects-found-by-the-external-validation), so it can't serve as a blind test again. The changed rules were tested on [a second, new set](external-validation-2.md). All results on this page are those of the locked run, before that change.

## Repeat it

```bash
python -m unittest tests.test_external                    # works out the numbers from the published answers; offline
python -m benchmark.external --fetch pictures             # downloads 53 MB from NCBI, checks every picture
python -m benchmark.external --live pictures              # shows the number of requests and stops
python -m benchmark.external_build ARCHIVE.tar.gz         # makes the answers again; needs Poppler
```

NCBI adds briefs to the archive, and a new one would change the choice made by the last command. The archive used has the SHA-256 `dd5b8ee1…6edcde` (in full in the set's file). Every answer: [`external-answers.json`](../benchmark/results/external-answers.json). Every measure: [`external.json`](../benchmark/results/external.json).

Source of all charts and data: National Center for Health Statistics, NCHS Data Briefs. NCHS has no part in this project and does not endorse it.
