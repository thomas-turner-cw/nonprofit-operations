---
name: example-skill
description: Template skill demonstrating the SKILL.md format. Replace this with a real skill. The description is what Claude reads to decide WHEN to use the skill — write it as a set of trigger conditions, not a summary.
---

# Example Skill

This is a **template**. It exists so you can see a working skill in the marketplace
and copy it. Replace everything below with your own instructions.

## How a skill works

A skill is a folder containing a `SKILL.md` file. The YAML frontmatter at the top
has two important fields:

- `name` — kebab-case, must be unique within the plugin.
- `description` — the single most important field. Claude reads it to decide whether
  to invoke the skill. Write it as *trigger conditions* ("Use when the user asks to
  X, mentions Y, or drops a Z file"), not a one-line summary. Vague descriptions mean
  the skill never fires.

Everything below the frontmatter is the instruction body — the steps Claude follows
once the skill is invoked. Be concrete and procedural.

## To turn this into a real skill

1. Copy this folder: `skills/example-skill/` → `skills/your-skill-name/`.
2. Rename `name:` and rewrite `description:` with real trigger conditions.
3. Replace this body with your actual procedure.
4. Add any supporting files (scripts, templates, reference docs) alongside `SKILL.md`
   and reference them by relative path.
5. Commit and push. Users run `/plugin marketplace update nonprofit-operations-analytics` to get it.

## Example body (delete this)

When invoked, respond with: "The starter example skill is working. Replace me
with a real skill — see this repo's README for how."
