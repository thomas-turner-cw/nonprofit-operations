# donor-analytics

Fundraising analytics from plain files, with definitions written down and tests that
check the arithmetic.

| Skill | What it does |
|---|---|
| [`donor-file-health`](skills/donor-file-health/SKILL.md) | Reads a gift table and reports donors, revenue, lifecycle categories and stages, retention (donor, dollar, first-year, repeat, recurring), quick ratio, a revenue bridge, cohort retention, first-to-second gift conversion, giving levels and concentration. Handles fiscal years and a year in progress. |

## Example

```bash
python3 scripts/make_synthetic_donors.py --out demo          # from the repository root
python3 plugins/donor-analytics/skills/donor-file-health/file_health.py demo/gifts.csv
```

Or, in Claude Code with the plugin installed: "How healthy is the donor file in
gifts.csv? Our fiscal year starts in July."

## Requirements

Python 3.10 or later. No packages to install.
