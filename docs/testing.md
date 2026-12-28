# Testing

```bash
pip install -e '.[dev]'
python -m unittest                                    # everything, under a minute
coverage run -m unittest && coverage report           # with branch coverage
```

No test needs an account, a sign-in or the network. Gmail and Claude are replaced by stand-ins at the edge; everything between them is the real program.

## Strategy

- **Rules** (matching, arithmetic, second look): small examples, mostly of what must *not* be confirmed.
- **Files and recovery:** real files in temporary folders, cut off at every possible byte, damaged, locked, or failing to write.
- **Whole runs:** made-up emails through every step, with failures injected: bad answers, timeouts, usage limits, missing pictures, interruptions.
- **Hostile input:** emails that try to add links, HTML, instructions or list entries. The Markdown is checked with a real renderer.
- **Privacy:** what is sent, what is printed, and that nothing is sent before permission and the isolation check.
- **The documentation itself:** the demo's output must equal the one shown, and the example settings must load.
- **The benchmark:** its scoring has tests of its own, and the simulated development set has a floor for correctness *and* for how much is confirmed, so one can't be bought with the other.

CI also checks lint, types, the lowest supported dependency versions, known vulnerabilities, the built package in a clean environment, the tests from the source distribution, and that no version of any file holds private data.

| Kind | Files |
|---|---|
| One rule or module at a time | `test_merge`, `test_ladder`, `test_crosscheck`, `test_schema`, `test_images`, `test_store` |
| Whole steps, with stand-ins for Gmail and Claude | `test_fetch`, `test_reader`, `test_pipeline`, `test_report`, `test_cli` |
| Hostile input, damage and recovery | `test_robustness` |
| Demo, benchmark and leak guard | `test_demo_and_benchmark` |
| The external sets: their locks, choice, scoring and published numbers | `test_external`, `test_external2`, `test_external3` |
| Raised footnotes: the pixel search, the enlarged label, forged or missing answers | `test_raised_footnotes` |
| One title in two wordings, and two charts that only look like one | `test_chart_identity` |
| One test or more for every finding of the second and third audit | `test_audit_regressions`, `test_final_audit` |

## What the tests can't show

How well Claude reads charts ([validation](validation.md)), and changes at Google or in Claude Code. If Claude Code changes its start-up report, the tool refuses to run rather than guess.

## Defects found by the external validation

Found by the [external validation](external-validation.md) of 0.2 and fixed after 0.2.1. The tests are in `test_footnotes_and_titles.py`.

| Defect | Cause | Tests |
|---|---|---|
| 6.9 with the footnotes 5 and 6 was confirmed as `5,66.9` | the second look changes digits, so it can't tell a footnote from one | `Footnotes` |
| `¹30.9` and `30.9` did not match | raised digits counted as unreadable | `Footnotes` |
| Different figures of one report counted as one chart if their titles share most words | two whole titles were compared like symbols | `Titles` |
| Charts with long titles counted as different | only the two names were compared, and one reader had put the title in the description | `Titles` |

To look for charts that the title rule mixes up, it was tried on the titles of all 309 figures in the NCHS archive, on every ordered pair of different figures from one report:

| Titles | Pairs | Taken for one chart: 0.2.1 | Now |
|---|---|---|---|
| both in full | 1006 | 140 | 0 |
| one without place and dates | 1006 | 98 | 4 |

So the old rule was also too loose, which the external validation had not shown. The 4 involve a title of three words ("Induction of labor rate"), which is compared like a symbol. This is no blind test either: the rule was improved with it.

What is left:

- If both readings make the same mistake, 158.2 for 58.2, the readings alone don't show it. In the [second external validation](external-validation-2.md) this gave 6 wrong confirmations, all on one chart. Since then the pixels are searched for raised marks; what the search misses can still be confirmed. The tests are in `test_raised_footnotes.py`.
- Where one reading has only 158.2 and the other only 58.2, both stay open, also if both are printed.
- A title that a reader rewords freely is still not recognised, so its numbers stay unconfirmed: 134 of 617 in the second validation.
- Words that one reading adds to a value, such as `100% (Croatia)`, keep it unconfirmed.

The second validation also found a crash, fixed in 0.2.2: a value confirmed with its footnote mark in both readings (`¹10.7`) could not be saved, and that stopped the whole run. The tests are in `Saving`. The earlier tests had checked how readings are combined, but not that such a result can be saved.
- Pictures not used to develop these rules have not been tried. That takes a new blind set.

## Review

Before release, separate reviewers (AI, working only from the code and the requirements) tried to break the new version. Four rounds reproduced 58 findings: values that only look alike (`1.5M` and `1.5B`), different series with a shared word (`CPI (US)` and `PPI (US)`), second looks on charts whose identity was in doubt, digits that rounding leaves open, blocked runs, and gaps in the tests, shown by breaking the code on purpose. All were fixed, with tests: see `test_robustness.py`, `test_merge.Names`, `test_values_that_only_look_alike` and `test_crosscheck.WhichChart`.

A second audit then looked at the result, and three more reviewers at the repairs. A third audit found three more. Those findings are in the first two tables below.

## Defects found by the third audit

Each was reproduced first, and its tests fail on the version before (`3abe249`). All are in `test_final_audit.py`.

| Defect | Cause | Tests |
|---|---|---|
| "2-day returns" and "2-year returns" with the same number confirmed each other | spans of time were compared without their unit | `Spans` |
| Sorting got credit for a true chart that it had left out as too small | every result except "not a chart" counted as passed on | `Sorting`, `SortingInARun` |
| A workspace of commit `860d0cd` was reported as damaged | new fields became required without a new format number | `PreviewRecords` |

The records for the last one were written by the code of `860d0cd` itself, on made-up pictures: [how](../tests/fixtures/make_preview.py).

A separate reviewer (AI) then tried to break the repairs, twice, and reproduced 17 findings, among them spans written as "YoY" or "Nasdaq 10 day", and averages on price charts that were taken for a difference. 16 were fixed, each with tests. What is left errs on the safe side, or is rare:

- Trading days are not converted: "5-day" and "1-week returns", or "252-day" and "1-year volatility", count as different, so a number is left unconfirmed.
- A maturity that is only in the symbol (`US10Y`) is not compared with the description.
- An unknown spelling of a unit ("2-dy") is not seen as a span.

## Defects found by the second audit

Each was reproduced first. All tests are in `test_audit_regressions.py`.

| Defect | Cause | Tests |
|---|---|---|
| One model could confirm itself: under two names, or when the answer didn't say which model it was | the name that was asked for stood in for the one that answered | `ModelIdentity` |
| `check` counted numbers of charts not known to be the same as agreement | it matched less strictly than the reading step | `Repeatability` |
| A repeated chart earned credit twice, up to 12 right facts of 6 | charts were not paired one to one | `Scoring` |
| The simulated second look ignored chart and label | it searched the whole picture | `test_the_simulated_second_look_asks_where_the_number_is` |
| `EUR USD` matched `USD EUR`, and `S&P 500 (SPX)` matched `S&P 500 (SPY)` | names were compared as sets of words | `Matching` |
| Numbers on the scale and lines of quotes were confirmed as marks | the reader's description was not checked for them | `Matching` |
| "Cursor and last price" matched either one | a mixed description counted as unknown | `Matching` |
| Charts without a name were matched on almost nothing, and price matched a price ratio | descriptions were not compared for what they show | `Matching` |
| Badly blurred pictures were not flagged when all numbers differed | only numbers at matching places were compared | `Matching` |
| A second look could mean another panel in the same picture | the question names only symbol and bar size | `SecondLook` |
| A second look at 17 or more numbers never finished | the limit for an answer didn't grow with the question | `LongAndOdd` |
| An email with an endless picture type stopped every run | it became part of a file name | `LongAndOdd` |
| Damaged records were accepted and crashed a later step, or claimed more than their evidence | only some fields were checked | `Records` |
| `sort` ended with 0 when pictures could not be sorted, and the summary could disagree with the exit code | not counted as failures | `ExitCodes` |

## Defects found in 0.1

Each was reproduced first. The tests are in `tests/`.

| Defect | Cause | Test |
|---|---|---|
| The same number on two different charts confirmed itself | numbers were looked up anywhere in the picture | `test_merge.SameNumberIsNotSameFact` |
| One entry confirmed several | a set was compared, not a count | `test_one_occurrence_vouches_for_one` |
| A cursor readout confirmed a price line | the kind of label was only written down | `test_different_kinds_of_label` |
| Panels in another order were matched wrongly or lost | matching by position | `test_merge.Panels` |
| "Chart" against "no chart" went unmentioned | the empty reading was dropped | `test_chart_or_no_chart_is_flagged_both_ways` |
| Disagreement on symbol, timeframe or years was not mentioned | only some facts were compared | `test_every_disagreement_is_noted` |
| A single reading, `~40` or a word could be confirmed | no check of what a printed number is | `test_merge.NeverConfirmed` |
| Arithmetic trusted unconfirmed labels | any two consistent labels defined a ladder | `test_ladder.Anchors` |
| A label contradicting the arithmetic stayed confirmed | only a note was added | `test_ladder.Contradictions` |
| Rounding could change a digit that had been read | the computed price replaced the label | `test_rounding_never_overrides_a_digit_that_was_read` |
| Filled-in digits hid that a picture was too unclear | the check ran after the arithmetic | `test_a_picture_is_judged_before_arithmetic_fills_anything_in` |
| Altered copies could equal another real number | only the asked number was avoided | `test_crosscheck.AlteredCopies` |
| Swapped values on two charts scored as perfect agreement | all numbers went into one bag | `test_swapped_values_are_not_perfect_agreement` |
| Duplicate or missing answers were accepted | later ones overwrote earlier ones | `test_schema.NumberedAnswers` |
| Wrong types in `config.toml` or an answer crashed later | no strict check | `test_schema.Config`, `test_schema.Readings` |
| Unusual digits crashed the second look | `isdigit` accepts more than 0 to 9 | `test_unusual_digits_do_not_crash` |
| Damage inside a file was skipped silently | every bad line was treated as a cut-off one | `test_damage_in_the_middle_stops_and_names_the_line` |
| A line cut inside a character stopped all later runs | decoding came before the check | `test_every_possible_cut_loses_at_most_the_last_row` |
| Two runs could mix their files | no lock | `test_one_run_at_a_time_and_a_crash_frees_the_lock` |
| A first reading was paid for again after a failure | saved only when both were done | `test_a_first_reading_is_kept_when_the_second_fails` |
| Wide, low charts were thrown away | the shorter side alone decided | `test_wide_strips_are_kept_and_spacers_are_not` |
| Missing, skipped and unreadable pictures looked alike | one state for all | `test_problem_pictures_get_their_own_state`, `test_the_counts_add_up` |
| Another Gmail account could be mixed in | never checked | `test_fetch.Accounts` |
| Claude Code's automatic memory was on | not known to exist | `test_nothing_is_switched_on` |
| An attachment could start Ghostscript | any format Pillow knows was opened | `test_only_picture_formats_are_opened` |
| Damaged pictures could stop every run | only some errors were expected | `test_any_failure_inside_the_library_is_that_picture_s_problem` |
| A malformed email blocked the ones after it | treated as Gmail being down | `test_malformed_emails_do_not_block_the_rest` |
| One picture could make its whole sheet fail for ever | the same sheet was tried again | `test_one_picture_that_spoils_a_sheet_ends_up_alone` |
| Long hostile text could hang a run | search patterns that slow down with length | `test_long_hostile_text_takes_no_time` |
| Results didn't say which version or settings made them | not recorded | `test_every_number_can_be_traced` |
