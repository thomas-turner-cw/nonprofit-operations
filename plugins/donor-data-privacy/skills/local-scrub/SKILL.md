---
name: local-scrub
description: "Use when donor, prospect, or contact data with real names, emails, phone numbers or street addresses needs to leave the laptop: sharing a CRM or wealth-screening export, pasting CRM rows into a cloud tool or spreadsheet, sending a file to a vendor or consultant, or preparing donor data for analysis outside your organization's systems. Also use to check whether a file that someone else scrubbed still contains real values."
---

# local-scrub

Pseudonymize donor PII in a CSV so the file can be shared, while keeping it useful
for analysis and fully reversible.

**Core principle: pseudonymize, don't redact.** `[REDACTED]` destroys the ability to
join, dedupe or count. A stable fake, where the same real value always maps to the
same fake value, keeps every relationship in the data and removes the identity.

Standard library only. Nothing is sent anywhere.

## The workflow

Run these four steps in order. Do not skip the first or the third.

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/local-scrub/scrub.py"

python3 "$S" in.csv --plan                  # 1. classify columns, scan contents, write nothing
python3 "$S" in.csv -o out.csv              # 2. scrub
python3 "$S" in.csv --verify out.csv        # 3. prove no real value survived
python3 "$S" out.csv -o back.csv --restore  # 4. later, reverse it
```

`${CLAUDE_PLUGIN_ROOT}` is set by Claude Code to this plugin's install directory.
Steps 2 and 3 must use the same column flags. Step 4 needs none: the column plan is
stored in the ledger.

### 1. `--plan`: read it before you scrub

The classifier matches column names, and column names mislead in both directions.
`--plan` prints what each column will become and then scans the values:

- a kept column that contains email addresses or phone numbers
- a kept column whose values look like people's names
- a column about to be pseudonymized whose values are flags or numbers. On a
  wealth-screening file, `Boat Owner` and `Plane Owner` are booleans, not people, and
  scrubbing them destroys what makes the file useful. The built-in rules already
  leave those alone; the scan catches the ones the rules do not know.

Fix what it reports with `--keep-cols`, `--drop-cols`, `--person-cols` and
`--text-cols`. Show the user the plan and the warnings before going on.

### 2. Scrub

| Column kind | What happens | Reversible |
|---|---|---|
| Names (person, household, organization, staff) | Replaced word by word with invented words | Yes |
| Email | `word.word@example.invalid` | Yes |
| Phone | Digits replaced, punctuation kept | Yes |
| Street | Invented number and street | Yes |
| Ids | `ID-` and twelve digits | Yes |
| ZIP or postal code | First three digits (`06831` becomes `068XX`) | No |
| Date of birth | Year only | No |
| Free text (`--text-cols`) | Emails, phones and names inside the text replaced | Yes |
| City, state, country, everything else | Kept as written | n/a |

What the name handling preserves:

- **Links between columns.** `Haddad` becomes the same invented word in `Last Name`,
  in `Haddad Household` and in `Karen Haddad`, so "does the account name match the
  contact" still works. Structure words such as Household, Family, Foundation, Jr.
  and name particles such as Van and De are kept.
- **Case-insensitive matches.** `SMITH`, `smith` and `Smith` share one invented word
  in three cases.
- **Phone formats.** `(212) 555-0147` and `212.555.0147` get the same fake digits in
  their own punctuation. Fake numbers are in the fictional `555-01xx` range or have
  an area code starting with 0 or 1, which no real North American number has.
- **Joins across files.** Scrub contacts and gifts with the same `--ledger` and the
  ids still join.

Invented names are built not to look like real ones (`Poclial`, `Thagrar`), so a
reader can see at a glance that a file is scrubbed. A short one can now and then
coincide with a real name (`Dana`); it still stands for a different person. No fake
ever equals a real value in the same file: every real value is reserved before the
first fake is issued.

### Free text

`--text-cols "Tribute Message,Notes"` runs a rule-based pass over each distinct
value. It replaces:

1. email addresses and phone numbers
2. runs of two or more capitalized words that are names elsewhere: in this file's
   name columns, in a file passed with `--names-from`, or in any file already
   scrubbed with the same ledger
3. names after a tribute phrase (`In memory of`, `Happy Birthday`, `Thank you`),
   before an occasion (`...'s Birthday Wish`, `... and ... Wedding Fund`) or beside a
   family word (`The ... Family`, `Team ...`), whether or not they are known names

**Scrub the contact file first, then the gift file with the same ledger.** That is
how rule 2 learns the names, and how a name in a tribute becomes the same invented
name as in the contact row.

Two options widen the net:

- `--text-single-names` also replaces any single capitalized word that is a known
  name. It skips names that are also ordinary words (Grace, Will, Young), so those
  still pass through.
- `--llm` adds a pass with a local [Ollama](https://ollama.com) model (`ollama pull
  qwen3:4b`), which proposes names and a fixed filter accepts only spans shaped like
  a personal name. It is slow, about 3.5 seconds per distinct value, and it is the
  only layer that can catch an unknown name with no tribute phrase around it.

Use `--keep-words "Example Org,Springfield"` for words that must never be treated as
a name, such as your organization's name.

### 3. `--verify`: do not hand over a file without it

`--verify` reads the original and the scrubbed file and exits non-zero if any real
value survived in a pseudonymized column, a dropped column is present, or a real
email or phone number appears in text. It also warns about text values that still
contain a word that is a name elsewhere, with an example, so you can read a sample.

It works on any pair of files, including one scrubbed by another tool.

## Measured results

`scripts/validate.py` at the repository root generates a synthetic donor file with
known answers and measures this skill against it. The numbers below are from the
default 5,000-donor file (about 5,900 contacts and 33,000 gifts); `VALIDATION.md`
holds the current run.

| Check | Result |
|---|---|
| Real values left in name, email, phone, street and id columns | 0 |
| Distinct real values that share a fake, or the reverse | 0 |
| Restore, reversible columns | identical to the original |
| Values that fell back to an opaque tag | 0 |
| Account names that still contain the contact's last name | 5,693 before, 5,693 after |
| Speed | 5,900 contacts in under a second; 33,000 gifts with a text column in under a second |

Names inside tribute messages, by how the message is phrased and whether the name
appears in the contact file:

| Message | Name in contact file | Default | `--text-single-names` |
|---|---|---|---|
| Tribute phrasing | yes | 100% | 100% |
| Tribute phrasing | no | 96% | 96% |
| Plain (`Go Dana! You can do it`) | yes | 12% | 99% |
| Plain | no | 0% | 0% |
| Messages with no name, left untouched | | 7 of 7 | 7 of 7 |

Read those numbers with two cautions. The synthetic messages come from a fixed set
of templates, and the rules were written with those templates in view, so real
tribute text will score lower. And the last name row is the honest floor: a name
that is not in your files and has no tribute phrase around it is not found by rules
at all. That is what `--llm` and a human read are for.

## The ledger holds the real data

`~/.claude/local-scrub/<input name>.json` maps fake back to real. It is written with
mode `600`, outside any repository. Treat it as you treat the source file.

- Keep it, and later runs reuse the mappings: the same donor gets the same pseudonym
  across files and months, and scrubbed files join to each other.
- Use one ledger for files that must join: pass the same `--ledger` path each time.
- Delete it, and the scrub cannot be reversed. Sometimes that is what you want.
- It belongs to one user on one machine. It is not shared through this plugin.

## Limits: state these when you hand over a scrubbed file

- **Free text is best effort.** See the table above. Read a sample of any text
  column before it leaves the building, and prefer `--drop-cols` when the text is
  not needed.
- **Pseudonymized is not anonymous.** City, state, a three-digit ZIP, gift dates and
  amounts are kept. Together they can identify a donor in a small town or at the top
  of the giving range. For sharing outside the organization consider
  `--drop-cols "Mailing City"` and banding large amounts.
- **Rare first names survive as patterns.** The same real word always becomes the
  same fake, so someone who knows your file could work back from frequencies.
- **Only what you name is scrubbed.** A kept column is passed through untouched.
  `--plan` warns about the common cases; it does not read every value for meaning.
- **ZIP and date of birth are one-way.** Restore leaves them truncated.
- **CSV only.** Save a spreadsheet as CSV first. Column names must be unique.

## Options

| Flag | Purpose |
|---|---|
| `--plan` | Show the classification and content warnings. Writes nothing. |
| `--verify SCRUBBED` | Check a scrubbed file against the input. Exit code 1 on a leak. |
| `--restore` | Reverse a scrubbed file. |
| `--text-cols` | Free-text columns to scrub |
| `--person-cols` | Columns to treat as names when the header does not say so |
| `--keep-cols`, `--drop-cols` | Leave columns as written, or omit them |
| `--keep-words` | Words never treated as a name |
| `--names-from OTHER.csv` | Add another file's name columns to the text vocabulary |
| `--text-single-names` | Replace single known names in text |
| `--llm`, `--model`, `--batch` | Local-model pass over text (Ollama, default `qwen3:4b`) |
| `--ledger` | Ledger path |

## Common mistakes

| Mistake | Consequence |
|---|---|
| Skipping `--plan` | A column of people is kept, or a column of flags is destroyed |
| Skipping `--verify` | You are trusting the scrub instead of checking it |
| Scrubbing gifts before contacts | Text rules do not know the donors' names yet |
| A different ledger per file | The scrubbed files no longer join |
| Committing the ledger | Publishes the real PII you just removed |
| Calling the result anonymous | It is pseudonymous; see Limits |

## Related

`csv-redactor` in this plugin makes an irreversible copy with tokens instead of
readable fakes; use it when nothing should ever be restored. The
`/donor-data-privacy:recording-on` command covers on-screen output during a screen
share. Each keeps its own ledger.
