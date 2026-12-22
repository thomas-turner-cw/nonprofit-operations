# Donor-Data CSV Redactor

Make a share-safe copy of a CRM or warehouse CSV by masking or pseudonymizing PII. Pure Python standard library; runs locally — donor data never leaves your machine.

## Use it
```
python3 redact.py donors.csv                        # -> donors_redacted.csv (masked)
python3 redact.py donors.csv --hash                 # consistent pseudonyms (joins survive)
python3 redact.py donors.csv --bucket               # also turn gift amounts into ranges
python3 redact.py donors.csv --hash --salt mysalt   # stable pseudonyms across runs
python3 redact.py donors.csv --columns Notes --keep City
python3 redact.py donors.csv --yes                  # skip the confirmation prompt
```
- Auto-detects **name / email / phone / street / zip** by header name and by content; **city & state are kept** (geographic context, low-risk).
- Prints what it will transform — including columns it's *unsure* about — and asks before writing. It **never overwrites the source** (writes `INPUT_redacted.csv` by default, or use `-o`).

## Modes
- **mask** (default): `Jane Doe`→`J.D.`, `jane@example.org`→`j***@example.org`, phone keeps last 4 digits, zip keeps first 3.
- **`--hash`**: replaces values with a stable 12-char token (same value → same token within a run, so joins/relationships survive without identities; `--salt` to keep tokens stable across runs).
- **`--bucket`**: gift-amount columns become ranges — `$0–99`, `$100–499`, `$500–999`, `$1k–4.9k`, `$5k+`.

## Flags
| Flag | Effect |
|------|--------|
| `-o, --output PATH` | output file (default `INPUT_redacted.csv`; must differ from input) |
| `--hash` | pseudonymize instead of mask |
| `--bucket` | bucket gift-amount columns into ranges |
| `--columns C[,C...]` | force these columns (names or 0-based indices) to be redacted |
| `--keep C[,C...]` | exempt these columns from redaction |
| `--salt SALT` | salt for `--hash` (pin to keep pseudonyms stable across runs) |
| `--yes` | skip the confirmation prompt |

## Tests
From this folder (with `pytest` installed):
```
python3 -m pytest tests/ -v
```
