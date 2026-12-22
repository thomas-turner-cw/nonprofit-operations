# Contact Matcher

Scan a messy outreach/tracker workbook (names buried in "Name", "Contact / Handle",
"Journalist", "Email / Website" style columns — mixed in with titles, show names, and
social handles) and check which rows already exist as contacts in your CRM export. Writes
an **annotated copy** of the source workbook — every original sheet, row, and cell is left
untouched; match results are appended as new columns. Runs entirely locally (stdlib +
`openpyxl`; no network calls) — donor/contact data never leaves your machine.

## Use it
```
python3 match_contacts.py outreach_tracker.xlsx crm_export.csv
# -> outreach_tracker_matched.xlsx

python3 match_contacts.py tracker.xlsx crm.csv -o results.xlsx   # custom output path
python3 match_contacts.py tracker.xlsx crm.csv --sheet "Earned Media"  # limit to one sheet (repeatable)
python3 match_contacts.py tracker.xlsx crm.csv --threshold 92    # stricter fuzzy matching (default 88)
```
- Processes every sheet by default; auto-detects each sheet's real header row (skipping
  title/banner rows above it) and which columns look contact-related.
- **Never overwrites the source** — refuses if `-o` resolves to the same path as the input.

## CRM file format
A CSV with, at minimum, columns identifiable as **First Name** and **Last Name**. A header
qualifies only if it actually reads as a name — a compact form (`FirstName`, `Surname`,
`Given Name`) or a qualifier paired with "name" (`First Name`, `Contact Last Name`) — and
never if it carries a measure or date token. Headers like `First Gift Date` and `Last Gift
Date` are **rejected**: a file whose only near-misses are those raises a `ValueError` naming
what it saw and what it rejected, rather than binding them silently and reporting every row
Unmatched.

Any column with "email" in its header (e.g. `Email`, `Alternate Email`, `Personal Email`,
`Work Email`) is checked as a match target. A column with both "contact" and "id" in its
header (e.g. `Case Safe Contact ID`) is carried through to the output if present.

Duplicate header names produce a warning — `csv.DictReader` keeps only the last column of a
repeated name, so the earlier ones are silently unreadable. A raw Salesforce "All Household
Contacts" report trips this: it emits two columns both labelled `Primary Contact`. Rename
them to `First Name` / `Last Name` before using that export as a CRM file.

## How matching works
1. **Extract** candidate names from each contact-ish cell in a row, three ways:
   - Plain name lines. `"Robert Hale\nSenior Correspondent"`, `"Robert Hale, Senior
     Editor"`, `"Hale, Robert"` and `"Robert Hale Jr."` all read as Robert Hale. Accented
     names (`Renée Muñoz`) and surnames with particles (`Noor Van Dyke`) are kept whole.
   - Social handles (`"@AaronWhitfieldCFP (X)"` → Aaron Whitfield; unsplittable handles like
     `@pennywiseshow` are skipped rather than guessed at)
   - Email local-parts (`jane.doe@example.org` → Jane Doe; generic addresses like `info@`,
     `podcast@`, `contact@` are excluded from name-derivation but still checked directly
     against the CRM's email columns)
2. **Match** every row's candidates/emails against the CRM in priority order: exact email →
   exact normalized name → fuzzy name match. Normalizing folds case, accents (`Muñoz` =
   `Munoz`), spacing and punctuation (`Van Dyke` = `VanDyke`, `O'Brien` = `OBrien`),
   suffixes (`Ivanov Jr.` = `Ivanov`) and nicknames (Bob/Robert, Katie/Katherine, …).
   **Fuzzy means a typing slip, not a resemblance:** the last name may be one or two edits
   away (`Loez` for `Lopez`, `Martni` for `Martin`) and the first name must then be the same
   name or nickname. `Wilson` does not match `Wilkinson`, and `Karen Haddad` does not match
   `Kevin Haddad`.
3. Extraction is intentionally over-inclusive (a show name like "Maple Street Weekly" can
   produce a name-shaped candidate) — the CRM match is the real filter. A spurious candidate
   simply comes back **Unmatched**. Ties between multiple equally-good CRM contacts are
   reported as **Ambiguous**, never silently resolved.

## Output columns (appended to each sheet, prefixed `CM:`)
| Column | Meaning |
|---|---|
| `CM: Extracted Name` | best candidate name found in the row (shown even if unmatched) |
| `CM: Extraction Source` | which column + method produced it (e.g. `Contact / Handle (handle)`) |
| `CM: Match Status` | `Matched` / `Ambiguous` / `Unmatched` |
| `CM: Match Method` | `email` / `exact_name` / `fuzzy` |
| `CM: Match Score` | 100 for email/exact; 0-100 fuzzy score otherwise |
| `CM: CRM First Name` / `CM: CRM Last Name` / `CM: CRM Email` | from the matched CRM row(s); pipe-separated if `Ambiguous` |
| `CM: Case Safe Contact ID` | CRM contact ID, for linking straight back to the record |

## Tests
From `tools/contact-matcher/` (with `pytest` and `openpyxl` installed):
```
python3 -m pytest tests/ -v
```

## How well it works

`scripts/validate.py` at the repository root scores this skill on a generated outreach list
of 200 rows, 133 of them people who are in a 5,900-contact file under some spelling, and 67
who are not. Current results are in `VALIDATION.md`:

- Of 108 rows marked Matched, 107 are right. Every email and exact-name match is right.
- The one wrong match is fuzzy: a `Miller` who is not in the file, matched to a `Müller`
  with the same first name. **Fuzzy matches are suggestions. Check each one**; the script
  prints how many there are, and they are marked in `CM: Match Method`.
- No known person is missed. 26 come back Ambiguous with the right contact among those
  listed, nearly all because the contact file holds duplicate records or two people with
  the same name.

Synthetic data is kinder than real data. Expect misses on names the nickname table does not
know, on people listed under a married or maiden name, and on rows with nothing but an
organization name.
