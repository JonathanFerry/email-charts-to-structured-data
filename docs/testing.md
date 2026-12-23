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

## What the tests can't show

How well Claude reads charts ([validation](validation.md)), and changes at Google or in Claude Code. If Claude Code changes its start-up report, the tool refuses to run rather than guess.

## Review

Before release, separate reviewers (AI, working only from the code and the requirements) tried to break the new version. Three rounds reproduced 50 findings: values that only look alike (`1.5M` and `1.5B`), different series with a shared word (`CPI (US)` and `PPI (US)`), second looks on charts whose identity was in doubt, digits that rounding leaves open, blocked runs, and gaps in the tests, shown by breaking the code on purpose. All were fixed, with tests: see `test_robustness.py`, `test_merge.Names`, `test_values_that_only_look_alike` and `test_crosscheck.WhichChart`.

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
