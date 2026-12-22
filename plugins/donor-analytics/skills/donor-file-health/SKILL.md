---
name: donor-file-health
description: "Use when someone asks how healthy a donor file is, or asks for donor retention, lapsed or reactivated donor counts, new donor acquisition, cohort retention, first-to-second gift conversion, a donor quick ratio, revenue concentration, or a year-over-year revenue bridge, and the data is a table of gifts (a CRM gift or opportunity export with a donor id, a date and an amount). Also use to produce a donor-level file of lifecycle categories, or to check someone else's retention number against stated definitions."
---

# donor-file-health

Turn a gift table into the standard set of donor file health metrics, with every
definition stated and every figure reproducible.

**Core principle: a retention number without its definition is not a number.** Two
analysts can both be right and differ by ten points, because one counted the year in
progress, or used calendar years, or counted refunded gifts. This skill fixes the
definitions, reports what the data cannot support, and makes the parts add up.

Standard library only. The gift file is read locally and nothing is sent anywhere.

## Run it

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/donor-file-health/file_health.py"

python3 "$S" gifts.csv                               # report to the terminal
python3 "$S" gifts.csv --fy-start-month 7            # fiscal year starting in July
python3 "$S" gifts.csv --json health.json --donors-out donors.csv
```

The input is a CSV with one row per gift. It needs a donor id, a gift date and an
amount; the script finds them by column name and stops with a clear message if it
cannot tell. Name them with `--donor-col`, `--date-col` and `--amount-col`. A
recurring-gift flag column, if there is one, adds a recurring versus one-time
retention split.

Before running, settle three things with the user. Do not guess them silently:

1. **Fiscal year.** `--fy-start-month`. Years are named for the calendar year they
   end in, so with a July start, 1 July 2025 to 30 June 2026 is fiscal year 2026.
2. **Which rows are gifts.** The file should hold received gifts only. Pledges, open
   opportunities, soft credits and in-kind gifts change every figure if they are
   mixed in. Ask what the export filter was.
3. **Who a donor is.** The donor id column defines it: a contact, a household or an
   organization. Household-level ids are usually right for retention.

| Flag | Purpose |
|---|---|
| `--fy-start-month N` | First month of the fiscal year. Default 1. |
| `--as-of YYYY-MM-DD` | Ignore later gifts. Default: the latest gift date. |
| `--dayfirst` | Read `03/04/2025` as 3 April |
| `--bands 100,250,1000,5000,25000` | Giving-level boundaries |
| `--json FILE` | Every figure in the report, and more, as JSON |
| `--donors-out FILE` | One row per donor: category, stage, giving, last gift date |
| `--donors-fy YEAR` | Fiscal year for `--donors-out`. Default: last complete year. |
| `-o FILE` | Write the report to a file |

## Definitions

**Gave in a fiscal year:** the donor's net giving in that year is above zero.
Negative amounts are refunds and are netted, so a gift refunded in full does not
make a donor.

**Complete year:** the data runs to within six days of the fiscal year end. A year
in progress is never compared with a full year. It gets its own section, set against
the prior year through the same date.

### Lifecycle category

Every donor who has ever given has exactly one category at the end of each fiscal
year. The first rule that matches wins.

| Category | Rule |
|---|---|
| Multi-Year Active | Gave this year and in each of the two years before |
| Two Year Active | Gave this year and last year |
| New | Gave this year, and this is the year of their first gift |
| Active | Gave this year (returned after at least one year away) |
| Lapsed | Did not give this year; gave in one of the two years before |
| Deeply Lapsed | Last gave three or four years before |
| Lost | Last gave five to nine years before |
| Off File | No gift this year or in the nine years before |

### Lifecycle stage

How each of this year's donors arrived. Blank for donors who did not give.

| Stage | Rule |
|---|---|
| New | First gift is in this fiscal year |
| Retained | Gave last year too |
| Reactivated | Last gave two to five years before (was Lapsed or Deeply Lapsed) |
| Reacquired | Last gave six or more years before (was Lost or Off File) |

### Rates

| Metric | Definition |
|---|---|
| Donor retention | Donors who gave last year and this year, over donors who gave last year |
| First-year retention | The same, for donors whose first gift was last year |
| Repeat retention | The same, for donors who had given before last year |
| Dollar retention | What last year's donors gave this year, over last year's revenue. Can pass 100%. |
| Recapture | Reactivated and Reacquired donors, over donors who had given before but not last year |
| Quick ratio, donors | New, Reactivated and Reacquired donors, over last year's donors who did not give |
| Quick ratio, dollars | Revenue from those donors plus increases from retained donors, over revenue lost to lapsed donors plus decreases from retained donors |
| First to second gift | New donors who gave again on a later day within 365 days of their first gift, over new donors whose first gift is at least 365 days old |
| Cohort retention | Share of each first-gift-year cohort that gave in each later year |
| Concentration | Share of the year's revenue from the top 1% and top 10% of donors, and how many donors make up half and 80% |

**Revenue bridge.** Last year's revenue, plus new donors, plus recaptured donors,
plus increases from retained donors, minus decreases, minus donors who did not give
again, equals this year's revenue. It balances exactly.

## Reading the results

Lead with the at-a-glance block for the last complete year, then say what moved and
why, using the bridge. Some patterns worth naming when you see them:

- **Donor count up, quick ratio falling toward 1.** Growth is slowing; acquisition is
  only just covering attrition.
- **Dollar retention far from donor retention.** A few large donors are driving the
  gap. Check concentration and the largest-donor share before reading a trend into it.
- **First-year retention well below repeat retention.** Normal in direction. The size
  of the gap, and the first-to-second gift rate, show whether the problem is
  acquisition quality or early stewardship.
- **A median of about 30 days to the second gift.** Monthly donors are converting
  automatically. Quote the recurring and one-time retention split alongside.
- **Half of revenue from a handful of donors.** Any year-over-year revenue change
  may be one gift. Say so before anyone plans against it.

Use `--donors-out` to hand someone the list behind a number: this year's Lapsed
donors by lifetime giving is a ready reactivation list.

## What the data cannot support

The report prints these under "Read this before quoting a number". Carry them into
any summary you write.

- **The first year of data.** Everyone who gave in the first fiscal year is counted
  as New, though many gave before the export begins. That year's New count and
  cohort are a mix. With a mid-year start the first year is also partial.
- **Short histories.** Off File needs ten years of history and Reacquired needs six.
  With less, those categories are empty and Lost and Reactivated absorb their donors.
- **The year in progress.** Its lifecycle counts are provisional. Compare only
  through the same date last year.
- **Duplicate donor records.** A donor with two ids looks like one lapsed donor and
  one new donor. Retention is understated and acquisition overstated. The
  `contact-matcher` skill can find them.
- **Sector comparisons.** Published benchmarks use their own definitions of a donor,
  a year and a gift. Match definitions before comparing, and prefer your own trend.

## How this is checked

The test suite holds a small gift table whose answers are worked out by hand, a set
of identities that must hold on any file (stages sum to donors, the bridge balances,
every donor has one category), and a second, deliberately plain implementation of
the lifecycle rules that must agree donor by donor on a generated file with a
16-year history, for calendar and July fiscal years. `VALIDATION.md` at the
repository root holds the current results.

## Common mistakes

| Mistake | Consequence |
|---|---|
| Comparing a year in progress with a full year | Retention looks as if it collapsed |
| Calendar years for a July fiscal year | Every figure differs from finance's |
| Pledges or soft credits mixed into the file | Donors and revenue double-counted |
| Quoting the first year's New donors | Most of them were not new |
| Reading a revenue trend without the concentration figures | One donor mistaken for a trend |
| Running on contact-level ids when households give jointly | Retention understated |
