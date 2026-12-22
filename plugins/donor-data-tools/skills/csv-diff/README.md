# Monthly CSV Diff

Compare two exports of the same report (e.g. last month vs. this month) and see what's new, dropped, and changed. Pure Python standard library; runs locally.

## Use it
```
python3 diff.py last_month.csv this_month.csv --key "Donor ID"
python3 diff.py old.csv new.csv --key "Id,FY"          # composite key
python3 diff.py old.csv new.csv --key Id --ignore "Last Modified"
python3 diff.py old.csv new.csv --key Id --only "Amount,Stage"
python3 diff.py old.csv new.csv --key Id -o changes.csv
```
- Matches rows on `--key` (one or more columns), order-independent.
- Prints a summary (added / dropped / changed / unchanged, plus any columns added or removed) and writes a **changelog CSV** (default `<new>_changes.csv`): one row per added/dropped key and per changed field — `change_type, key, column, old_value, new_value`.
- `--ignore` skips noisy columns (e.g. timestamps); `--only` restricts the comparison to listed columns. Duplicate keys are flagged (last row used).

## Tests
From this folder (with `pytest` installed): `python3 -m pytest tests/ -v`
