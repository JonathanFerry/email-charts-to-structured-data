# Changelog

Versions follow [Semantic Versioning](https://semver.org/). Before 1.0, a new middle number can change behaviour.

## 0.3.0 - 2026-12-28

Far more numbers are confirmed, because the readings now copy the printed title. The questions to Claude have changed.

### Added
- A [third external validation](docs/external-validation-3.md) on 65 new charts, read by 0.2.2 and by this version. Set, scoring and both programs were locked before. This version confirmed 685 of 752 printed numbers (91.1%), all of them rightly; 0.2.2 confirmed 454 (60.4%) and 3 wrong ones. All seven criteria were met.
- `benchmark.external3` to compare two versions, and offline tests that work out the published numbers again.

### Changed
- Each reading copies the printed title word for word, and charts are matched on it first. Two whole titles that differ are two charts, however alike the descriptions are. If only the wording differs, equal numbers can settle it, under strict conditions, unless a figure number, year, place, age or group speaks against it.
- Claude is asked to write raised digits as superscripts, and to list totals printed beside a bar.
- Raised marks before a number are searched for in the pixels, without AI. Doubtful labels are enlarged and read again by both models. A value is changed only if both models and the pixels agree; otherwise it is not confirmed.

### Known limits
- In the third validation the pixel check corrected nothing and withheld 21 right numbers, 12 of them on a chart without footnotes.
- Marks after a value (`58.2¹`) are not searched for.

## 0.2.2 - 2026-12-27

Fixes for what the first external validation found, and a second one on new charts, which shows that **they work only in part**. The questions to Claude are unchanged.

### Added
- A [second external validation](docs/external-validation-2.md) on 50 new charts of three publishers, locked before the run. Six of seven criteria were met: 418 of 424 (98.6%) confirmed numbers were right, but only 418 of 617 (67.8%) printed numbers were confirmed, where 75% was needed.
- `benchmark.external2` to repeat it, and offline tests that work out the published numbers again.

### Known defects
- If both readings take a raised footnote number for a digit, the wrong value is confirmed: 6 of 29 confirmed numbers on charts with footnotes, all on one chart. Check confirmed numbers on such charts.
- Numbers often stay unconfirmed because the readings word a long title differently.

### Fixed
- A value that both readings give with its footnote mark, such as `¹10.7`, could not be saved, which stopped the whole run. Found by the second validation and never released. This was fixed after that run.
- Footnote numbers run into a value, such as `5,66.9`, are never confirmed. Where one reading has 158.2 and the other 58.2, both stay open. Raised digits and signs beside a value (`¹30.9`, `14.8*`) are left out of it, so it matches the same number read without them; what each reading said is kept.
- Two readings of a chart with a long title are recognised as one chart when one gives the title as its name and the other as its description, shortens it, or abbreviates a term in it. Whatever only the longer title has must occur in the other reading, except place and date.
- Two different figures of one report are no longer taken for one chart because their long titles share most words, such as "obesity" and "severe obesity", or the same rate "by sex" and "by state". This was not known before.

### Changed
- On the saved readings of the first external set, which these rules were made with, 358 of 446 printed numbers are now confirmed (281 before), none of them wrong (2 before). Saved second looks were reused; 8 new questions were not asked. Results on the drawn benchmark sets are the same as before.

## 0.2.1 - 2026-12-27

The program reads and confirms exactly as 0.2.0 does. This version adds evidence, and a warning.

### Added
- An [external validation](docs/external-validation.md) on 50 real published charts in the public domain, with answers from the publisher's data tables and PDF text instead of AI graders. Set, scoring and criteria were locked before the run. Six of seven criteria were met: 281 of 283 confirmed numbers were right (99.3%), but only 63.0% of printed numbers were confirmed, where 75% was needed.
- `benchmark.external` to repeat it, and offline tests that work out the published numbers again.

### Known defect
- Raised footnote numbers can become part of a value, and the second look can confirm it: 2 of 283.

## 0.2.0 - 2026-12-23

A review of version 0.1 found that it could call a number confirmed on too little evidence. This version fixes that and hardens everything around it. [Each defect and its test](docs/testing.md#defects-found-in-01)

### Changed: what counts as confirmed
- A number is confirmed only on the same chart and a compatible kind of label, one entry for one entry.
- Single readings, estimates, words and values worked out by arithmetic are never confirmed.
- Every number has a status and its evidence. `sure` is still there and is true only for confirmed ones.
- `check` compares chart by chart, reports this run and all runs separately, and has `--seed`. Older checks are not counted.

- Two answers count as two models only if each answer names its model and the names differ. Otherwise nothing is confirmed.
- Numbers on the scale, grid and quote lines are listed but never confirmed. Pairs such as `EUR/USD` keep their order, and descriptions that name different things are different charts.

### Changed: you need to do something
- Set `send_to_claude = true` in `config.toml`. Until then nothing is sent, and the tool stops with exit code 3.
- `second_model` must differ from `read_model`.

### Added
- `plan`, `repair`, `--seed` and `--version`; `send_email_text`; documented exit codes.
- `run.json` with counts that add up, settings and checksums; IDs and provenance for every number.
- A workspace lock, a check that the Gmail account is the same, retries with growing waits.
- An offline demo and a benchmark of drawn charts with known answers and a locked holdout set, and the results of the final live test.
- Tests on Windows.

### Fixed
- Wide, low charts were thrown away as too small.
- A damaged line in a workspace file was skipped silently, and one cut off inside a character stopped every later run.
- Claude Code's automatic memory was still on, although the README said otherwise.
- One malformed email, one hostile picture or one very long text could block every later run.
- An attachment that only claimed to be a picture could start another program (Ghostscript).
- Links and addresses written in unusual ways were sent to Claude, or became links in the Markdown.
- Missing or cut-off picture files are downloaded again.
- Different series that share a word, such as `CPI (US)` and `PPI (US)`, are told apart. Names are compared by word rules, which can't know every series.
- A second look at 17 or more numbers, or an email with an endless picture type, could never finish.
- Every field of every saved record is checked before use. `sort` reports pictures it could not sort in its exit code.
- The benchmark gives each true chart, label and fact credit once, and scores pictures, panels and sorting separately.
- Older workspaces keep working, also those of unfinished versions of 0.2. Numbers they had confirmed are listed as `legacy`, unless the record names the models that answered. New records have format 3.
- Time spans are compared with their unit: "2-day returns" is not "2-year returns", and 12 months are 1 year.
- The benchmark no longer credits sorting for a chart that was left out because of its size, or for a picture it could not use.

## 0.1.0 - 2026-12-23

First version: fetch, sort, read twice, second look, report. Not released publicly.
