# donor-data-privacy

Guardrails for donor and prospect PII. `local-scrub` and `csv-redactor` protect data
files. The recording commands protect on-screen output.

Everything runs on your machine. No donor data is sent anywhere.

## Skills

### `local-scrub`

Pseudonymizes donor PII in a CSV so the file can be shared and still analyzed. The same
real value always maps to the same fake value, so joins, dedupes and counts survive, and
the change can be reversed with the ledger.

- Names are replaced word by word, so `Haddad` is the same invented word in `Last Name`,
  in `Haddad Household` and inside a tribute message.
- Run `--plan` first. It classifies columns by name, then scans the values and warns when
  a kept column holds emails, phone numbers or names.
- Run `--verify` last. It checks the scrubbed file against the original and fails if any
  real value survived.
- The ledger (`~/.claude/local-scrub/<name>.json`) holds the real values. It is per-user,
  mode `600`, and outside any repo. If you delete it, the scrub cannot be reversed.

Requirements: Python 3, standard library only. Free-text columns (`--text-cols`) are
handled by rules. The optional `--llm` pass adds a local [Ollama](https://ollama.com)
model (default `qwen3:4b`) for names the rules cannot find.

### `csv-redactor`

Makes a share-safe copy of a CSV by masking, hashing or dropping PII columns, and can
bucket gift amounts into ranges. It is one-way: use it when the recipient never needs the
real values back. Python 3, standard library only.

| | `local-scrub` | `csv-redactor` |
|---|---|---|
| Reversible | Yes, with the ledger | No |
| Stable across files and runs | Yes | Only with a pinned `--salt` |
| Output looks like real data | Yes | No (masks or tokens) |

## Commands

Anonymize a live Claude Code session for a screen share or recording. State lives in
`~/.claude/recording/`, outside your project.

| Command | What it does |
|---|---|
| `/donor-data-privacy:recording-on` | Enter recording mode. Identifying data in output and files is anonymized, with a reversible ledger. The presenter's own name stays real. |
| `/donor-data-privacy:recording-off` | Exit and restore every real value in every file touched. |
| `/donor-data-privacy:recording-status` | Read-only check of what is mapped and which files are staged for restore. |

`local-scrub` and recording mode use separate ledgers, so scrubbing a file does not
disturb an active recording session.

## Limits

These tools reduce exposure. They are not a compliance control. Read the Limitations
section of `skills/local-scrub/SKILL.md` before you share a scrubbed file, and spot-check
the output.

## Tests

```bash
python3 -m pytest skills/local-scrub/tests skills/csv-redactor/tests -q
```
