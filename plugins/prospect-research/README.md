# prospect-research

Research one prospective donor from public sources and produce a Word profile in which
every statement carries its source.

| Piece | What it does |
|---|---|
| [`prospect-research` skill](skills/prospect-research/SKILL.md) | The workflow Claude follows: confirm identity, research, write the profile as data, check it, generate the document, hand it over. |
| `scripts/check_profile.py` | Fails a profile with an unsourced claim, an unattributed money figure, low identity confidence, a claim confirmed only by aggregator pages, or a street address, date of birth, contact detail or detail about a child. Warns about health, politics, religion and thin or stale sourcing. |
| `scripts/generate_profile.js` | Writes the Word document. Runs the checker first and writes nothing if it fails. |
| [`references/research-guidelines.md`](skills/prospect-research/references/research-guidelines.md) | What belongs in a profile and what never does. Edit it to match your organization's policy. |

## Before your team uses it

- **Decide whether you may.** Researching individuals is regulated in many places. The
  person who owns data protection at your organization should approve the use, the
  guidelines and the retention period.
- **Set your cause areas.** The skill asks for the organization's name and cause areas, or
  takes them from the profile file.
- **Keep a person in the loop.** The checker reads text. It cannot tell whether a source
  says what the profile claims, or whether it describes the right person.

## Requirements

Python 3.10 or later for the checker. Node.js and the `docx` package for the document:
run `npm install` once in `skills/prospect-research/scripts`. Claude needs web search to
do the research.
