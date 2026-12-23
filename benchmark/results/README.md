# Benchmark results

All of these come from drawn charts with made-up numbers. No email or real chart is involved. The kind is in each file (`"kind"`).

| File | Kind | Made with |
|---|---|---|
| `simulated-holdout.json` | simulation, no model asked | `python -m benchmark.run --split holdout --compare bdb8981 --json FILE` |
| `simulated-dev.json` | simulation, no model asked | `python -m benchmark.run --split dev --compare bdb8981 --json FILE` |
| `live-holdout.json` | live, Claude's readings | `python -m benchmark.run --split holdout --live --folder FOLDER --json FILE --yes-use-my-claude-account` |
| `live-dev.json` | live, Claude's readings | the same with `--split dev` |
| `live-holdout-answers.json`, `live-dev-answers.json` | the two readings of each picture in those runs | copied from the run's saved answers |

`tests/test_published_results.py` works out the live numbers again from the answers.

Each result file names the commit, checksums of the program and of the holdout set, and every measure with its interval. `bdb8981` is version 0.1. A simulation gives the same numbers again; a live run needs a Claude account and can differ. How to read them: [validation](../../docs/validation.md).
