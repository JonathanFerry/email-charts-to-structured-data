# Contributing

```bash
pip install -e '.[dev]'
python -m unittest                      # no account or network needed
ruff check . && ruff format --check . && mypy
python scripts/leak_guard.py
```

- Fix a bug by first adding a test that fails because of it.
- Never add real emails, charts, sign-ins or account names, not even in an issue. Draw charts with `benchmark/charts.py`.
- Don't tune anything on the holdout set (see [validation](docs/validation.md)). Changing it changes its checksum, and a test fails.
- The same goes for the external sets ([1](docs/external-validation.md), [2](docs/external-validation-2.md), [3](docs/external-validation-3.md)): never edit an answer or its scoring. All have been used, so a change made because of them needs a new set to prove it.
- A change to what counts as confirmed needs a line in the changelog.
