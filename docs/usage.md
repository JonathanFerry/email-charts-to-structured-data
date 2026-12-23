# Usage

## Commands

| Command | What it does | Sends to Claude |
|---|---|---|
| `email-charts` or `run` | fetch, sort, read, report | yes |
| `plan` | shows what the next run would send; changes nothing | no |
| `fetch` | saves new emails from Gmail | no |
| `sort` | separates charts from other images | yes |
| `read` | reads waiting images, newest first | yes |
| `check` | reads a random sample again and compares | yes |
| `report` | writes the results again from saved records | no |
| `repair` | moves damaged lines out of the workspace files | no |

Options: `--config FILE`; `--limit N` (emails to fetch, or images to read or check); `--seed N` (with `check`: the same seed picks the same sample, as long as the same images are waiting to be checked); `--version`.

## Settings

`senders` (addresses or domains), `after` (a date) and `workspace` (a folder) are at the top of `config.toml`. The rest goes under `[reader]`:

| Setting | Default | Meaning |
|---|---|---|
| `send_to_claude` | `false` | your permission to send images, and email text, to Claude |
| `send_email_text` | `true` | also send the subject and up to 4,000 characters of text, without links and email addresses |
| `sort_model` | `haiku` | looks at thumbnails, 20 per request |
| `read_model` | `opus` | first reading |
| `second_model` | `sonnet` | second reading; must be another model. `""` reads once, and then nothing is ever confirmed |
| `max_reads` | 25 | most images read in one run |
| `parallel` | 3 | requests at the same time, up to 8 |

Reading an image takes two requests, plus up to two for a second look. A passing failure is tried up to three times.

## Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | done | |
| 1 | some items failed, or an image file is missing or locked | run again; they are tried again |
| 2 | wrong command or `config.toml` | fix what the message names |
| 3 | sign-in, permission or Claude Code isolation | follow the message |
| 4 | usage limit, or a service that keeps failing | run again later |
| 5 | workspace locked, damaged, or from another account | see below |
| 70 | a bug | `EMAIL_CHARTS_DEBUG=1` shows details, which may quote your email |
| 130 | stopped with Ctrl-C | run again; finished work is kept |

## When something goes wrong

**A run was cut off.** Run it again. Every reading is saved the moment it is finished, each of the two on its own, so at most the requests under way are repeated.

**"damaged at line N".** A line in a workspace file can't be read, or lacks something that later steps need: every field, status and count is checked, and a confirmed number must have its evidence. The tool checks its own lines the same way before saving them. It stops rather than skip the line silently. Restore the file from a backup, or run `email-charts repair`: it moves such lines to a `.recovered` file next to it, and the next run does their work again. A damaged `workspace.json` is set aside too, and the next fetch checks the account against the saved emails. A last line cut off by a crash is handled on its own, in the same way.

**"a different Gmail account".** One workspace holds one account. Use another `workspace` folder for the other account.

**Images "failed, will be tried again".** They are tried on every run, after the others. `workspace/problems.jsonl` has the reasons. If only the second look failed, the chart is already in the results and just that step is repeated.

**A picture file is missing or damaged.** The next `fetch` or run downloads its email again.

**Images "not started yet".** Nothing went wrong: `max_reads` or `--limit` left them for a later run, which is no failure (exit code 0). The last line of a run, `SUMMARY.md` and `run.json` count them apart from images with a problem.

**You changed the senders or the start date.** Emails already saved stay in the results. For a clean start, use a new workspace folder.

## Checking repeatability

`check` reads images again from scratch and compares chart by chart. It prints this run and all runs so far separately, with the sample and its seed. Each image is checked once. For images first read by an earlier version, or by a model that was not named, it compares the numbers but not which were confirmed, because that word meant less then. Checks by earlier versions are not counted in the total. Compared are a chart's symbol, timeframe, date, source, description, years and direction, and its numbers with their kind of label. Not compared: notes, indicators, what the sender says, and remarks on what was unclear. If two results name different charts, or several that can't be told apart, nothing on them counts as agreeing. Agreement shows how repeatable the readings are. It is not accuracy: two readings can make the same mistake.
