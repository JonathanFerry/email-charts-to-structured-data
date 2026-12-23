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
- A change to what counts as confirmed needs a line in the changelog.
