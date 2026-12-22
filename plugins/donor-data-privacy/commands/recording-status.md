---
description: Show current recording-mode state — whether it's active, what's mapped, and which files are staged for restore.
---

# Recording mode: STATUS

A read-only spot-check of recording mode. **Make no changes** — don't anonymize, restore, edit, or delete anything. Just report.

## 1. Determine state

- If `~/.claude/recording/active` does NOT exist, report: **Recording mode is OFF.** Then stop (optionally mention when it last ran, if `ledger.json` still exists).
- If it exists, report: **Recording mode is ON since `<started timestamp>`**, then continue.

## 2. Read the ledger

Read `~/.claude/recording/ledger.json` and summarize:

- **Entities mapped** — a count broken down by kind (names, organizations, email subjects, dollar amounts, dates).
- **The mapping itself** — show the real → fake table so the user can spot-check it for misses or inconsistencies. (This is safe here: `/donor-data-privacy:recording-status` is for the user's own review, not something shown on a recording. If they're mid-recording, they can skip running this.)
- **Files staged** — two lists:
  - *Modified* (existed before recording, backed up) — path + whether its backup is present in `~/.claude/recording/backups/`.
  - *Created* (new during recording, holds anonymized data) — path + whether the file still exists.

## 3. Flag anything off

Call out, explicitly:
- Any `files_modified` entry whose backup is **missing** (restore would fail for it).
- Any ledger file path that **no longer exists** on disk.
- Anything that looks like it should have been anonymized but isn't in the mapping, if you happen to notice it — but don't go hunting; this is a quick check.

End with a one-line reminder: `/donor-data-privacy:recording-off` to restore, `/donor-data-privacy:recording-on` continues the current session.
