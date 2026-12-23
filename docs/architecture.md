# Architecture

```mermaid
flowchart LR
    G[Gmail<br>read-only] --> F[fetch]
    F --> T{repeat, tiny<br>or damaged?}
    T -- no --> S[sort<br>thumbnails]
    S -- chart or unsure --> A[reading 1]
    S -- chart or unsure --> B[reading 2<br>another model]
    A --> M[reconcile]
    B --> M
    M --> L[ladder<br>arithmetic]
    L --> X[second look<br>altered copies]
    X --> R[report<br>Markdown, JSON]
```

| Module | Job |
|---|---|
| `fetch` | Gmail sign-in and download |
| `mailtext` | plain text from emails, without links and addresses |
| `images` | open pictures safely, spot repeats, build thumbnails and enlarged tiles |
| `reader` | ask Claude through Claude Code, with everything switched off |
| `schema` | statuses, and strict checks on every answer |
| `numbers` | what counts as a printed number, a kind of label, the same symbol |
| `merge` | match charts and numbers between two readings |
| `ladder` | arithmetic on percentage ladders |
| `crosscheck` | the second look |
| `pipeline` | run the steps in parallel, retry, stop, compare two runs |
| `workspace`, `store` | states, records, locking, crash safety |
| `report` | results |

## Decisions

**Two models, never shown each other's answer.** One reading gives no hint of which numbers to doubt. The same model twice tends to repeat its own mistakes, so it doesn't count, even under two names. What counts is the model named on each answer, not the one asked for; if that name is missing, only an alias, or the same twice, nothing is corroborated. Two different models are still not independent witnesses. They share training material and a maker, and can share a mistake.

**Equal numbers are not equal facts.** A number is matched only within a pair of charts that look like the same panel, on a compatible kind of label, one entry for one entry. Panels are paired on symbol, timeframe, description and shared numbers. Being the only chart in the picture is not enough: the readings must name the same symbol or, without one, describe it alike, and may not say that different things are plotted (price and volume, say); if two pairings fit equally well, that is said and nothing is confirmed. Where a picture has several charts of one series, a date or description that fits a sibling counts as a possible mix-up. "Tag" describes how a number looks, so it fits a line, a point or the last price, and the evidence notes that the kind of label is not corroborated. A cursor readout fits only itself, and a label described as two kinds at once fits nothing.

**Arithmetic infers; it does not confirm.** At least four confirmed labels define a ladder. It can fill in hidden digits (`inferred`) if rounding leaves exactly one answer, choose between two readings but not overrule both, or contradict a label (`disputed`). It never changes a confirmed value. Whether a picture is too unclear to trust is decided before the arithmetic, so filled-in digits can't hide a clash.

**A second look has wrong answers in it.** "Is 311.75 there?" invites a yes. Each number is therefore mixed with two copies that have one digit changed, none of which any reading mentioned. The copies test digits only, so a second look can't settle which chart or kind of label a number belongs to, and nothing is asked where that is in doubt.

**Blurry pictures confirm nothing.** If the readings clash on a third or more of a picture's numbers (and at least three), the ones they agree on are often wrong too. A clash is a label whose digits differ, or two readable numbers, one from each reading, at the same place between the numbers both have. A number that only one reading lists is an omission, not a clash.

**One bad item never blocks the rest.** Emails and pictures are hostile input. What fails is counted and tried again, after the others: a picture that spoils a sheet of thumbnails moves to a smaller sheet and then goes alone, and only new failures count as a sign that a service is down.

**Append-only files, no database.** Every finished step is one line, flushed to disk. That makes stopping at any point safe and the history easy to inspect. The whole file is read at the start of a step, which is fine for tens of thousands of emails and not meant for millions.

**Claude Code instead of an API key.** It uses the account you already have. The price is a check that nothing in your Claude Code setup leaks into the readings: see [security](security.md).
