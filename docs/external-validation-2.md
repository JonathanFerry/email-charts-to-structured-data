# Second external validation: several publishers, new charts

The [first external set](external-validation.md) showed two defects of version 0.2.1, and the rules were changed because of it. A set that was used for a change can't prove the change. This page is the new test. Everything above "Result" was written, and the program, the set, the answers, the scoring and the criteria were locked and pushed, before any model saw one of these pictures.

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
