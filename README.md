# nonprofit-operations-analytics

AI skills for the people who run a nonprofit's data: revenue operations, development
operations and analytics teams. The skills are packaged as Claude Code plugins, and they
are built and tested with Claude Code. They also work with other AI assistants that can
read files and run programs. See [AGENTS.md](AGENTS.md).

Most public Claude resources for nonprofits are written guidance for fundraisers. This
repository holds working tools for the people behind the numbers. The calculations run on
your own machine, a privacy skill removes donor names before a file is shared, and each
flagship skill is measured against a test file with known answers.

## Why this repository exists

Each nonprofit collects data each day. A gift, a donor record, a program result: each one
is a fact about the mission. Many teams do not have the time or the staff to use these
facts well. A small team does the work of a large one. People make reports by hand.
Leaders make decisions without evidence, because the evidence is too slow to get.

AI tools change this. A person who can ask a clear question can now do analysis that once
needed a specialist. But a tool without a method gives fast answers that can be wrong. A
skill is a method that is written down. It tells Claude how to do a task correctly, with
the definitions, the checks and the limits included. This repository holds such skills.

Donor trust is the second reason. Donors give us their names, their addresses and their
gift history. We must protect that data. For this reason, the code here runs on your own
computer, and several skills exist only to keep donor data private.

## Why nonprofits share their skills

All nonprofits have the same aim: to make the world a better place. Our missions are
different, but we do not compete on data methods. When one organization keeps more of its
donors, no other organization loses. A retention calculation is the same at a food bank,
a school and an animal shelter.

We also have the same problems. A method that helps one team can help many teams. When I
share a solution, another team can start from it and use its time on its mission. When
that team makes the solution better, my team learns too.

Some organizations have analysts and engineers. Many do not. Shared skills let each of us
help the others, as fellow collaborators in the same work. For this reason, this
repository is public and free. Take what helps you. Change it. Then share what you learn.

## Learn the skill. Do not only install it.

I lead a Data Academy for the staff at my organization. It is a monthly class for people
in all departments, and it does not require a technical background. The goal is not to
make each person a data scientist. The goal is confidence: each person can use data in
the work that they already do.

The Data Academy taught me three things. This repository follows them.

1. **Start where people are.** If you can make a spreadsheet, you can use these skills.
   No skill requires you to write code.
2. **Learn by doing real work.** People learn most when they use real data on a task that
   they must complete. Each skill does a real task. You can try each one on a practice
   file before you use your own data.
3. **Learn together.** People in different roles ask different questions, and all of them
   learn from the answers. Bring a colleague. Compare your results.

Do not use a skill that you do not understand. Each skill tells you what it does, how it
calculates a result, and where it can be wrong. Read that part. Ask Claude to explain a
step that is not clear. Check one result by hand. When you know why a number is correct,
you can explain it to your leadership and to your board.

A tool gives you an answer. A skill that you understand gives you judgment. Judgment
stays with you when the tool changes.

If a skill is wrong or not clear, tell me. If you make a skill better, send the change.
All of us learn that way.

## Flagship skills

| Skill | Plugin | What it does | Measured |
|---|---|---|---|
| [`donor-file-health`](plugins/donor-analytics/skills/donor-file-health/SKILL.md) | `donor-analytics` | Turns a gift table into donor retention, lifecycle categories, cohort retention, first-to-second gift conversion, quick ratio, a revenue bridge and concentration. Handles fiscal years and a year in progress, and says what the data cannot support. | Agrees donor by donor with a second implementation of the rules on a 16-year file |
| [`local-scrub`](plugins/donor-data-privacy/skills/local-scrub/SKILL.md) | `donor-data-privacy` | Replaces donor names, emails, phones, addresses and ids with stable invented values. Joins, dedupes and counts still work, names stay consistent across columns and files, and the change can be reversed. Includes a `--verify` step that proves no real value survived. | No real value left in 5,900 contacts; restores exactly |
| [`contact-matcher`](plugins/donor-data-tools/skills/contact-matcher/SKILL.md) | `donor-data-tools` | Finds which people in a messy outreach list are already in your CRM: by email, by name with nicknames, accents, "Last, First" and titles handled, and by near-miss spelling. Ambiguous matches are reported, never guessed. | 107 of 108 matches right; no known person missed |

The numbers, how they were produced and why to read them with care are in
[VALIDATION.md](VALIDATION.md).

## Also included

| Plugin | Skill or command | What it does |
|---|---|---|
| `donor-data-privacy` | `csv-redactor` | Masks, hashes or drops PII columns for a one-way copy that cannot be restored. |
| | `/recording-on`, `/recording-off`, `/recording-status` | Anonymizes on-screen output during a screen share or recording, then restores it. |
| `prospect-research` | [`prospect-research`](plugins/prospect-research/skills/prospect-research/SKILL.md) | Researches one prospective donor from public sources and writes a Word profile in which every statement carries its source. A checker blocks unsourced claims, unattributed money figures and personal details that do not belong. |
| `donor-data-tools` | `csv-diff` | Compares two exports of one report: rows added, dropped and changed. |
| | `utm-qr-builder` | Builds UTM-tagged links and QR codes from an approved vocabulary, offline. |
| `starter` | example skill and command | A template to copy when you build your own plugin. |

## Install

Not a developer, or not a Claude Code user? Follow the
[getting-started guide](docs/getting-started.md). It needs no code, and it works with
other AI assistants that can read files and run programs. [AGENTS.md](AGENTS.md) tells
an assistant where each skill is.

In a Claude Code session:

```
/plugin marketplace add thomas-turner-cw/nonprofit-operations-analytics
/plugin install donor-analytics@nonprofit-operations-analytics
/plugin install donor-data-privacy@nonprofit-operations-analytics
/plugin install donor-data-tools@nonprofit-operations-analytics
/plugin install prospect-research@nonprofit-operations-analytics
```

Then ask in plain language: "How healthy is the donor file in gifts.csv? Our fiscal year
starts in July." or "Make a copy of contacts.csv that I can share with a vendor."

To get new versions later:

```
/plugin marketplace update nonprofit-operations-analytics
```

## Try it without your own data

Every script also runs on its own. This builds an invented donor file and reports on it:

```bash
python3 scripts/make_synthetic_donors.py --out demo
python3 plugins/donor-analytics/skills/donor-file-health/file_health.py demo/gifts.csv
python3 plugins/donor-data-privacy/skills/local-scrub/scrub.py demo/contacts.csv --plan
```

The generator writes contacts, gifts and an outreach list, with the messiness real files
have: duplicate records, nicknames, misspellings, accented and hyphenated names, ZIP codes
that lost a leading zero, refunds, and names inside tribute messages. Everything in it is
invented.

## Requirements

- Python 3.10 or later. The skills use the standard library only, with one exception:
  `contact-matcher` needs `openpyxl`.
- The optional `--llm` layer of `local-scrub` needs a local [Ollama](https://ollama.com)
  install. Nothing else does.
- `utm-qr-builder` needs only a browser.
- `prospect-research` needs Node.js and the `docx` package to write the Word document, and
  web search for the research.

## Privacy

- Each skill's program runs on your computer. The program does not send your file to a
  service. `prospect-research` is the exception: it searches the web for public
  information about the person that you name.
- Your AI assistant reads what a program prints, and each file that it opens. That text
  goes to the company that provides the assistant, the same as a message that you type. A summary report has totals
  and percentages. A contact file has names. Scrub a file with `local-scrub` first, and
  ask the assistant to work on the scrubbed copy.
- Read your organization's policy on AI tools and donor data before you use real data.
  The [getting-started guide](docs/getting-started.md#before-you-use-real-donor-data)
  lists the steps.
- These tools reduce exposure. They are not a compliance control, and they do not replace
  your organization's data policy. Each skill's documentation lists its limits.
- A scrubbed file is pseudonymous, not anonymous. Read the limits in the `local-scrub`
  documentation before sharing one outside your organization.
- This repository contains no real donor data. Tests build their own invented fixtures, and
  CI blocks data files and real-looking contact details.

## How the skills are checked

```bash
pip install -r requirements-dev.txt
python3 scripts/run_tests.py          # every skill's unit tests
python3 scripts/validate.py --check   # score the flagship skills, rewrite VALIDATION.md
python3 scripts/leak_check.py         # no data files, real-looking emails, phones or ids
```

## What is planned

| Area | Contents |
|---|---|
| Analytics governance | A metric registry template, an analysis protocol, hash-pinned data snapshots and regression questions for metric definitions |
| Donor analytics | Segment breakdowns for file health (channel, giving level, recurring), duplicate-donor detection, and upgrade and downgrade analysis |
| CRM | Salesforce skills for nonprofits and worked analysis examples |

## Authors

Created by Thomas T. Turner II and charity: water.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). To report personal data or a secret found in this
repository, see [SECURITY.md](SECURITY.md).

## Licence

MIT. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
