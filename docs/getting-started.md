# Getting started: a guide for people who do not write code

This guide takes you from nothing to your first result. You do not write code, and you do
not open a terminal. You type plain sentences, and Claude does the work.

Allow 30 to 45 minutes. You work with an invented donor file, so you cannot expose real
donor data and you cannot break anything.

## What you need

| You need | Notes |
|---|---|
| A Mac or Windows computer | You must be able to install an app on it. If your organization controls installs, ask your IT team first. |
| The Claude desktop app | It is free to download. |
| A paid Claude plan | Claude Code is part of the Pro, Max, Team and Enterprise plans. It is not part of the free plan. Check the [Claude pricing page](https://claude.com/pricing) for the current plans. |
| Python 3.10 or later | The skills use it to do the calculations. You do not need to learn it. Step 4 tells you what to do if it is not on your computer. |

Two words that this guide uses:

- **Skill**: a written method that Claude follows for one task, together with a small
  program that does the calculation. The skill is why two people who ask the same question
  get the same answer.
- **Plugin**: a package of related skills. You install a plugin once.

## Step 1. Install the Claude desktop app

1. Download the app from [claude.com/download](https://claude.com/download) and install it.
2. Open the app and sign in.
3. Select the **Code** tab at the top of the sidebar. This is Claude Code. All the steps
   that follow happen in this tab.

## Step 2. Make a practice folder

Claude Code works inside one folder at a time. It reads and writes files only where you
let it. Give it an empty folder for practice.

1. Make a new folder on your computer. Name it `skills-practice`.
2. In the Code tab, select the folder control next to the message box, then select
   **Open folder**. Choose `skills-practice`.

Do not choose your Documents folder or a shared drive. Keep the practice separate from
your real files.

## Step 3. Add the skills

1. Select the **+** button next to the message box, then **Add plugins**.
2. Add a marketplace. When the app asks for a repository, type:

   ```
   thomas-turner-cw/nonprofit-operations-analytics
   ```

3. Install the plugin named `donor-analytics`. Install `donor-data-privacy` also. You use
   both plugins in this guide.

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

## Step 4. Build the practice file

Type this sentence in the message box:

> Download scripts/make_synthetic_donors.py from the GitHub repository
> thomas-turner-cw/nonprofit-operations-analytics and run it with `--out demo`. Then tell
> me which files it made.

Claude asks for your permission before it runs a command. This is normal, and it is a
safety feature. Read what Claude wants to do, then allow it.

When Claude finishes, your practice folder has a new folder named `demo`. It contains:

| File | Contents |
|---|---|
| `gifts.csv` | About 33,000 gifts across several years |
| `contacts.csv` | About 5,900 donor records, with duplicates, nicknames and misspellings |
| `outreach.csv` | A messy list of 200 people to match against the contacts |
| `truth_*.csv` | The answer key. These files record which records are really duplicates and which people really match. |

Every person in these files is invented.

**If Claude tells you that Python is not installed:** ask "Help me install Python on this
computer." Claude gives you the steps for your computer. If your organization controls
installs, send your IT team this sentence: "I need Python 3.10 or later from python.org
installed on my computer."

## Step 5. Ask your first question

Type:

> How healthy is the donor file in demo/gifts.csv?

Claude uses the `donor-file-health` skill. You get a report with these parts:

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

## Step 6. Protect a file before you share it

Type:

> I want to share demo/contacts.csv with a vendor. Show me the plan to scrub it. Do not
> change anything yet.

Claude uses the `local-scrub` skill. It shows you which columns it found, and what it will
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
   your computer, and the program does not send your file anywhere. But Claude reads the
   results that the program prints, and Claude reads each file that it opens. That text
   goes to Anthropic's service, the same as a message that you type. A summary report has
   totals and percentages. A contact file has names.
3. **Scrub first.** Use `local-scrub` to make a copy with invented names, and work on the
   copy. Ask Claude to run the scrub and not to open the original file.
4. **Start with a small export.** Use one year of gifts before you use the full file.
5. **Remember the limit.** A scrubbed file is pseudonymous, not anonymous. Gift dates and
   amounts can still identify a person. Read the limits in the
   [`local-scrub` documentation](../plugins/donor-data-privacy/skills/local-scrub/SKILL.md)
   before you share a scrubbed file outside your organization.

## What to try next

| You want to | Type something like |
|---|---|
| Find who on a list is already in your CRM | "Which people in demo/outreach.csv are already in demo/contacts.csv?" (install `donor-data-tools` first) |
| Compare two exports of one report | "What changed between last week's export and this week's export?" |
| See retention for one group of donors | "Show me retention by the year of each donor's first gift." |
| Understand a term | "Explain quick ratio. Use the numbers from this report." |

The practice file has an answer key. After you match the outreach list, ask: "Compare your
matches with demo/truth_outreach.csv. Which ones did you get wrong?"

## If something goes wrong

| What you see | What to do |
|---|---|
| There is no **Code** tab | Update the app. Check that your plan includes Claude Code. |
| Claude does not use the skill, and writes its own analysis | Name the skill: "Use the donor-file-health skill on demo/gifts.csv." If Claude cannot find the skill, do step 3 again. |
| "Python was not found" or a similar message | See the end of step 4. |
| Claude cannot download the practice file generator | Your network can block GitHub. Ask your IT team, or try from a different network. |
| The app asks for permission many times | This is normal at the start. Read each request. Allow the requests that agree with what you asked for. |
| A number looks wrong | Ask Claude to show the calculation. If it is still wrong, tell us. See below. |

## Get help, and help others

- **Ask a question:** open a discussion on the
  [Discussions page](https://github.com/thomas-turner-cw/nonprofit-operations-analytics/discussions).
- **Report a problem with a skill:** open an
  [issue](https://github.com/thomas-turner-cw/nonprofit-operations-analytics/issues/new/choose).
- **Never paste real donor data** into a discussion or an issue. Show the problem with the
  practice file.

Do the practice with a colleague if you can. Compare your results. Then show one more
person. That is how a skill moves through an organization.
