# Getting started: a guide for people who do not write code

This guide takes you from nothing to your first result. You do not write code. You type
plain sentences, and your AI assistant does the work.

Allow 30 to 45 minutes. You work with an invented donor file, so you cannot expose real
donor data and you cannot break anything.

## Which AI tools this works with

The guide works with an AI assistant that can do two things on your computer: read the
files in a folder, and run a program. Tools of this type include Claude Code, Cursor,
Codex, Gemini CLI, GitHub Copilot and Windsurf. A chat window in a web browser cannot do
this, because it cannot run a program on your computer.

You do not need a special version of the library for your tool. A skill is a text file
that gives the method, and a small program that does the calculation. Each assistant of
this type can read the text file and run the program.

The skills were built and tested with Claude Code. The steps below use plain sentences
that other assistants understand, but they are not tested with each tool. If a step does
not work with your tool, [tell us](#get-help-and-help-others). The sentence that worked
for you helps the next person.

## What you need

| You need | Notes |
|---|---|
| A Mac, Windows or Linux computer | You must be able to install an app on it. If your organization controls installs, ask your IT team first. |
| An AI assistant that can read files and run programs | See the list above. Most need a paid plan. Use the tool that your organization has approved. |
| Python 3.10 or later | The skills use it to do the calculations. You do not need to learn it. Step 3 tells you what to do if it is not on your computer. |

Two words that this guide uses:

- **Skill**: a written method that the assistant follows for one task, together with a
  small program that does the calculation. The skill is why two people who ask the same
  question get the same answer.
- **Assistant**: your AI tool, whichever one you use.

## Step 1. Open your assistant in a practice folder

An assistant of this type works inside one folder at a time. Give it an empty folder for
practice.

1. Make a new folder on your computer. Name it `skills-practice`.
2. Open that folder in your assistant. The control is usually named **Open folder**.

Do not choose your Documents folder or a shared drive. Keep the practice separate from
your real files.

## Step 2. Get the library

Type this sentence to your assistant:

> Download the GitHub repository thomas-turner-cw/nonprofit-operations-analytics into
> this folder. Then read the file AGENTS.md in it and tell me which skills it has.

The assistant asks for your permission before it runs a command. This is normal, and it
is a safety feature. Read what the assistant wants to do, then allow it.

When it finishes, your practice folder has a folder named
`nonprofit-operations-analytics`. This is the library. The file `AGENTS.md` in it tells
an assistant where each skill is and how to use it.

**If you use Claude Code**, you can install the skills as plugins instead. Then Claude
finds the correct skill without help, in each folder that you work in. See
[Claude Code: install the skills as plugins](#claude-code-install-the-skills-as-plugins).
You still need the library folder for step 3.

## Step 3. Build the practice file

Type:

> Run scripts/make_synthetic_donors.py from the library with `--out demo`, so that the
> demo folder is in my practice folder. Then tell me which files it made.

When the assistant finishes, your practice folder has a new folder named `demo`. It
contains:

| File | Contents |
|---|---|
| `gifts.csv` | About 33,000 gifts across several years |
| `contacts.csv` | About 5,900 donor records, with duplicates, nicknames and misspellings |
| `outreach.csv` | A messy list of 200 people to match against the contacts |
| `truth_*.csv` | The answer key. These files record which records are really duplicates and which people really match. |

Every person in these files is invented.

**If the assistant tells you that Python is not installed:** ask "Help me install Python
on this computer." The assistant gives you the steps for your computer. If your
organization controls installs, send your IT team this sentence: "I need Python 3.10 or
later from python.org installed on my computer."

## Step 4. Ask your first question

Type:

> Use the donor-file-health skill from the library. How healthy is the donor file in
> demo/gifts.csv?

The assistant reads the skill, then runs its program. You get a report with these parts:

- how many donors gave in each year, and how much
- **donor retention**: of the donors who gave last year, the share who gave again this year
- where the donors of each year came from: new, retained, or back after a gap
- how much of the revenue comes from the largest donors

Now do three things. These three things are how you learn the skill, not only use it.

1. **Ask what a number means.** For example: "How did you calculate donor retention for
   2025? Show me the two numbers that you divided."
2. **Change one condition.** For example: "Our fiscal year starts in July. Run it again."
   Look at which numbers change. Ask why.
3. **Check one result yourself.** Open `demo/gifts.csv` in your spreadsheet program.
   Count the donors who gave in one year. Compare your count with the report.

## Step 5. Protect a file before you share it

Type:

> Use the local-scrub skill from the library. I want to share demo/contacts.csv with a
> vendor. Show me the plan to scrub it. Do not change anything yet.

The assistant shows you which columns it found, and what it will
do with each column: names, emails, phone numbers, addresses and ids. Nothing changes
until you agree.

Then type:

> Go ahead. Then verify that no real value is left in the scrubbed copy.

You get a copy in which each person has an invented name and invented contact details.
The same person gets the same invented name each time, so counts and matches still work.
Your original file does not change.

## Before you use real donor data

The practice file has no risk. Real donor data has risk. Do these things first.

1. **Read your organization's policy on AI tools and donor data.** If there is no policy,
   ask the person who is responsible for data protection. Do not decide alone.
2. **Know what stays on your computer and what does not.** Each skill's program runs on
   your computer, and the program does not send your file anywhere. But the assistant
   reads the results that the program prints, and it reads each file that it opens. That
   text goes to the company that provides your assistant, the same as a message that you
   type. A summary report has
   totals and percentages. A contact file has names.
3. **Scrub first.** Use `local-scrub` to make a copy with invented names, and work on the
   copy. Ask the assistant to run the scrub and not to open the original file.
4. **Start with a small export.** Use one year of gifts before you use the full file.
5. **Remember the limit.** A scrubbed file is pseudonymous, not anonymous. Gift dates and
   amounts can still identify a person. Read the limits in the
   [`local-scrub` documentation](../plugins/donor-data-privacy/skills/local-scrub/SKILL.md)
   before you share a scrubbed file outside your organization.

## What to try next

| You want to | Type something like |
|---|---|
| Find who on a list is already in your CRM | "Use the contact-matcher skill. Which people in demo/outreach.csv are already in demo/contacts.csv?" |
| Compare two exports of one report | "Use the csv-diff skill. What changed between last week's export and this week's export?" |
| See retention for one group of donors | "Show me retention by the year of each donor's first gift." |
| Understand a term | "Explain quick ratio. Use the numbers from this report." |

The practice file has an answer key. After you match the outreach list, ask: "Compare your
matches with demo/truth_outreach.csv. Which ones did you get wrong?"

## Claude Code: install the skills as plugins

This part is for Claude Code only. In the Claude desktop app, select the **Code** tab,
open your practice folder, and then:

1. Select the **+** button next to the message box, then **Add plugins**.
2. Add a marketplace. When the app asks for a repository, type
   `thomas-turner-cw/nonprofit-operations-analytics`.
3. Install `donor-analytics` and `donor-data-privacy`. For the matching and comparison
   skills, install `donor-data-tools` also.

The names of buttons in the app can change. If you cannot find these buttons, type these
lines in the message box, one line at a time, and press Enter after each line:

```
/plugin marketplace add thomas-turner-cw/nonprofit-operations-analytics
```

```
/plugin install donor-analytics@nonprofit-operations-analytics
```

```
/plugin install donor-data-privacy@nonprofit-operations-analytics
```

With the plugins installed, you do not need to name the skill or the library. "How
healthy is the donor file in demo/gifts.csv?" is sufficient.

## If something goes wrong

| What you see | What to do |
|---|---|
| The assistant says that it cannot run programs or open folders | You are in a chat-only tool. Use a tool from the list at the top of this guide. |
| The assistant does not use the skill, and writes its own analysis | Give it the path: "Read nonprofit-operations-analytics/plugins/donor-analytics/skills/donor-file-health/SKILL.md, then follow it on demo/gifts.csv." |
| "Python was not found" or a similar message | See the end of step 3. |
| The assistant cannot download the library | Your network can block GitHub. Ask your IT team, or try from a different network. |
| The assistant asks for permission many times | This is normal at the start. Read each request. Allow the requests that agree with what you asked for. |
| A number looks wrong | Ask the assistant to show the calculation. If it is still wrong, tell us. See below. |

## Get help, and help others

- **Ask a question:** open a discussion on the
  [Discussions page](https://github.com/thomas-turner-cw/nonprofit-operations-analytics/discussions).
- **Report a problem with a skill:** open an
  [issue](https://github.com/thomas-turner-cw/nonprofit-operations-analytics/issues/new/choose).
- **Never paste real donor data** into a discussion or an issue. Show the problem with the
  practice file.

Do the practice with a colleague if you can. Compare your results. Then show one more
person. That is how a skill moves through an organization.
