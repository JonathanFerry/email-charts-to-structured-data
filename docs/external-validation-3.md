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
