---
name: contact-matcher
description: "Use when checking which people in a messy outreach, media, event or prospect list already exist as contacts in a CRM export: a tracker workbook with names mixed in with titles, show names, social handles and email addresses, to be matched against a contact CSV. Also use to find likely duplicate contacts, since two records for one person come back as an ambiguous match."
---

# contact-matcher

Scans every sheet of a workbook for contact-shaped cells, matches them against a CRM CSV
export, and writes an annotated copy with `CM:` columns appended. It never overwrites the
source, and it runs locally.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/contact-matcher/match_contacts.py" tracker.xlsx crm_export.csv
```

Options: `-o results.xlsx` for the output path, `--sheet "Earned Media"` (repeatable) to
limit sheets, `--threshold 92` for stricter fuzzy matching (default 88). Needs `openpyxl`.

## What it matches, in order

1. **Email**: any address in the row against every email column in the CRM file.
2. **Exact name**, after folding case, accents, spacing, suffixes and nicknames. It reads
   `First Last`, `Last, First`, `Name, Title`, a name above a title, a social handle such
   as `@RobertHaleCFP`, and an address such as `robert.hale@example.org`.
3. **Fuzzy name**: a last name one or two edits away with the same first name. A typing
   slip, not a resemblance.

## Reading the result

| `CM: Match Status` | Meaning | What to do |
|---|---|---|
| Matched, method `email` or `exact_name` | One contact fits | Use it |
| Matched, method `fuzzy` | One contact fits a near-miss spelling | **Check it by eye.** This is where wrong matches come from. |
| Ambiguous | Several contacts fit equally well; all are listed | Usually duplicate records or two people with one name. Decide, or pass the list to whoever owns data quality. |
| Unmatched | No contact fits | The person is probably not in the file. `CM: Extracted Name` shows what was read from the row. |

When you report results to the user, give the three counts, say how many matches are fuzzy,
and say plainly that ambiguous rows need a person to decide. Do not present a fuzzy match as
confirmed.

## Limits

- The CRM file needs `First Name` and `Last Name` columns. A raw report with two columns of
  the same name must be fixed first; the script says so.
- It does not know married and maiden names, and its nickname table is short.
- A row with only an organization name stays Unmatched.
- Measured results on a test file with known answers are in `VALIDATION.md` at the
  repository root, and in this skill's `README.md` with the matching details.

Tests: `python3 -m pytest tests -q`.
