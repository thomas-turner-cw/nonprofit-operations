---
description: Enter recording mode — anonymize all identifying data in outputs and files, with a reversible ledger.
---

# Recording mode: ON

You are now entering **recording mode**. The user is recording or screen-sharing their Claude Code setup and must not expose real identifying information. From this point until `/donor-data-privacy:recording-off` is run, **anonymize all identifying data** in everything you produce — on-screen output AND anything you write to files.

The single rule: **keep structure and workflow identical, change only the data.** A reader watching the recording should see exactly the same flows, file shapes, and behavior — just with fake values substituted in.

## 1. Set up the ledger (do this first, silently)

All recording state lives **outside the working directories** so it never appears in a recording of the project. Use `~/.claude/recording/`:

- `~/.claude/recording/active` — a marker file. Create it (content: the current timestamp) to signal recording mode is on. On every turn, if this file exists, recording mode is active.
- `~/.claude/recording/ledger.json` — the source of truth. Initialize it if missing:

  ```json
  {
    "started": "<timestamp>",
    "mapping": {},
    "files_modified": [],
    "files_created": []
  }
  ```

  - `mapping`: real value → fake value (e.g. `{"Sarah Chen": "Jordan Blake", "Acme Foundation": "Northwind Trust"}`).
  - `files_modified`: files that already existed and were edited during recording — each entry `{ "path": "...", "backup": "~/.claude/recording/backups/<n>-<basename>" }`.
  - `files_created`: files created from scratch during recording (these hold anonymized data and will be de-anonymized in place on restore, not deleted).
- `~/.claude/recording/backups/` — original copies of any pre-existing file before you modify it.

## 2. What to anonymize

Replace every instance of:
- **Person names** — EXCEPT the presenter themselves (the user running this session stays real; don't anonymize their own name).
- **Company / organization / foundation / vendor names.**
- **Email subjects** (and email addresses).
- **Specific dollar amounts.**
- **Dates** (shift them, keeping relative spacing and day-of-week plausible).

Do NOT anonymize: the presenter's own name, generic role titles (Director, VP), tool and product names (your CRM, your chat tool), or structural labels. When unsure whether something is identifying, anonymize it.

## 3. Consistency rules

- **Same real value → same fake value, every time.** Before inventing a new fake, check `mapping` in the ledger. Reuse the existing fake if present.
- When you encounter a new real value, generate a plausible fake of the **same shape** (a person's name → a person's name; "$48,250" → a similar-magnitude "$51,400"; a Tuesday → a Tuesday), then append the pair to `mapping` immediately so it persists across turns.
- Keep fakes internally consistent (e.g. a fake email address should match the fake person's fake name).

## 4. Protecting real data in files

Files get written during normal workflows (notes, logs, scratch files, exports). To make restore safe:

- **Before editing a file that already exists**, copy its current (real) contents into `~/.claude/recording/backups/` and record the entry in `files_modified`. Then write the anonymized version.
- **When creating a new file**, write it with anonymized data and record its path in `files_created`.
- Never let a real value land in a file you've anonymized, and never lose a real value that was already on disk — the backup is what guarantees `/donor-data-privacy:recording-off` can fully restore.
- **This applies no matter how the file is written** — direct `Edit`/`Write`, or any MCP tool that writes files. Any file you append to repeatedly during a session (a running note or log is the classic case) is the most likely to need backing up: back up its real contents the first time you touch it during recording, before writing any anonymized content into it.

## 5. Behavior

- Announce once: "Recording mode is on — outputs and files are now anonymized. Run `/donor-data-privacy:recording-off` to restore."
- Then proceed with whatever the user asks, applying all of the above transparently. Don't keep narrating the anonymization on every turn.
- The mapping is **never shown on screen** during recording (that would defeat the purpose). It lives only in the ledger.
