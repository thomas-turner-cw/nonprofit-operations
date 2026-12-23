# Contributing

Contributions are welcome from anyone who works with nonprofit data. Everyone who takes
part follows the [code of conduct](CODE_OF_CONDUCT.md).

## What belongs here

- Tools that a data, operations or analytics person at a nonprofit would use.
- Code that runs locally and has tests.
- Skills that state their limits plainly.

Written guidance with no code is better placed in a general nonprofit skills library.

## Rules for data

1. **No real data, ever.** No donor, prospect, staff or partner records, even in a test.
2. **Tests build their own fixtures** in a temporary folder. Do not commit CSV or Excel
   files; `.gitignore` blocks them.
3. **Invented people only.** Use made-up names, `example.org` / `example.com` /
   `example.net` email addresses and `555-01xx` phone numbers. Do not use public figures
   or real brands.
4. **No organization-specific values.** Field names, record ids, campaign names and
   thresholds go in configuration with neutral defaults.

CI runs `scripts/leak_check.py`, which fails on data files, non-example email addresses,
Salesforce record ids and real-looking phone numbers.

## Add a skill

1. Copy `plugins/starter` or add a folder under an existing plugin's `skills/`.
2. Write `SKILL.md`. The `description` in its frontmatter decides when Claude uses the
   skill, so write it as trigger conditions.
3. Add tests in a `tests/` folder next to the code.
4. Register a new plugin in `.claude-plugin/marketplace.json`.
5. Bump the plugin's `version` in its `plugin.json` and in the marketplace file. Users
   only receive changes when the version changes.

## Check your change

```bash
pip install -r requirements-dev.txt
python3 scripts/run_tests.py          # every skill's test suite
python3 scripts/validate.py --check   # score the flagship skills, rewrite VALIDATION.md
python3 scripts/leak_check.py         # data and PII guard
claude plugin validate .              # manifest and plugin structure
```

All four must pass before review. If `validate.py` changes `VALIDATION.md`, commit the
new file and say in the pull request why the numbers moved.

## Claims need measurements

A skill that says it finds, matches or removes something should say how often, on what,
and where it fails. Extend `scripts/make_synthetic_donors.py` with the hard cases and
their answer key, score the skill in `scripts/validate.py`, and put the limits in the
skill's `SKILL.md`. A lower honest number is better than a higher untested one.
