#!/usr/bin/env python3
"""
donor-file-health - the standard health metrics of a donor file, from a gift table.

Input: a CSV with one row per gift and at least a donor id, a gift date and an
amount. Output: a Markdown report, and optionally the full results as JSON and a
donor-level CSV.

Every definition used here is written out in SKILL.md. The short version:

  * A donor "gave in a fiscal year" when their net giving in that year is above zero.
    Refunds (negative amounts) are netted against gifts.
  * Fiscal years are named for the calendar year in which they end.
  * A fiscal year is reported as complete only when the data runs to its end.
    A year in progress is reported separately, against the same point a year earlier.

Usage:
  file_health.py gifts.csv
  file_health.py gifts.csv --fy-start-month 7 --json health.json --donors-out donors.csv

Standard library only.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

csv.field_size_limit(10 ** 9)

GIVING = ("Multi-Year Active", "Two Year Active", "New", "Active")
NOT_GIVING = ("Lapsed", "Deeply Lapsed", "Lost", "Off File")
CATEGORIES = GIVING + NOT_GIVING
STAGES = ("New", "Retained", "Reactivated", "Reacquired")
DEFAULT_BANDS = (100, 250, 1000, 5000, 25000)
COMPLETE_GRACE_DAYS = 6          # a year counts as complete if data runs to within this of its end

DONOR_HINT = re.compile(r"(donor|contact|account|constituent|supporter|customer|member).*\bid\b|^(donor|contact"
                        r"|constituent|supporter)$", re.I)
DATE_HINT = re.compile(r"(close|gift|donation|transaction|received|payment)?\s*date\b", re.I)
AMOUNT_HINT = re.compile(r"\b(amount|gift\s*amount|donation|revenue|value|total)\b", re.I)
RECUR_HINT = re.compile(r"\b(recurring|monthly|sustainer|subscription)\b", re.I)
TRUE = {"true", "yes", "y", "1", "t", "recurring", "monthly"}

DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%Y%m%d", "%d-%b-%Y", "%b %d, %Y")
DAYFIRST_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%Y%m%d", "%d-%b-%Y")


# --- parsing ------------------------------------------------------------------
def parse_date(value: str, dayfirst: bool = False):
    v = value.strip()
    if not v:
        return None
    v = re.split(r"[T ](?=\d{1,2}:)", v, maxsplit=1)[0]      # drop a time of day
    for fmt in (DAYFIRST_FORMATS if dayfirst else DATE_FORMATS):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    return None


def parse_amount(value: str):
    v = value.strip()
    if not v:
        return None
    negative = v.startswith("(") and v.endswith(")") or v.startswith("-") or v.endswith("-")
    v = re.sub(r"[^\d.,]", "", v)
    if not v:
        return None
    if "," in v and "." in v:
        v = v.replace(",", "") if v.rfind(".") > v.rfind(",") else v.replace(".", "").replace(",", ".")
    elif "," in v:
        # "1,234" is thousands; "12,50" is a decimal comma
        v = v.replace(",", ".") if re.fullmatch(r"\d+,\d{1,2}", v) else v.replace(",", "")
    try:
        amount = float(v)
    except ValueError:
        return None
    return -amount if negative else amount


def pick_column(header, hint, asked, what, required=True):
    if asked:
        if asked not in header:
            raise SystemExit(f"error: no column named {asked!r}. Columns: {', '.join(header)}")
        return asked
    found = [c for c in header if hint.search(c.strip())]
    if len(found) == 1:
        return found[0]
    if not found:
        if required:
            raise SystemExit(f"error: could not tell which column holds the {what}. "
                             f"Name it with --{what.split()[0]}-col. Columns: {', '.join(header)}")
        return None
    if required:
        raise SystemExit(f"error: more than one column could hold the {what}: {', '.join(found)}. "
                         f"Choose one with --{what.split()[0]}-col.")
    return None


def load_gifts(path, donor_col=None, date_col=None, amount_col=None, recurring_col=None,
               dayfirst=False):
    """Read the gift table. Returns (gifts, quality, columns).

    gifts is a list of (donor, date, amount, recurring) tuples.
    """
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        cols = {
            "donor": pick_column(header, DONOR_HINT, donor_col, "donor id"),
            "date": pick_column(header, DATE_HINT, date_col, "date of each gift"),
            "amount": pick_column(header, AMOUNT_HINT, amount_col, "amount of each gift"),
            "recurring": pick_column(header, RECUR_HINT, recurring_col, "recurring flag", required=False),
        }
        id_col = next((c for c in header if re.search(r"\b(gift|opportunity|transaction|donation)\s*id\b", c, re.I)
                       and c != cols["donor"]), None)
        gifts, q, seen_ids = [], Counter(), set()
        for row in reader:
            q["rows"] += 1
            donor = (row.get(cols["donor"]) or "").strip()
            d = parse_date(row.get(cols["date"]) or "", dayfirst)
            amount = parse_amount(row.get(cols["amount"]) or "")
            if not donor:
                q["missing_donor"] += 1
                continue
            if d is None:
                q["bad_date"] += 1
                continue
            if amount is None:
                q["bad_amount"] += 1
                continue
            if id_col:
                gid = (row.get(id_col) or "").strip()
                if gid and gid in seen_ids:
                    q["duplicate_gift_id"] += 1
                    continue
                seen_ids.add(gid)
            if amount == 0:
                q["zero_amount"] += 1
                continue
            if amount < 0:
                q["negative_amount"] += 1
            recurring = bool(cols["recurring"]) and (row.get(cols["recurring"]) or "").strip().lower() in TRUE
            gifts.append((donor, d, amount, recurring))
    q["used"] = len(gifts)
    return gifts, dict(q), cols


# --- fiscal years -------------------------------------------------------------
def fy_of(d: date, start_month: int = 1) -> int:
    """Fiscal year of a date. Years are named for the calendar year they end in."""
    return d.year if start_month == 1 or d.month < start_month else d.year + 1


def fy_start(fy: int, start_month: int = 1) -> date:
    return date(fy, 1, 1) if start_month == 1 else date(fy - 1, start_month, 1)


def fy_end(fy: int, start_month: int = 1) -> date:
    return fy_start(fy + 1, start_month) - timedelta(days=1)


def same_point_last_year(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:                       # 29 February
        return d.replace(year=d.year - 1, day=28)


# --- lifecycle ----------------------------------------------------------------
def category(years_given: set, first_fy: int, fy: int):
    """Lifecycle category of a donor in a fiscal year. First match wins.

    Returns None for a year before the donor's first gift.
    """
    if fy < first_fy:
        return None
    if fy in years_given:
        if fy - 1 in years_given and fy - 2 in years_given:
            return "Multi-Year Active"
        if fy - 1 in years_given:
            return "Two Year Active"
        if first_fy == fy:
            return "New"
        return "Active"
    gap = fy - max(y for y in years_given if y < fy)
    if gap <= 2:
        return "Lapsed"
    if gap <= 4:
        return "Deeply Lapsed"
    if gap <= 9:
        return "Lost"
    return "Off File"


def stage(years_given: set, first_fy: int, fy: int) -> str:
    """How a donor who gave in a fiscal year arrived there. Blank if they did not give."""
    if fy not in years_given:
        return ""
    if first_fy == fy:
        return "New"
    gap = fy - max(y for y in years_given if y < fy)
    if gap == 1:
        return "Retained"
    return "Reactivated" if gap <= 5 else "Reacquired"


def ratio(a, b):
    return (a / b) if b else None


def share_of_top(amounts_desc, fraction):
    n = max(1, round(len(amounts_desc) * fraction))
    total = sum(amounts_desc)
    return ratio(sum(amounts_desc[:n]), total)


def donors_to_reach(amounts_desc, fraction):
    total, running = sum(amounts_desc), 0.0
    for i, a in enumerate(amounts_desc, 1):
        running += a
        if running >= total * fraction:
            return i
    return len(amounts_desc)


# --- the analysis -------------------------------------------------------------
def analyze(gifts, start_month=1, as_of=None, bands=DEFAULT_BANDS):
    """All metrics, as one JSON-ready dict."""
    if not gifts:
        raise SystemExit("error: no usable gifts in the file")
    as_of = as_of or max(g[1] for g in gifts)
    future = sum(1 for g in gifts if g[1] > as_of)
    gifts = [g for g in gifts if g[1] <= as_of]

    net = defaultdict(lambda: defaultdict(float))        # donor -> fy -> net amount
    count = defaultdict(int)                              # fy -> gifts
    recurring = defaultdict(set)                          # fy -> donors with a recurring gift
    by_donor_dates = defaultdict(list)
    for donor, d, amount, rec in gifts:
        fy = fy_of(d, start_month)
        net[donor][fy] += amount
        if amount > 0:
            count[fy] += 1
            by_donor_dates[donor].append(d)
            if rec:
                recurring[fy].add(donor)

    given = {donor: {fy for fy, a in years.items() if a > 0.005} for donor, years in net.items()}
    given = {d: ys for d, ys in given.items() if ys}
    first = {d: min(ys) for d, ys in given.items()}
    if not given:
        raise SystemExit("error: no donor has net giving above zero")

    first_fy, last_fy = min(first.values()), fy_of(as_of, start_month)
    current_complete = as_of >= fy_end(last_fy, start_month) - timedelta(days=COMPLETE_GRACE_DAYS)
    last_complete = last_fy if current_complete else last_fy - 1
    all_years = list(range(first_fy, last_fy + 1))
    complete_years = [y for y in all_years if y <= last_complete]

    donors_in = {fy: {d for d, ys in given.items() if fy in ys} for fy in all_years}
    revenue = {fy: sum(net[d][fy] for d in donors_in[fy]) for fy in all_years}

    # ---- per year ----
    years = []
    for fy in all_years:
        ds = donors_in[fy]
        amounts = sorted((net[d][fy] for d in ds), reverse=True)
        cats, stages = Counter(), Counter()
        stage_revenue = Counter()
        for d, ys in given.items():
            c = category(ys, first[d], fy)
            if c:
                cats[c] += 1
            s = stage(ys, first[d], fy)
            if s:
                stages[s] += 1
                stage_revenue[s] += net[d][fy]
        prior = donors_in.get(fy - 1, set())
        row = {
            "fiscal_year": fy,
            "start": fy_start(fy, start_month).isoformat(), "end": fy_end(fy, start_month).isoformat(),
            "complete": fy <= last_complete,
            "donors": len(ds), "gifts": count[fy], "revenue": round(revenue[fy], 2),
            "revenue_per_donor": round(revenue[fy] / len(ds), 2) if ds else None,
            "median_donor_total": round(statistics.median(amounts), 2) if amounts else None,
            "gifts_per_donor": round(count[fy] / len(ds), 2) if ds else None,
            "categories": {c: cats[c] for c in CATEGORIES},
            "stages": {s: stages[s] for s in STAGES},
            "stage_revenue": {s: round(stage_revenue[s], 2) for s in STAGES},
            "recurring_donors": len(recurring[fy] & ds),
        }
        if fy > first_fy:
            kept = prior & ds
            new_prior = {d for d in prior if first[d] == fy - 1}
            lapsed_pool = {d for d, ys in given.items() if first[d] < fy - 1 and fy - 1 not in ys}
            rec_prior = recurring[fy - 1] & prior
            prior_revenue = revenue[fy - 1]
            gained = stages["New"] + stages["Reactivated"] + stages["Reacquired"]
            lost = len(prior - ds)
            up = sum(max(0.0, net[d][fy] - net[d][fy - 1]) for d in kept)
            down = sum(max(0.0, net[d][fy - 1] - net[d][fy]) for d in kept)
            lapsed_rev = sum(net[d][fy - 1] for d in prior - ds)
            new_rev = stage_revenue["New"]
            back_rev = stage_revenue["Reactivated"] + stage_revenue["Reacquired"]
            row["retention"] = {
                "donor": ratio(len(kept), len(prior)),
                "new_donor": ratio(len(new_prior & ds), len(new_prior)),
                "repeat_donor": ratio(len((prior - new_prior) & ds), len(prior - new_prior)),
                "recurring_donor": ratio(len(rec_prior & ds), len(rec_prior)),
                "one_time_donor": ratio(len((prior - rec_prior) & ds), len(prior - rec_prior)),
                "dollar": ratio(sum(net[d][fy] for d in kept), prior_revenue),
                "recapture": ratio(stages["Reactivated"] + stages["Reacquired"], len(lapsed_pool)),
                "prior_year_donors": len(prior), "retained_donors": len(kept),
            }
            row["quick_ratio"] = {
                "donor": ratio(gained, lost),
                "dollar": ratio(new_rev + back_rev + up, lapsed_rev + down),
                "donors_gained": gained, "donors_lost": lost,
            }
            row["waterfall"] = {
                "prior_revenue": round(prior_revenue, 2), "new": round(new_rev, 2),
                "recaptured": round(back_rev, 2), "upgrades": round(up, 2),
                "downgrades": round(-down, 2), "lapsed": round(-lapsed_rev, 2),
                "revenue": round(revenue[fy], 2),
            }
        if amounts:
            edges = list(bands)
            labels = ([f"under {edges[0]:,}"] + [f"{a:,} to {b - 1:,}" for a, b in zip(edges, edges[1:])]
                      + [f"{edges[-1]:,} and over"])
            band_rows = [{"band": lab, "donors": 0, "revenue": 0.0} for lab in labels]
            for a in amounts:
                i = sum(1 for e in edges if a >= e)
                band_rows[i]["donors"] += 1
                band_rows[i]["revenue"] += a
            for b in band_rows:
                b["revenue"] = round(b["revenue"], 2)
                b["donor_share"] = ratio(b["donors"], len(amounts))
                b["revenue_share"] = ratio(b["revenue"], revenue[fy])
            row["bands"] = band_rows
            row["concentration"] = {
                "top_1pct_share": share_of_top(amounts, 0.01),
                "top_10pct_share": share_of_top(amounts, 0.10),
                "top_10_donors_share": ratio(sum(amounts[:10]), revenue[fy]),
                "largest_donor_share": ratio(amounts[0], revenue[fy]),
                "donors_for_half": donors_to_reach(amounts, 0.5),
                "donors_for_80pct": donors_to_reach(amounts, 0.8),
            }
        years.append(row)

    # ---- cohorts ----
    cohorts = []
    for cfy in all_years:
        members = [d for d, f in first.items() if f == cfy]
        if not members:
            continue
        active, cumulative, running = [], [], 0.0
        for fy in range(cfy, last_fy + 1):
            giving = [d for d in members if fy in given[d]]
            active.append(ratio(len(giving), len(members)))
            running += sum(net[d][fy] for d in giving)
            cumulative.append(round(running / len(members), 2))
        cohorts.append({"cohort": cfy, "donors": len(members), "active_share": active,
                        "cumulative_revenue_per_donor": cumulative,
                        "last_year_complete": last_fy <= last_complete})

    # ---- first to second gift ----
    second = []
    for cfy in all_years:
        mature = converted = immature = 0
        gaps = []
        for d, f in first.items():
            if f != cfy:
                continue
            dates = sorted(set(by_donor_dates[d]))
            # the first gift of the first giving year, not a refunded earlier one
            dates = [x for x in dates if fy_of(x, start_month) >= cfy]
            d1 = dates[0]
            if d1 + timedelta(days=365) > as_of:
                immature += 1
                continue
            mature += 1
            if len(dates) > 1 and (dates[1] - d1).days <= 365:
                converted += 1
                gaps.append((dates[1] - d1).days)
        second.append({"cohort": cfy, "new_donors_with_a_full_year": mature, "gave_again_within_a_year": converted,
                       "rate": ratio(converted, mature), "median_days_to_second_gift":
                       statistics.median(gaps) if gaps else None, "too_recent_to_judge": immature})

    # ---- year in progress ----
    in_progress = None
    if not current_complete and last_fy - 1 >= first_fy:
        cut = same_point_last_year(as_of)
        start_prev = fy_start(last_fy - 1, start_month)
        ytd_now, ytd_prev = defaultdict(float), defaultdict(float)
        for donor, d, amount, _ in gifts:
            if fy_of(d, start_month) == last_fy:
                ytd_now[donor] += amount
            elif start_prev <= d <= cut:
                ytd_prev[donor] += amount
        now_d = {d for d, a in ytd_now.items() if a > 0.005}
        prev_d = {d for d, a in ytd_prev.items() if a > 0.005}
        base = donors_in[last_fy - 1]
        base_prev = donors_in.get(last_fy - 2, set())
        in_progress = {
            "fiscal_year": last_fy, "through": as_of.isoformat(), "compared_through": cut.isoformat(),
            "share_of_year_elapsed": ((as_of - fy_start(last_fy, start_month)).days + 1)
            / ((fy_end(last_fy, start_month) - fy_start(last_fy, start_month)).days + 1),
            "revenue": round(sum(ytd_now[d] for d in now_d), 2),
            "revenue_same_point_last_year": round(sum(ytd_prev[d] for d in prev_d), 2),
            "donors": len(now_d), "donors_same_point_last_year": len(prev_d),
            "renewed_so_far": ratio(len(base & now_d), len(base)),
            "renewed_by_same_point_last_year": ratio(len(base_prev & prev_d), len(base_prev)) if base_prev else None,
        }

    # ---- what the data cannot support ----
    notes = []
    notes.append(f"History starts in fiscal year {first_fy}. Every donor who gave that year is counted as "
                 f"New, although many will have given before the data begins. Treat {first_fy} New and "
                 f"cohort figures as a mix of new and existing donors.")
    earliest = min(g[1] for g in gifts)
    if (earliest - fy_start(first_fy, start_month)).days > 31:
        notes.append(f"The first gift is dated {earliest.isoformat()}, so fiscal year {first_fy} is only partly "
                     f"covered. Its totals are low and retention into {first_fy + 1} is overstated.")
    if last_complete - first_fy < 2:
        notes.append("Fewer than three complete fiscal years: Multi-Year Active cannot be told apart from "
                     "Two Year Active in the earliest years.")
    if last_complete - first_fy < 6:
        notes.append(f"The data covers {last_complete - first_fy + 1} complete fiscal years. Reacquired (back "
                     f"after 6 or more years) and Off File (no gift for 10 years) cannot occur yet, so "
                     f"Reactivated and Lost are overstated relative to a longer history.")
    elif last_complete - first_fy < 10:
        notes.append("Fewer than 11 fiscal years of history: Off File cannot occur yet, and Reacquired is "
                     "undercounted in the earlier years.")
    if not current_complete:
        notes.append(f"Fiscal year {last_fy} is in progress (data through {as_of.isoformat()}). Its lifecycle "
                     f"counts and retention are not final and are left out of year-over-year comparisons.")
    if future:
        notes.append(f"{future:,} gift(s) dated after {as_of.isoformat()} were left out.")

    return {
        "as_of": as_of.isoformat(), "fiscal_year_start_month": start_month,
        "first_fiscal_year": first_fy, "last_complete_fiscal_year": last_complete,
        "donors_ever": len(given), "years": years, "cohorts": cohorts,
        "first_to_second_gift": second, "year_in_progress": in_progress, "notes": notes,
    }


def donor_rows(gifts, start_month, fy, as_of=None):
    """One row per donor for a fiscal year: category, stage and giving."""
    as_of = as_of or max(g[1] for g in gifts)
    net, last_date = defaultdict(lambda: defaultdict(float)), {}
    for donor, d, amount, _ in gifts:
        if d > as_of:
            continue
        net[donor][fy_of(d, start_month)] += amount
        if amount > 0 and (donor not in last_date or d > last_date[donor]):
            last_date[donor] = d
    rows = []
    for donor, yrs in net.items():
        ys = {y for y, a in yrs.items() if a > 0.005}
        if not ys or min(ys) > fy:
            continue
        f = min(ys)
        rows.append({
            "donor_id": donor, "fiscal_year": fy,
            "lifecycle_category": category(ys, f, fy), "lifecycle_stage": stage(ys, f, fy),
            "first_gift_fiscal_year": f, "years_given": len([y for y in ys if y <= fy]),
            "giving_this_year": round(yrs.get(fy, 0.0), 2) if fy in ys else 0,
            "giving_prior_year": round(yrs.get(fy - 1, 0.0), 2) if fy - 1 in ys else 0,
            "lifetime_giving": round(sum(a for y, a in yrs.items() if y in ys and y <= fy), 2),
            "last_gift_date": last_date[donor].isoformat() if donor in last_date else "",
        })
    return sorted(rows, key=lambda r: -r["lifetime_giving"])


# --- report -------------------------------------------------------------------
def pct(x, digits=1):
    return "n/a" if x is None else f"{x * 100:.{digits}f}%"


def change(x, digits=1):
    return "n/a" if x is None else f"{x * 100:+.{digits}f}%"


def money(x):
    return "n/a" if x is None else (f"-${-x:,.0f}" if x < 0 else f"${x:,.0f}")


def num(x, digits=2):
    return "n/a" if x is None else f"{x:.{digits}f}"


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" if i == 0 else "---:" for i in range(len(header))) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def render(res, quality=None, cols=None, source=""):
    years = {y["fiscal_year"]: y for y in res["years"]}
    lc = res["last_complete_fiscal_year"]
    cur = years.get(lc)
    L = []
    L.append(f"# Donor file health{': ' + source if source else ''}")
    m = res["fiscal_year_start_month"]
    L.append(f"\nData through {res['as_of']}. Fiscal year starts in month {m}"
             + (" (calendar year)." if m == 1 else "; years are named for the year they end in.")
             + f" {res['donors_ever']:,} donors with net giving above zero.")

    if cur and "retention" in cur:
        r, q, w = cur["retention"], cur["quick_ratio"], cur["waterfall"]
        prev = years[lc - 1]
        L.append(f"\n## Fiscal year {lc} at a glance\n")
        L.append(f"- **{cur['donors']:,} donors gave {money(cur['revenue'])}**, against {prev['donors']:,} donors "
                 f"and {money(prev['revenue'])} the year before "
                 f"({change(ratio(cur['donors'] - prev['donors'], prev['donors']))} donors, "
                 f"{change(ratio(cur['revenue'] - prev['revenue'], prev['revenue']))} revenue).")
        L.append(f"- **Donor retention {pct(r['donor'])}**: {r['retained_donors']:,} of {r['prior_year_donors']:,} "
                 f"donors from {lc - 1} gave again. First-year donors {pct(r['new_donor'])}, "
                 f"repeat donors {pct(r['repeat_donor'])}.")
        L.append(f"- **Dollar retention {pct(r['dollar'])}**: what last year's donors gave this year, as a share "
                 f"of last year's revenue.")
        L.append(f"- **Quick ratio {num(q['donor'])}** by donors ({q['donors_gained']:,} gained for "
                 f"{q['donors_lost']:,} lost) and **{num(q['dollar'])}** by dollars. Above 1 the file is growing.")
        c = cur["concentration"]
        L.append(f"- **Concentration**: the top 10% of donors gave {pct(c['top_10pct_share'])} of revenue; "
                 f"{c['donors_for_half']:,} donors gave half of it.")

    L.append("\n## Year by year\n")
    L.append(table(["Fiscal year", "Donors", "Gifts", "Revenue", "Per donor", "Median donor", "Donor retention",
                    "Dollar retention", "Quick ratio"],
                   [[f"{y['fiscal_year']}{'' if y['complete'] else ' (in progress)'}", f"{y['donors']:,}",
                     f"{y['gifts']:,}", money(y["revenue"]), money(y["revenue_per_donor"]),
                     money(y["median_donor_total"]),
                     pct(y["retention"]["donor"]) if "retention" in y and y["complete"] else "",
                     pct(y["retention"]["dollar"]) if "retention" in y and y["complete"] else "",
                     num(y["quick_ratio"]["donor"]) if "quick_ratio" in y and y["complete"] else ""]
                    for y in res["years"]]))

    ip = res["year_in_progress"]
    if ip:
        L.append(f"\n## Fiscal year {ip['fiscal_year']} so far\n")
        L.append(f"Through {ip['through']} ({pct(ip['share_of_year_elapsed'], 0)} of the year), compared with the "
                 f"prior year through {ip['compared_through']}.\n")
        L.append(table(["", "This year", "Same point last year", "Change"], [
            ["Revenue", money(ip["revenue"]), money(ip["revenue_same_point_last_year"]),
             change(ratio(ip["revenue"] - ip["revenue_same_point_last_year"], ip["revenue_same_point_last_year"]))],
            ["Donors", f"{ip['donors']:,}", f"{ip['donors_same_point_last_year']:,}",
             change(ratio(ip["donors"] - ip["donors_same_point_last_year"], ip["donors_same_point_last_year"]))],
            ["Last year's donors who have given again", pct(ip["renewed_so_far"]),
             pct(ip["renewed_by_same_point_last_year"]), ""]]))

    L.append("\n## Where this year's donors came from\n")
    L.append(table(["Fiscal year"] + list(STAGES) + ["New revenue", "Retained revenue", "Recaptured revenue"],
                   [[y["fiscal_year"]] + [f"{y['stages'][s]:,}" for s in STAGES]
                    + [money(y["stage_revenue"]["New"]), money(y["stage_revenue"]["Retained"]),
                       money(y["stage_revenue"]["Reactivated"] + y["stage_revenue"]["Reacquired"])]
                    for y in res["years"] if y["complete"]]))

    L.append("\n## Lifecycle categories\n")
    L.append("Every donor who has ever given, classified at the end of each fiscal year.\n")
    L.append(table(["Fiscal year"] + list(CATEGORIES),
                   [[y["fiscal_year"]] + [f"{y['categories'][c]:,}" for c in CATEGORIES]
                    for y in res["years"] if y["complete"]]))

    if cur and "waterfall" in cur:
        w = cur["waterfall"]
        L.append(f"\n## Revenue bridge, {lc - 1} to {lc}\n")
        L.append(table(["Step", "Amount"], [
            [f"{lc - 1} revenue", money(w["prior_revenue"])],
            ["New donors", money(w["new"])], ["Recaptured donors", money(w["recaptured"])],
            ["Retained donors giving more", money(w["upgrades"])],
            ["Retained donors giving less", money(w["downgrades"])],
            ["Donors who did not give again", money(w["lapsed"])],
            [f"{lc} revenue", money(w["revenue"])]]))

    if cur and "retention" in cur:
        r = cur["retention"]
        L.append(f"\n## Retention detail, fiscal year {lc}\n")
        rows = [["All donors", pct(r["donor"])], ["First-year donors", pct(r["new_donor"])],
                ["Repeat donors", pct(r["repeat_donor"])]]
        if years[lc - 1]["recurring_donors"]:
            rows += [["Donors with a recurring gift last year", pct(r["recurring_donor"])],
                     ["Donors without one", pct(r["one_time_donor"])]]
        rows += [["Lapsed donors recaptured", pct(r["recapture"])]]
        L.append(table(["Group", "Gave again"], rows))

    L.append("\n## Cohort retention\n")
    L.append("Share of each first-gift cohort that gave in each later year. Year 0 is the first year.\n")
    width = max(len(c["active_share"]) for c in res["cohorts"])
    rows = []
    for c in res["cohorts"]:
        cells = []
        for k in range(width):
            if k >= len(c["active_share"]):
                cells.append("")
            else:
                mark = "*" if (c["cohort"] + k) > lc else ""
                cells.append(pct(c["active_share"][k], 0) + mark)
        rows.append([c["cohort"], f"{c['donors']:,}"] + cells
                    + [money(c["cumulative_revenue_per_donor"][-1])])
    L.append(table(["Cohort", "Donors"] + [f"Yr {k}" for k in range(width)] + ["Revenue per donor to date"], rows))
    if res["year_in_progress"]:
        L.append("\n\\* year in progress")

    L.append("\n## First gift to second gift\n")
    L.append("New donors who gave again within 365 days of their first gift. Only donors whose first gift is at "
             "least a year old are counted.\n")
    L.append(table(["Cohort", "New donors with a full year", "Gave again", "Rate", "Median days", "Too recent"],
                   [[s["cohort"], f"{s['new_donors_with_a_full_year']:,}", f"{s['gave_again_within_a_year']:,}",
                     pct(s["rate"]), "n/a" if s["median_days_to_second_gift"] is None
                     else f"{s['median_days_to_second_gift']:.0f}", f"{s['too_recent_to_judge']:,}"]
                    for s in res["first_to_second_gift"]]))

    if cur and "bands" in cur:
        L.append(f"\n## Giving levels, fiscal year {lc}\n")
        L.append(table(["Donor's total for the year", "Donors", "Share of donors", "Revenue", "Share of revenue"],
                       [[b["band"], f"{b['donors']:,}", pct(b["donor_share"]), money(b["revenue"]),
                         pct(b["revenue_share"])] for b in cur["bands"]]))
        c = cur["concentration"]
        L.append(f"\nTop 1% of donors: {pct(c['top_1pct_share'])} of revenue. Top 10 donors: "
                 f"{pct(c['top_10_donors_share'])}. Largest donor: {pct(c['largest_donor_share'])}. "
                 f"{c['donors_for_80pct']:,} donors gave 80% of revenue.")

    L.append("\n## Read this before quoting a number\n")
    for n in res["notes"]:
        L.append(f"- {n}")
    if quality:
        q = quality
        parts = [f"{q.get('rows', 0):,} rows read, {q.get('used', 0):,} used"]
        for key, label in (("missing_donor", "no donor id"), ("bad_date", "unreadable date"),
                           ("bad_amount", "unreadable amount"), ("zero_amount", "zero amount"),
                           ("duplicate_gift_id", "repeated gift id")):
            if q.get(key):
                parts.append(f"{q[key]:,} skipped for {label}")
        if q.get("negative_amount"):
            parts.append(f"{q['negative_amount']:,} negative amounts netted against giving")
        L.append("- Data: " + "; ".join(parts) + ".")
    if cols:
        L.append(f"- Columns used: donor `{cols['donor']}`, date `{cols['date']}`, amount `{cols['amount']}`"
                 + (f", recurring `{cols['recurring']}`" if cols.get("recurring") else "") + ".")
    L.append("- A donor is whatever the donor id column identifies. If spouses or duplicate records have "
             "separate ids, donor counts are overstated and retention understated.")
    L.append("- Soft credits, pledges and matching gifts are counted only if they are rows in the file.")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Donor file health metrics from a gift table.")
    p.add_argument("gifts", help="CSV with one row per gift")
    p.add_argument("--donor-col")
    p.add_argument("--date-col")
    p.add_argument("--amount-col")
    p.add_argument("--recurring-col")
    p.add_argument("--fy-start-month", type=int, default=1, choices=range(1, 13), metavar="1-12",
                   help="first month of the fiscal year (default 1, the calendar year)")
    p.add_argument("--as-of", help="ignore gifts after this date, YYYY-MM-DD (default: the latest gift)")
    p.add_argument("--dayfirst", action="store_true", help="read 03/04/2025 as 3 April")
    p.add_argument("--bands", default=",".join(str(b) for b in DEFAULT_BANDS),
                   help="giving-level boundaries, comma-separated")
    p.add_argument("--json", help="write the full results here")
    p.add_argument("--donors-out", help="write one row per donor for a fiscal year here")
    p.add_argument("--donors-fy", type=int, help="fiscal year for --donors-out (default: last complete)")
    p.add_argument("-o", "--output", help="write the report here instead of printing it")
    a = p.parse_args(argv)

    if not Path(a.gifts).exists():
        print(f"error: {a.gifts} not found", file=sys.stderr)
        return 1
    as_of = None
    if a.as_of:
        as_of = parse_date(a.as_of)
        if as_of is None:
            print("error: --as-of must be YYYY-MM-DD", file=sys.stderr)
            return 1
    try:
        bands = tuple(sorted(int(float(b)) for b in a.bands.split(",") if b.strip()))
    except ValueError:
        print("error: --bands must be numbers separated by commas", file=sys.stderr)
        return 1

    gifts, quality, cols = load_gifts(a.gifts, a.donor_col, a.date_col, a.amount_col, a.recurring_col, a.dayfirst)
    res = analyze(gifts, a.fy_start_month, as_of, bands)
    res["data_quality"], res["columns"] = quality, cols
    report = render(res, quality, cols, Path(a.gifts).name)
    if a.output:
        Path(a.output).write_text(report, encoding="utf-8")
        print(f"report -> {a.output}")
    else:
        print(report)
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(f"results -> {a.json}", file=sys.stderr)
    if a.donors_out:
        fy = a.donors_fy or res["last_complete_fiscal_year"]
        rows = donor_rows(gifts, a.fy_start_month, fy, as_of)
        with open(a.donors_out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["donor_id"])
            w.writeheader()
            w.writerows(rows)
        print(f"{len(rows):,} donors -> {a.donors_out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
