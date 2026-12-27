# Second external validation: several publishers, new charts

**Six of seven criteria were met; one was clearly missed.** 418 of 424 confirmed numbers were right (98.6%), but only 418 of 617 printed numbers were confirmed (67.8%, needed 75%). The fixes for footnotes and long titles help less on new charts than on those they were made with. The run also exposed a crash. [Result](#result)

The [first external set](external-validation.md) showed two defects of version 0.2.1, and the rules were changed because of it. A set that was used for a change can't prove the change. This page is the new test. Everything above "The run was interrupted" was written, and the program, the set, the answers, the scoring and the criteria were locked and pushed, before any model saw one of these pictures.

## The charts

50 charts in 44 pictures with 617 printed values.

| Kind | Pictures | Charts | Publisher | What it tests |
|---|---|---|---|---|
| Footnotes | 8 | 8 | NCHS | raised footnote numbers right before a value, the first defect |
| Two charts | 6 | 12 | 4 AHRQ, 2 NCHS | two figures of one report with similar, long titles: the second defect |
| Labelled, AHRQ | 12 | 12 | AHRQ | grouped and stacked bars, pies, lines, up to 48 values |
| Labelled, Our World in Data | 12 | 12 | Our World in Data | bars, also with whole numbers and zeros |
| Trends | 6 | 6 | all three | no value is printed, so nothing may be confirmed |

**Nothing was used before.** No chart comes from the NCHS Data Briefs, the source of the first set and of all title tests for the fixes. No title shares 80% or more of its words with one in the first set, or with another picture here. A test checks both. NCHS appears again, but with other series: National Health Statistics Reports, National Vital Statistics Reports and Health E-Stats.

| Publisher | Permission | Where it says so |
|---|---|---|
| Agency for Healthcare Research and Quality (AHRQ), HCUP Statistical Briefs | public domain | `license.txt` of the [NCBI archive](https://ftp.ncbi.nlm.nih.gov/pub/litarch/): a document without a licence statement is in the public domain. The builder refuses a brief with one |
| National Center for Health Statistics (NCHS) | public domain | each report, checked by the builder |
| [Our World in Data](https://ourworldindata.org/faqs) | CC BY 4.0 | the stamp on each chart, checked by the builder. Charts whose data may not be passed on are refused by the site and left out |

## The reference answers

No AI model gave, chose or changed an answer. [A program](../benchmark/external2_build.py) compares two things from the publisher:

- **AHRQ and NCHS:** the text layer of the PDF inside the figure, and the figure's data table. Without one, AHRQ's written description of the figure, or the tables of the same NCHS report.
- **Our World in Data:** the text in the chart's SVG file, and its CSV file, rounded as printed.

A chart is left out, with the reason in [`external2_set.json`](../benchmark/external2_set.json), if any printed value is not in both, or if whole numbers can't be told from an axis.

**The pictures** are the published charts: the part of the PDF page from the figure's title to its source, or the PNG file of Our World in Data. For the pages with two charts, this project puts two such parts one above the other.

**The choice** follows from a fixed seed, not from how a chart looks; a test repeats it. For two charts, the rule takes the two figures of a report with the most similar titles.

**One look before the lock.** Claude, the AI that wrote this code, compared each picture with its list. No answer was edited. The rules were corrected: `N=300` had been overlooked, a footnote had got into a title, some charts did not show their year, joint sources were not split, and three trends were nearly the same chart.

## Scoring and criteria

The locked rules of the first set are used from the same, unchanged file, with [two differences](../benchmark/external2_score.py): the source is right if it names one of the publishers or data sources on the chart, and the direction of a line, never a criterion, is not scored. **The seven thresholds are the same.** Intervals come from drawing whole pictures again 10,000 times.

The pictures go through the pipeline once. The result is published whatever it is.

## The run was interrupted

At 23:32 CET the locked program stopped after 34 of 44 pictures. It refused to save its own result for one of them, and that stops a whole run. The cause is a defect of the footnote fix being tested here: if both readings keep a raised footnote (`¹10.7`), the cleaned value 10.7 is not what either reading said word for word, and the check before saving rejects it. No numbers had been scored yet.

**What was decided then, before the other pictures were read and before any scoring:** the program stays as locked. It goes on with the pictures not yet read, using the saved answers for the rest. A picture it can't save counts as one where it found nothing, so all its values count as missed. The defect is fixed only afterwards, and what that changes is reported separately and is not a blind result.

The run then went on at 23:33 CET with commit `6569f54`. That commit changed only the benchmark's runner and this page; the result file confirms that the program read with the locked checksum. The first 34 pictures were not read again.

## Result

One run on 2026-12-27, with `claude-opus-5` and `claude-sonnet-5`. Set, rules and program locked in `f0ff5bd`.

| Criterion | Needed | Result | 95% interval, by picture | |
|---|---|---|---|---|
| Confirmed numbers right | 97.5% | 418 of 424 (98.6%) | 94.9 to 100.0% | met |
| Labels confirmed right | 75% | 418 of 617 (67.8%) | 51.3 to 82.5% | **not met** |
| Labels listed right, any status | 90% | 596 of 617 (96.6%) | 92.0 to 100.0% | met |
| Facts given that are right | 95% | 160 of 160 (100.0%) | no spread | met |
| Needed facts given right | 90% | 148 of 162 (91.4%) | 85.6 to 96.2% | met |
| Panels found | 95% | 49 of 50 (98.0%) | 93.6 to 100.0% | met |
| Pictures with a chart noticed | 95% | 43 of 44 (97.7%) | 93.2 to 100.0% | met |

**"Met" means that the measured share is above the line, not that the true one surely is.** For confirmed numbers, the interval goes down to 94.9%, below the 97.5% that is needed. The same holds for the last three rows.

| Kind | Confirmed numbers right | Labels confirmed right | Needed facts given right |
|---|---|---|---|
| Footnotes | **23 of 29 (79.3%)** | 23 of 78 (29.5%) | 20 of 24 |
| Two charts | 94 of 94 | 94 of 160 (58.8%) | 32 of 36 |
| Labelled, AHRQ | 157 of 157 | 157 of 226 (69.5%) | 32 of 36 |
| Labelled, Our World in Data | 144 of 144 | 144 of 153 (94.1%) | 35 of 36 |
| Trends | none confirmed, as it should be | no labels | 29 of 30 |

- **Wrong confirmations: 6 of 424**, all in one picture. Of the 26 pictures with confirmed numbers, 25 have no wrong one (96.2%; exact interval 80.4 to 99.9%).
- **Panels:** no confirmed number is on the wrong chart, also on the pages with two similar charts.
- **Of the 38 pictures with labels**, 22 were confirmed completely and 12 not at all.
- **The second look was never used**, so this run says nothing about it.

### The six wrong confirmations: the footnote defect is not solved

In `nhsr211f2`, one raised digit stands before six of the eight values. **Both** models read it as part of the number: `161.4` for 61.4, `36.7` for 6.7. So they agree, and the program confirms it. The fix after 0.2.1 catches forms that no number has, such as `5,66.9`, and cases where only one model errs. It can't catch this one, which the documentation named as a remaining risk. It is now measured: **on charts with raised footnotes, 6 of 29 confirmed numbers were wrong.** On all others, none of 395.

### Why 199 labels were not confirmed right

| Labels | Pictures | Reason |
|---|---|---|
| 134 | 10 | the readings word a long title differently, which counts as "disagree on the symbol" |
| 31 | 3 | one reading adds words to the value, such as `13.5% difference`, `Total 43.3` or `100% (Croatia)`. Two of these pictures were then judged too unclear as a whole |
| 11 | 1 | group sizes such as `N=1,781,031`, which are never confirmed |
| 9 | 2 | footnotes: rejected as run together with the value, or read differently |
| 8 | 1 | the crash: the result could not be saved |
| 6 | 1 | the wrong confirmations above |

So the title rule still fails on titles that a reader rewords, for example "Percentage of teenagers ages 12–17 years who…" against "…ages 12-17 who…", or a title against a short summary. It is strict by design: in the pages with two similar charts it mixed up none.

## What the repair of the crash changes

0.2.2 can save such results. That is its only change to the program. With the same answers, the eight values of that picture are then confirmed, all rightly: 426 of 617 labels (69.0%), **still below 75%**, and 426 of 432 confirmed numbers right. This is a replay, not a blind result.

The two other weaknesses are **not** fixed in 0.2.2. A rule made with these charts would need another new set to prove it.

## What this does and doesn't show

- **Three publishers, but clean and large pictures.** Nothing here is small, blurry, or from a newsletter. Our World in Data uses one style for all its charts.
- **NCHS is in both sets**, here with other series. All charts with footnotes are from NCHS.
- **Charts are left out if their values can't be checked in two sources.** That may favour simple ones.
- **The models may know some of the numbers,** since all charts are public.
- **44 pictures are few, and 8 have footnotes.** Take the intervals by picture.
- **For AHRQ, the second source is often a written description** by the same agency, not a data file.
- **Which bar a value belongs to is not recorded**, so it was not scored.
- **The same people as before:** the project's author and Claude made this set, and Claude wrote the scoring and looked at the pictures before the lock. Nobody outside has reviewed it.
- **The runner was changed during the run**, as described above. The rule for the refused picture lowers the result.
- It is no validation for clinical, regulatory or any other regulated use.

This set has now been used too.

## Repeat it

```bash
python -m unittest tests.test_external2                   # works out the numbers from the published answers; offline
python -m benchmark.external2 --fetch pictures            # downloads 4 MB from this project's release, checks every picture
python -m benchmark.external2 --live pictures             # shows the number of requests and stops
```

The run locked here used the program at `f0ff5bd`; a later one gives other results. Our World in Data updates its charts, so the pictures, SVG and CSV files as used are kept in the release. Every answer: [`external2-answers.json`](../benchmark/results/external2-answers.json). Every measure: [`external2.json`](../benchmark/results/external2.json).

Sources: Agency for Healthcare Research and Quality, Healthcare Cost and Utilization Project, Statistical Briefs. National Center for Health Statistics. Our World in Data, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the data source named on each chart. The title, address and licence of each are in [`external2_set.json`](../benchmark/external2_set.json). None of them has a part in this project or endorses it.
