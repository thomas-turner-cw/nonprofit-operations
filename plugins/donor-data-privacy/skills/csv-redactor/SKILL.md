---
name: csv-redactor
description: Redact, hash or bucket named columns from a CSV before it leaves the laptop — use when sharing a Salesforce or warehouse export with anyone outside your team, or when a file has more columns than the recipient needs.
---

# csv-redactor

Drops, hashes or buckets columns from a CSV, writing a new file and leaving the original
untouched.

```bash
python3 redact.py donors.csv --columns "First Name,Last Name,Email" --keep City -o donors_redacted.csv --yes
```

`--yes` skips the interactive write confirmation — required for non-interactive/scripted
runs. See `README.md` for the full flag list (`--hash`, `--bucket`, `--salt`). Tests:
`python3 -m pytest tests -q`.
