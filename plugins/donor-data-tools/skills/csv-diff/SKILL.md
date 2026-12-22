---
name: csv-diff
description: Compare two exports of the same report (e.g. last month vs. this month) and see what's new, dropped, and changed — use when reconciling a monthly Salesforce or warehouse pull against the prior month's.
---

# csv-diff

Matches rows on one or more `--key` columns and prints a summary of added / dropped /
changed / unchanged rows, writing a changelog CSV alongside it.

```bash
python3 diff.py last_month.csv this_month.csv --key "Donor ID"
```

Other useful forms: `--key "Id,FY"` for a composite key, `--ignore "Last Modified"` to skip
noisy columns, `--only "Amount,Stage"` to restrict the comparison, `-o changes.csv` to name
the output. See `README.md` for details. Tests: `python3 -m pytest tests -q`.
