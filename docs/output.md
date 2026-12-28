# Output and provenance

`workspace/results/` is written again on every run:

- `YYYY-MM.md`: the charts received that month
- `SUMMARY.md`: counts
- `charts.jsonl`: one line per chart per email, for programs
- `run.json`: counts, including unfinished images and how many of those had a problem, settings and a SHA-256 checksum of each of the other files. It is written last, so if the checksums match, the set is complete

## How sure a number is

Every number has exactly one `status`. Only the two marked "yes" count as confirmed.

| Status | Confirmed | What it means |
|---|---|---|
| `corroborated` | yes | two models known to be different read the same number, on the same chart and a compatible kind of label, separately |
| `second_look` | yes | one reading missed it on a chart both describe; then two models known to be different picked it out and rejected two altered copies. Or a raised footnote number stands before it, and both read mark and number apart in an enlarged copy |
| `observed` | no | read once, or twice without knowing that two different models answered |
| `inferred` | no | hidden or doubtful, worked out from the other labels of a percentage ladder |
| `disputed` | no | the evidence conflicts: other digits, another kind of label, another chart, or the arithmetic |
| `unconfirmed` | no | not enough evidence: one reading only, an estimate, unreadable digits, an unclear picture, part of the scale or a quote line, or nothing shows that both readings mean the same chart |
| `legacy` | no | confirmed by an earlier version, whose rules or records were weaker |

"Confirmed" means that two AI models agree under these rules. It is not a guarantee. The two models come from the same company and see the same picture, so their mistakes are not independent: both can make the same one.

## `charts.jsonl`

| Field | Meaning |
|---|---|
| `schema` | version of this format, now 3 |
| `chart_id` | image hash (16 characters) and the chart's place in the picture |
| `email_id`, `email_time_utc`, `email_subject` | the email this line is about |
| `image`, `image_sha256` | the file in `workspace/images/` and the hash of its original content |
| `repeat` | the same picture was read with another email |
| `symbol`, `timeframe`, `chart_date`, `source`, `shows`, `first_year`, `last_year`, `direction` | what the chart is |
| `match` | whether both readings describe this chart, and if not, why; `titles`, the printed title as each copied it; `by`, if the numbers settled it although the titles are worded differently |
| `metadata` | for each fact about the chart: its status and what each reading said |
| `levels` | the numbers; see below |
| `written_notes`, `indicators`, `uncertain`, `arithmetic` | text on the chart, studies, doubts, and what the arithmetic check found |
| `cross_checked` | numbers that passed a second look, if any |
| `sender_says`, `sender_says_readings` | what the email said about the chart, and both models' versions of it; blank for repeats |
| `email_text_excerpt` | for repeats, the start of that email's own text, copied without AI |
| `presence` | whether both readings found a chart |
| `provenance` | email read with, the models that answered (`models`, `""` if unknown) and the names that were asked for (`models_requested`), the names an unfinished 0.2 had recorded (`models_recorded_before`, see [below](#older-workspaces)), Claude Code version, tool version, settings and prompt codes, time, second look, and where the original readings are |

Each entry of `levels` has `id`, `value`, `what` (the reader's words), `role` (the kind of label), `status`, `sure` (true if confirmed, kept for older programs) and `evidence`: every step that led to the status, with both original readings, the arithmetic, and each model's answer about the real number and its altered copies. After a footnote check, `enlarged` has what each model read in the enlarged label, and `pixels` how many raised and full-size characters were counted in it.

`charts.jsonl` can be worked out again from `workspace/reads.jsonl`, which keeps the original answers under `raw`. IDs stay the same unless an image is read again.

## Workspace files

`emails.jsonl`, `sorted.jsonl`, `reads.jsonl`, `partial.jsonl` (each single reading, saved the moment it is finished), `problems.jsonl`, `checks.jsonl` and `runs.jsonl` only ever grow; the last line about an image counts. `workspace.json` holds a salted code of the Gmail address and the search used. A `.gitignore` keeps the folder out of any repository around it.

## Older workspaces

A workspace made before 0.2 works as it is, and its files are not rewritten. Two things change in the results: numbers it had confirmed are listed as `legacy`, and images it had skipped as too small are looked at again.

Unfinished versions of 0.2 wrote format 2. Some of them (such as commit `860d0cd`) saved the model that a session began with, but not which model gave each answer. Those records are used as they are, with nothing sent to Claude again:

- The answering models stay blank, and the old names are kept apart. Nothing is guessed.
- What they had confirmed is listed as `legacy`. Other statuses don't change.
- A picture they had only half finished is completed from its saved answers, but its numbers can't be confirmed.

Records of format 2 that do name the answering models count in full. New records have format 3, where a missing name is damage.
