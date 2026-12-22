# donor-data-tools

File-level data utilities for fundraising and operations teams. Everything runs on your
machine.

| Skill | What it does | Needs |
|---|---|---|
| `csv-diff` | Compares two exports of the same report and shows what is new, dropped and changed. Writes a changelog CSV. | Python 3 |
| `contact-matcher` | Fuzzy-matches names, handles and emails in a tracker workbook against a CRM contact export. Writes an annotated copy. | Python 3, `openpyxl` |
| `utm-qr-builder` | Builds UTM-tagged links and QR codes from an approved tagging vocabulary, in one offline HTML file. | A browser |

Each skill has a `README.md` with full usage and a `SKILL.md` with the summary Claude
reads.

## Before first use

- `utm-qr-builder` ships with example sources, mediums and campaigns. Replace the `CONFIG`
  block in `utm-qr-builder.html` with your own.
- `contact-matcher` expects a CRM export with first name, last name and at least one email
  column. See its README for the file format.

## Tests

```bash
python3 -m pytest skills/csv-diff/tests skills/contact-matcher/tests -q
```

For `utm-qr-builder`, open `utm-qr-builder.html?selftest` in a browser and confirm the
panel reads `N / N PASS`.
