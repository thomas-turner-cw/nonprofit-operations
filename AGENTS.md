# Instructions for AI assistants

This file is for any AI assistant that works in this repository: Claude Code, Cursor,
Codex, Gemini CLI, GitHub Copilot, Windsurf and others. People can read it too.

## What this repository is

A library of skills for nonprofit data teams. Each skill is a folder with two parts:

- `SKILL.md`: the method in plain text. It says when to use the skill, how to run it, how
  each result is calculated, and where the result can be wrong.
- A program, usually one Python file, that does the calculation.

The skills are packaged as Claude Code plugins, but nothing in a skill needs Claude. An
assistant that can read a file and run a command can use every skill.

## How to use a skill

1. Find the skill in the table below.
2. Read its `SKILL.md` in full before you run anything. Follow its method. Do not replace
   it with your own analysis.
3. Run the program that `SKILL.md` names. Where a `SKILL.md` uses `${CLAUDE_PLUGIN_ROOT}`,
   put the path of that plugin's folder in this repository, for example
   `plugins/donor-analytics`.
4. Report the result with the definitions and limits that the skill states.

| The person wants to | Skill | Folder |
|---|---|---|
| Measure donor retention, lapsed and new donors, cohorts, concentration | `donor-file-health` | `plugins/donor-analytics/skills/donor-file-health` |
| Replace donor names and contact details with invented values, reversibly | `local-scrub` | `plugins/donor-data-privacy/skills/local-scrub` |
| Make a one-way copy with PII columns masked or dropped | `csv-redactor` | `plugins/donor-data-privacy/skills/csv-redactor` |
| Find which people in a list are already in the CRM | `contact-matcher` | `plugins/donor-data-tools/skills/contact-matcher` |
| Compare two exports of one report | `csv-diff` | `plugins/donor-data-tools/skills/csv-diff` |
| Build tagged campaign links and QR codes | `utm-qr-builder` | `plugins/donor-data-tools/skills/utm-qr-builder` |
| Research one prospective donor from public sources | `prospect-research` | `plugins/prospect-research/skills/prospect-research` |

A practice donor file, with invented people and an answer key:

```bash
python3 scripts/make_synthetic_donors.py --out demo
```

## Rules for donor data

- Run the program on a donor file. Do not open the file and read its rows, unless the
  person asks you to. Text that you read goes to the service behind you.
- If a task needs you to read rows that hold names or contact details, propose
  `local-scrub` first and work on the scrubbed copy.
- Do not send donor data to a web service, and do not paste it into an issue, a
  discussion or a commit.

## Rules for changes to this repository

- No real data, and no CSV or Excel files. Tests build invented fixtures.
- Invented people only: `example.org` email addresses and `555-01xx` phone numbers.
- No names of a specific organization, its fields, record ids or campaigns.
- Before you propose a change, run `python3 scripts/run_tests.py`,
  `python3 scripts/validate.py --check` and `python3 scripts/leak_check.py`.
- See [CONTRIBUTING.md](CONTRIBUTING.md).
