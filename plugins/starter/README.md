# starter

A **template plugin** for the `nonprofit-operations-analytics` marketplace. It does nothing useful on
its own — it exists to be copied.

It ships two things so you can see both component types wired up correctly:

| Component | File | Invoked as |
|-----------|------|------------|
| Skill | `skills/example-skill/SKILL.md` | Auto-invoked by Claude, or `/starter:example-skill` |
| Slash command | `commands/hello.md` | `/starter:hello` |

## Install

To see the template working before you copy it, paste these two lines in a Claude Code
session, one line at a time:

```
/plugin marketplace add thomas-turner-cw/nonprofit-operations-analytics
/plugin install starter@nonprofit-operations-analytics
```

## Layout

```
starter/
├── .claude-plugin/
│   └── plugin.json          ← the ONLY file that goes in .claude-plugin/
├── skills/
│   └── example-skill/
│       └── SKILL.md         ← one folder per skill, auto-discovered
├── commands/
│   └── hello.md      ← one .md file per slash command
└── README.md
```

Skills, commands, agents, and hooks live at the **plugin root** — never inside
`.claude-plugin/`. Only `plugin.json` goes in `.claude-plugin/`.

## Make your own plugin from this

1. Copy the whole folder: `plugins/starter/` → `plugins/your-plugin-name/`.
2. Edit `.claude-plugin/plugin.json` — set `name` (kebab-case), `displayName`,
   `description`, and bump `version`.
3. Replace the example skill and command with real ones.
4. Register it in the marketplace catalog: add an entry to
   `../../.claude-plugin/marketplace.json`.
5. Commit, push, and tell users to run `/plugin marketplace update nonprofit-operations-analytics`.

See the top-level [README](../../README.md) for the full contributor guide.
