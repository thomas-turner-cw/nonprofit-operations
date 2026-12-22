---
name: prospect-research
description: "Use when a fundraiser or development team member asks to research a prospective donor for a nonprofit: \"research this prospect\", \"prospect profile\", \"donor research\", \"pull a profile on\", \"look into [name] as a prospect\", \"what is [name]'s giving capacity\". Researches a named individual from public sources and produces a sourced Word profile covering capacity, philanthropy, connection to the cause and paths to an introduction. Not for screening a whole list, and not for finding out about a person for any purpose other than an organization's fundraising."
---

# prospect-research

Research one prospective donor from public sources and produce a profile a
fundraiser can act on, in which every statement can be traced to where it came from.

**Core principle: a profile is only as good as its weakest sentence.** A fundraiser
will repeat what the profile says to the prospect's face. One wrong person's
biography, one invented board seat or one net-worth guess stated as fact costs the
relationship. So identity comes first, every claim carries a source, estimates are
labelled as estimates, and a checker refuses a profile that breaks those rules.

## Before you start

Read `references/research-guidelines.md`. It says what belongs in a profile and what
never does. The short version:

- **Public sources only.** No paywalled, leaked or private records, and no pretexting.
- **For an organization's fundraising, and nothing else.** If the request is to find
  out about someone for a personal reason, to locate them, or to dig up something
  damaging, decline.
- **Never included:** street addresses, dates of birth, contact details, anything
  about children, health, political giving or affiliation, religion, or rumour.
- **Accuracy over completeness.** "No public information found." is a good answer.

## Workflow

### 1. Take the request

Ask for, in one message:

- the person's full name
- at least **two identifiers**: employer and role, city, a known board seat, a spouse's
  name. A name alone matches many people.
- the **purpose**: which programme or ask the profile supports
- anything the organization already knows: giving history, who knows them. This is
  internal information the requester supplies; do not look for it on the web.
- the organization's name and its cause areas, if you do not already know them

If the requester cannot give two identifiers, say that the research would risk
describing the wrong person, and ask again.

### 2. Confirm identity before researching

Run two or three searches on the name with the identifiers. Establish which public
person matches **all** the identifiers, and note any namesakes you must keep out:
a relative with the same name, someone in the same industry, someone in the same city.

Rate your confidence:

| Confidence | Meaning | What to do |
|---|---|---|
| high | One person matches every identifier | Continue |
| medium | A match, but some sources could belong to a namesake | Continue, list the doubtful sources in `identity_notes`, and use them only as `reported` |
| low | Cannot tell which person is meant | **Stop.** Ask the requester for another identifier. |

Through the rest of the research, drop any source that does not clearly describe this
person. A good fact about the wrong person is worse than no fact.

### 3. Research

Run 8 to 15 searches, adapting to what you learn. Start with the name and
identifiers, then:

| Topic | What to search for |
|---|---|
| Career | current and past roles, company, founding or sale of a business |
| Capacity | public company filings and proxy statements, reported business sales, funding rounds, published wealth estimates, property reported in the press |
| Philanthropy | named gifts, a family foundation and its public filings, causes supported, pledges |
| Leadership | nonprofit and corporate boards, advisory roles, last five years |
| Cause | any tie to the organization's cause areas or to adjacent ones |
| Background | education, public interests, recognition |
| Media | interviews and profiles, in the subject's own words where possible |

Open the most useful results and read them; do not write claims from search snippets.
Prefer sources in the order given in the guidelines: filings, then established news,
then trade press, then the organizations' own pages, then social profiles, with
aggregator sites last.

Do **not** search for home addresses, family members' details, political donations,
court or criminal records, or health. If you come across them, leave them out.

### 4. Write the profile as a JSON file

Use the format in `references/profile-format.md`. Each section is a list of claims,
and each claim has its text, the ids of its sources, and a confidence:

- `confirmed`: stated by a filing, by the organization concerned, or by two
  independent reputable sources
- `reported`: stated by one reputable source
- `estimated`: a figure someone has estimated. Name who in the sentence.

Write in complete, neutral sentences. Attribute every figure: "A business magazine
estimated her net worth at $40 million in 2025", never "Net worth: $40 million".
Describe capacity as a range with its basis, not as a single number. Describe
property by city, never by address.

For any required section with nothing to report, write one claim that reads
"No public information found." Put what you looked for and could not find in `gaps`.

### 5. Check it

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/prospect-research/scripts/check_profile.py" profile.json
```

Fix every ERROR. The checker fails a profile with an unsourced claim, a source that
cannot be found again, a flat money figure, a claim confirmed only by aggregator or
social pages, low identity confidence, or a street address, date of birth, contact
detail or detail about a child.

Read every WARNING and decide it. Warnings mark health, politics, religion and
similar subjects, thin sourcing and stale sources. Keep such content only when the
subject made it public themselves and it bears directly on their giving; otherwise
remove it. Tell the user which warnings you kept and why.

The checker reads text. It cannot tell whether a source really says what you claim,
or whether it describes the right person. Those remain your job.

### 6. Generate the document

```bash
cd "${CLAUDE_PLUGIN_ROOT}/skills/prospect-research/scripts" && npm install   # first time only
node generate_profile.js /path/to/profile.json /path/to/Profile.docx
```

The generator runs the checker itself and writes nothing if it fails. The document
shows the purpose, how the person was identified, each statement with its source
number and confidence, what was not found, and the source list.

### 7. Hand it over

Tell the user:

- where the document is
- your identity confidence, and anything in `identity_notes`
- the two or three findings that matter most for the purpose, each with its confidence
- what you could not find
- that a person must verify the profile before it is used in outreach, and that it is
  confidential

**Do not post the profile or a summary to a channel, email or CRM unless the user
asks.** If they ask, create a draft for them to review and send, not a sent message,
and include the line that the profile is pending verification.

## Limits

- **It is desk research from the open web.** It does not replace a wealth-screening
  service, a relationship manager's knowledge or a conversation with the prospect.
- **Published wealth estimates are often wrong**, and are absent for most people.
  Capacity is an informed range.
- **People with little public footprint yield thin profiles.** That is the correct
  result. Do not dig further to fill the page.
- **Privacy law applies.** Researching individuals is regulated in many places. In
  the UK and EU in particular, an organization needs a lawful basis and must tell
  people it does this. Whoever owns data protection at the organization decides
  whether and how this skill is used; the skill does not decide that for them.
- **Profiles go stale.** The checker warns about sources more than a year old.
  Agree how long profiles are kept and when they are deleted.

## Common mistakes

| Mistake | Consequence |
|---|---|
| Researching from a name alone | A profile of the wrong person |
| Writing a claim from a search snippet | The source does not say what the profile says |
| "Net worth: $40 million" | An estimate presented as fact, and repeated to the prospect |
| Filling a thin section with guesses | The fundraiser cannot tell which sentences to trust |
| Including the children, the home address or a diagnosis | A privacy harm, and a reputational risk for the organization |
| Posting a summary to a channel by default | A private person's finances shared more widely than anyone decided |
