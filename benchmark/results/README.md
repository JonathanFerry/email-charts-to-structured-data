# Benchmark results

No email is involved. The `external` files are about real published charts, all others about drawn charts with made-up numbers. The kind is in each file (`"kind"`).

| File | Kind | Made with |
|---|---|---|
| `simulated-holdout.json` | simulation, no model asked | `python -m benchmark.run --split holdout --compare bdb8981 --json FILE` |
| `simulated-dev.json` | simulation, no model asked | `python -m benchmark.run --split dev --compare bdb8981 --json FILE` |
| `live-holdout.json` | live, Claude's readings | `python -m benchmark.run --split holdout --live --folder FOLDER --json FILE --yes-use-my-claude-account` |
| `live-dev.json` | live, Claude's readings | the same with `--split dev` |
| `live-holdout-answers.json`, `live-dev-answers.json` | the two readings of each picture in those runs | copied from the run's saved answers |
| `external.json` | live, Claude's readings of public domain charts | `python -m benchmark.external --live PICTURES --json FILE --answers FILE --yes-use-my-claude-account` |
| `external-answers.json` | both readings and the result for each picture in that run | the same; shortened to what is scored |
| `external2.json`, `external2-answers.json` | the same for the second set, of three publishers | `python -m benchmark.external2` with the same options |
| `external3-old-answers.json`, `external3-new-answers.json` | live: the readings and results of version 0.2.2 and of the version after it on the third set | `python -m benchmark.external3 --live PICTURES --as old` and `--as new` |
| `external3.json` | both scored, and compared | `python -m benchmark.external3 --compare` |

`tests/test_published_results.py` works out the live numbers again from the answers, and `tests/test_external.py`, `test_external2.py` and `test_external3.py` the external ones.

Each result file names the commit, checksums of the program and of the holdout set, and every measure with its interval. `bdb8981` is version 0.1. A simulation gives the same numbers again; a live run needs a Claude account and can differ. How to read them: [validation](../../docs/validation.md).
