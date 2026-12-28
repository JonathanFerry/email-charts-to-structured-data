# Third external validation: old and new version on the same new charts

The [second external set](external-validation-2.md) showed that too few numbers were confirmed and that raised footnote numbers could still get into confirmed values. The rules were changed because of it, and both earlier sets were used to develop the change, so neither can show whether it works. This page is the new test: version 0.2.2 and the changed version read the same new charts.

Everything above "Result" was written before any model saw one of these pictures. The set, the answers, the scoring, the criteria and both programs were locked and pushed first.

## The charts

65 charts in 54 pictures with 752 printed values.

| Kind | Pictures | Charts | Publisher | What it tests |
|---|---|---|---|---|
| Footnotes | 12 | 12 | NCHS | raised footnote numbers right before a value |
| Two charts | 11 | 22 | 6 AHRQ, 5 NCHS | two figures of one report with similar, long titles |
| Labelled, NCHS | 6 | 6 | NCHS | ordinary charts |
| Labelled, AHRQ | 12 | 12 | AHRQ | ordinary charts: grouped and stacked bars, lines, a map |
| Labelled, Our World in Data | 8 | 8 | Our World in Data | ordinary charts, also with whole numbers |
| Trends | 5 | 5 | NCHS | no value is printed, so nothing may be confirmed |

**Nothing was used before.** No report of the first two sets is in it, and no chart of Our World in Data that was even a candidate for the second. No title shares 80% or more of its words with an earlier one. Data Brief 508 is left out too, because its titles were examples while 0.2.2 was made. A test checks this. The publishers are the same as before, so this says little about charts in another style.

Every second picture from a PDF is drawn at 100 instead of 150 dots per inch, because charts in emails are often smaller.

Permissions, reference answers and the choice by a fixed seed are [as in the second set](external-validation-2.md#the-reference-answers): two places of the publisher must agree on every value, and no AI model gave, chose or changed an answer. [The builder](../benchmark/external3_build.py) uses the same functions, unchanged.

**One look before the lock.** Claude, the AI that wrote this code, compared each picture with its list. Three reports were left out because their answers were not those of the chart: in two, numbers of the text beside the figure had got in, and one was a map with ranges in its legend. The seed chose three others. No answer was edited. The reasons are in the [set](../benchmark/external3_set.json). The two charts of a pair are again put one above the other by this project.

**What the author knew.** The titles, answers and pictures were seen by Claude during this look, after the rules for titles and footnotes had been written. After it, tests with made-up charts and titles of earlier sets led to a few stricter rules, and each is in the commit that locks the set.

## How the two versions are compared

- Both read the same picture files on the same computer on the same day, with the same models, at the same time, through the same runner. Each runs once.
- Version 0.2.2 is the tagged release. It asks its own, older questions.
- The locked rules of the second set score both, unchanged, with **the same seven thresholds**.
- Differences come with a 95% interval: whole pictures are drawn again 10,000 times, the same ones for both versions. A difference counts as shown only if that interval leaves out zero.

The new version has to reach all of this ([code](../benchmark/external3_score.py)):

1. all seven criteria;
2. at least 75% of the printed numbers confirmed right;
3. at least 97.5% of the confirmed numbers right, and not a smaller share than 0.2.2;
4. the share of numbers listed right not more than 2 points below 0.2.2;
5. on ordinary charts, none of these three shares more than 2 points below 0.2.2;
6. on footnote charts, confirmed numbers right and numbers confirmed right not below 0.2.2;
7. no number that both readings had right changed into a wrong one by the footnote check.

The result is published whatever it is, and nothing is changed after it to improve it.

## Result

One run of each version on 2026-12-28, side by side, with `claude-opus-5` and `claude-sonnet-5`. Set, rules and both programs were locked in `f4feea8`.

**The new version met all seven criteria and all seven conditions. 0.2.2 missed one criterion again.** Every number the new version confirmed was right, and it confirmed 91.1% of the printed ones instead of 60.4%.

| | Needed | 0.2.2 | New version | Difference, 95% interval by picture |
|---|---|---|---|---|
| Confirmed numbers right | 97.5% | 454 of 457 (99.3%) | 685 of 685 (100%) | +0.7 points (0.0 to 2.3): not shown |
| Labels confirmed right | 75% | 454 of 752 (60.4%): **not met** | 685 of 752 (91.1%; 83.5 to 97.0%) | **+30.7 points (12.6 to 48.3)** |
| Labels listed right, any status | 90% | 728 of 752 (96.8%) | 749 of 752 (99.6%) | +2.8 points (0.0 to 6.8): not shown |
| Facts given that are right | 95% | 227 of 234 (97.0%) | 247 of 249 (99.2%) | +2.2 points (0.0 to 6.6): not shown |
| Needed facts given right | 90% | 191 of 205 (93.2%) | 201 of 205 (98.0%) | **+4.9 points (1.5 to 8.6)** |
| Panels found | 95% | 65 of 65 | 65 of 65 | none |
| Pictures with a chart noticed | 95% | 54 of 54 | 54 of 54 | none |

**That more is confirmed is shown. That confirmed numbers are right more often is not:** the three wrong ones of 0.2.2 are all in one picture. No wrong number in 685 doesn't mean that there are none. Mistakes come by picture, and with none in the 45 pictures that have confirmed numbers, the true share of pictures with one can still be up to 7.9% (exact 95% interval).

| Labels confirmed right | 0.2.2 | New version |
|---|---|---|
| Footnotes | 113 of 137, and 3 wrong ones | 128 of 137, none wrong |
| Two charts | 134 of 290 | 262 of 290 |
| Labelled, NCHS | 87 of 87 | 87 of 87 |
| Labelled, AHRQ | 40 of 158 | 140 of 158 |
| Labelled, Our World in Data | 80 of 80 | **68 of 80** |
| All ordinary charts together | 207 of 325 | 295 of 325 |

- **Charts with a wrong confirmed number:** 1 of 40 with 0.2.2, 0 of 54 with the new version.
- **Numbers confirmed on the wrong one of two charts:** none, in either version.
- **Trends:** nothing confirmed by either, as it should be.
- **Cost:** 136 requests instead of 114, 338 seconds instead of 291, and $18.14 instead of $17.66 at list prices (sorting not included).

### What made the difference

**Titles.** With 0.2.2, 21 charts were left open because the readings disagreed on the symbol. With the new version it was one, a trend without printed values. Both models now copy the printed title, and the titles are compared.

**Footnotes: the question, not the pixels.** Asked to write raised digits as superscripts, both models kept every mark apart from its value: 0 of 274 numbers read on the footnote charts were run together. With the question of 0.2.2, 22 were, and in `db515f1` three were then confirmed wrong (`216.7` for 16.7).

**The pixel check changed no number here, and withheld 21 right ones.** Since no reading contained a joined footnote, there was nothing for it to correct. In `db512f4` (9 numbers) and `minimum-requirement-calories` (12 numbers; the chart has no footnotes) it suspected marks and could not settle them, so it confirmed nothing of that shape. That is why the new version is below 0.2.2 on Our World in Data. So this run shows **no benefit of the pixel check, only its price**. It is there for the case where both models join the mark and the value, as they did in the second set. On charts of the first two sets it settled a few numbers that only one model had listed. Whether it helps on new charts is still not shown. The same goes for the rule that lets equal numbers settle differently worded titles: it was not needed once.

### Why 67 labels were not confirmed right

| Labels | Picture | Reason |
|---|---|---|
| 21 | `db512f4`, `minimum-requirement-calories` | the pixel check, above |
| 22 | `sb235f3f4`, `sb241f3f5` | the readings call a label different things, for example a point and an arrow |
| 9 | `sb180f3` | a map; the readings did not describe it as one chart |
| 9 | `sb232f2` | the readings clashed on too many numbers, so the picture counts as too unclear. 0.2.2 confirmed all 9 |
| 6 | `sb230f2f3`, `sb241f3f5` | group sizes such as `N=795,709`, which were not confirmed, and three values not listed |

After this result, nothing in the program was changed but the version number: "the new version" is 0.3.0.

## What this does and doesn't show

- **One run of each version.** The same models answer differently each time, and part of the difference is chance that the intervals by picture don't cover.
- **The same three publishers as in the second set,** with clean pictures. The title rules were developed with other reports of these series. On other styles expect less, and on trading charts this says nothing.
- **12 pictures with footnotes are few,** and all are from NCHS. Marks after a value (`58.2¹`) are not searched for; such numbers are not confirmed if a reading writes them as raised.
- **The same people as before:** the project's author and Claude made this set, and Claude wrote the program and the scoring and looked at the pictures before the lock. Nobody outside has reviewed it.
- **Charts are left out if their values can't be checked in two sources.** That may favour simple ones.
- **The models may know some of the numbers,** since all charts are public.
- It is no validation for clinical, regulatory or any other regulated use.

This set has now been used too.

## Repeat it

```bash
python -m unittest tests.test_external3            # works out the numbers from the published answers; offline
python -m benchmark.external3 --compare            # the same, printed in full
python -m benchmark.external3 --fetch pictures     # downloads 4 MB from this project's release, checks every picture
```

The run used the program at `f4feea8`. Version 0.3.0 is the same program with another version number, so a new run needs that commit to pass the lock. The pictures as used, with the SVG, CSV and JSON files of Our World in Data, are kept in the release. Every answer: [0.2.2](../benchmark/results/external3-old-answers.json), [new version](../benchmark/results/external3-new-answers.json). Every measure: [`external3.json`](../benchmark/results/external3.json).

Sources: Agency for Healthcare Research and Quality, Healthcare Cost and Utilization Project, Statistical Briefs. National Center for Health Statistics. Our World in Data, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the data source is named on each chart. None of them has a part in this project or endorses it.
