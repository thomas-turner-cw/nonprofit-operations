---
description: Exit recording mode — restore real names and data in every file touched during recording, and report what changed.
---

# Recording mode: OFF

Exit **recording mode** and reverse everything done while it was active. Work from the ledger at `~/.claude/recording/`.

## 1. Load the ledger

- Read `~/.claude/recording/ledger.json`.
- If it's missing or `~/.claude/recording/active` doesn't exist, tell the user recording mode wasn't active and stop — make no changes.

## 2. Restore files

Using `mapping` (real → fake) and its inverse (fake → real):

- **For each entry in `files_modified`** — restore the original from its backup in `~/.claude/recording/backups/`, overwriting the anonymized version. This brings back the exact pre-recording contents.
  - First, read the current (anonymized) file and check whether it gained any **new real-world content** during recording (e.g. a line appended to a running note). If so, the backup alone would lose that new content — instead, de-anonymize the current file in place (next bullet) rather than blindly overwriting, and note this in the summary. When in doubt, prefer preserving content over a clean overwrite, and flag it.
- **For each entry in `files_created`** — do NOT delete. Read the file and replace every fake value with its real counterpart using the inverse mapping, writing the de-anonymized content back in place.
- Apply the inverse mapping thoroughly: every fake person, org, email subject, dollar amount, and date returns to its real value. Same fake → same real, everywhere.

## 3. Tear down

- Delete `~/.claude/recording/active` so recording mode is off.
- Leave `ledger.json` and `backups/` in place until the summary is confirmed, then offer to delete them. (Keep them if the user might re-enter recording and want mapping continuity.)

## 4. Report

Show the user a clear summary:

- A table of **files restored**, one row per file, marked as either *restored from backup* or *de-anonymized in place*, with anything flagged for review (e.g. files that gained new content during recording).
- A count of how many distinct entities were mapped (e.g. "12 names, 3 organizations, 8 dollar amounts, 5 dates").
- Any file in the ledger that no longer exists or couldn't be restored cleanly — call these out explicitly rather than silently skipping them.

Do not print the full real↔fake mapping unless the user asks for it.
