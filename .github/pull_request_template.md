<!--
Thank you for sharing your work. Fill in what you can. A small change is welcome.
STOP before you continue: this page is public. Check that your change holds no real
donor data, names, emails, phone numbers, record ids or data files.
-->

## What does this change do?

<!-- One or two sentences in plain language. Which skill or page does it touch? -->

## Why is it needed?

<!-- The task or problem behind it. Link an issue or discussion if there is one: "Closes #12". -->

## How did you check it?

<!-- What you ran, and on what. Use the practice file from scripts/make_synthetic_donors.py, never real data. -->

## Data check

- [ ] This change holds no real donor, prospect, staff or partner data, and no CSV or Excel files.
- [ ] Every person in an example or a test is invented. Emails use `example.org`, `example.com` or `example.net`. Phone numbers use `555-01xx`.
- [ ] No names of a specific organization, its fields, record ids or campaigns. Those go in configuration with neutral defaults.

## Checks

Run these and tick each one that passes. If you cannot run one, say so below. A maintainer can help.

- [ ] `python3 scripts/run_tests.py`
- [ ] `python3 scripts/validate.py --check`
- [ ] `python3 scripts/leak_check.py`
- [ ] `claude plugin validate .`

## If you changed a skill

- [ ] The skill's `SKILL.md` says what the skill does, how it calculates a result, and where it can be wrong.
- [ ] New behavior has a test in the skill's `tests/` folder.
- [ ] The plugin `version` is higher in its `plugin.json` and in `.claude-plugin/marketplace.json`. Users only receive a change when the version changes.
- [ ] If `VALIDATION.md` changed, this pull request says why the numbers moved.

## Anything else a reviewer should know?

<!-- Limits, open questions, or parts you are not sure about. -->
