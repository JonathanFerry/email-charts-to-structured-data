# Benchmark results

All of these come from drawn charts with made-up numbers. No email or real chart is involved. The kind is in each file (`"kind"`).

| File | Kind | Made with |
|---|---|---|
| `simulated-holdout.json` | simulation, no model asked | `python -m benchmark.run --split holdout --compare bdb8981 --json FILE` |
| `simulated-dev.json` | simulation, no model asked | `python -m benchmark.run --split dev --compare bdb8981 --json FILE` |

Each file names the commit, checksums of the program and of the holdout set, and every measure with its interval. `bdb8981` is version 0.1. The same commit gives the same numbers again. How to read them: [validation](../../docs/validation.md).
