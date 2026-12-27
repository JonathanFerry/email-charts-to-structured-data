# External validation on real published charts

How well does version 0.2 read charts that this project did not draw, with answers that no AI gave? This page was written, and the set, the scoring and the criteria were locked, before the pipeline read any of these pictures.

## The charts

50 charts in 43 pictures, published by the US National Center for Health Statistics (NCHS) in its [Data Briefs](https://www.ncbi.nlm.nih.gov/books/NBK605976/) 529 to 576: births, deaths, suicide, overdoses, vaccination, chronic disease, nutrition, use of care.

| Kind | Pictures | Printed values | What it tests |
|---|---|---|---|
| Labelled: bars, stacked bars, one map | 28 | 295 | reading printed values, many with raised footnote numbers |
| Trends: lines over 7 to 11 years | 8 | none | nothing may be confirmed here; years and dates |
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
