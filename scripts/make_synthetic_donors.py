#!/usr/bin/env python3
"""Generate a synthetic donor file for trying, testing and validating the skills.

Every person, address and message is invented. Nothing here comes from a real
organization. The same --seed always produces the same files.

Outputs (written to --out, default ./synthetic):

  contacts.csv         one row per CRM contact, the shape of a typical CRM export
  gifts.csv            one row per gift: Gift ID, Donor ID, Close Date, Amount, ...
  outreach.csv         a messy outreach list to match against contacts.csv
  truth_duplicates.csv which contacts are duplicates of which (ground truth)
  truth_outreach.csv   which contact each outreach row really is (ground truth)
  truth_tributes.csv   the person names embedded in each tribute message

The file is built to behave like a real donor file, including the awkward parts:

  * donors join in yearly cohorts, renew at rates that rise with tenure, lapse,
    and sometimes come back after one or more years away
  * a share of donors give monthly and churn month by month
  * gift sizes are heavy-tailed, with a few very large donors
  * a few gifts are refunded (a negative row), and a few donors only ever refund
  * names include hyphens, apostrophes, accents, suffixes and single-word names
  * some contacts are duplicates: a nickname, a typo, a second email address
  * ZIP codes include New England codes that lose their leading zero in a CSV

Standard library only.

Usage:
  python3 scripts/make_synthetic_donors.py                    # 5,000 donors
  python3 scripts/make_synthetic_donors.py --donors 50000 --out /tmp/big
  python3 scripts/make_synthetic_donors.py --first-year 2015 --last-year 2026
"""
from __future__ import annotations

import argparse
import csv
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

FIRST_NAMES = (
    "James Mary Robert Patricia John Jennifer Michael Linda David Elizabeth William Barbara "
    "Richard Susan Joseph Jessica Thomas Sarah Charles Karen Christopher Nancy Daniel Lisa "
    "Matthew Margaret Anthony Sandra Mark Ashley Donald Kimberly Steven Emily Paul Donna "
    "Andrew Michelle Joshua Carol Kenneth Amanda Kevin Melissa Brian Deborah George Stephanie "
    "Edward Rebecca Ronald Laura Timothy Cynthia Jason Kathleen Jeffrey Amy Ryan Angela "
    "Jacob Anna Gary Katherine Nicholas Victoria Eric Samuel Benjamin Gregory Alexander "
    "Lawrence Andrea Priya Wei Aisha Mateo Sofia Hiroshi Fatima Olu Ingrid Dmitri Chen "
    "Amara Rafael Leila Kwame Yuki Zainab Luca Noor Diego Mei Tariq Nia Sven Rosa Imani "
    "José Zoë Renée André Björn Chloé Mary-Anne Jean-Luc Anne-Marie"
).split()

LAST_NAMES = (
    "Smith Johnson Williams Brown Jones Garcia Miller Davis Rodriguez Martinez Hernandez "
    "Lopez Gonzalez Wilson Anderson Thomas Taylor Moore Jackson Martin Lee Perez Thompson "
    "White Harris Sanchez Clark Ramirez Lewis Robinson Walker Young Allen King Wright Scott "
    "Torres Nguyen Hill Flores Green Adams Nelson Baker Hall Rivera Campbell Mitchell Carter "
    "Roberts Gomez Phillips Evans Turner Diaz Parker Cruz Edwards Collins Reyes Stewart "
    "Morris Morales Murphy Cook Rogers Gutierrez Ortiz Morgan Cooper Peterson Bailey Reed "
    "Kelly Howard Ramos Kim Cox Ward Richardson Watson Brooks Chavez Wood James Bennett "
    "Gray Mendoza Ruiz Hughes Price Alvarez Castillo Sanders Patel Myers Long Ross Foster "
    "Okafor Nakamura Haddad Kowalski Lindqvist Achebe Ivanov Moreau Schneider Rossi Tanaka "
    "O'Brien O'Connor D'Angelo McAllister MacDonald Van_Dyke De_la_Cruz St._James "
    "Smith-Jones Garcia-Lopez Nguyen-Tran Muñoz Peña Núñez Müller Åberg"
).split()
LAST_NAMES = [n.replace("_", " ") for n in LAST_NAMES]

# first name -> common short form, used for duplicate and outreach variants
NICKNAMES = {
    "Robert": "Bob", "Katherine": "Katie", "William": "Bill", "James": "Jim",
    "Michael": "Mike", "David": "Dave", "Steven": "Steve", "Christopher": "Chris",
    "Thomas": "Tom", "Daniel": "Dan", "Matthew": "Matt", "Andrew": "Andy",
    "Nicholas": "Nick", "Samuel": "Sam", "Joseph": "Joe", "Benjamin": "Ben",
    "Alexander": "Alex", "Anthony": "Tony", "Edward": "Ed", "Gregory": "Greg",
    "Kenneth": "Ken", "Lawrence": "Larry", "Richard": "Rick", "Elizabeth": "Liz",
    "Susan": "Sue", "Margaret": "Meg", "Patricia": "Pat", "Cynthia": "Cindy",
    "Jennifer": "Jen", "Victoria": "Vicky", "Andrea": "Andi",
}

# Names that never appear in contacts.csv. A share of tribute messages use them, because
# the people honoured in a tribute are often not donors themselves.
HELD_OUT_FIRST = "Beatrix Cormac Delphine Ezekiel Florian Gwendolyn Horatio Isolde Leopold Marguerite".split()
HELD_OUT_LAST = "Abernathy Beaumont Castellanos Drummond Ellingsworth Fitzwilliam Galloway Hawthorne".split()

SUFFIXES = ["Jr.", "Sr.", "III"]
STREETS = "Maple Oak Cedar Elm Pine Birch Walnut Willow Chestnut Juniper Laurel Linden".split()
STREET_TYPES = ["St", "Ave", "Rd", "Ln", "Dr", "Ct", "Way"]
# (city, state, zip prefix as 3 digits). The first rows are New England codes that
# start with zero, which spreadsheets and CSV exports commonly truncate.
PLACES = [
    ("Greenwich", "CT", "068"), ("Hartford", "CT", "061"), ("Boston", "MA", "021"),
    ("Portland", "ME", "041"), ("Newark", "NJ", "071"), ("Burlington", "VT", "054"),
    ("New York", "NY", "100"), ("Philadelphia", "PA", "191"), ("Atlanta", "GA", "303"),
    ("Chicago", "IL", "606"), ("Austin", "TX", "787"), ("Denver", "CO", "802"),
    ("Seattle", "WA", "981"), ("Portland", "OR", "972"), ("San Francisco", "CA", "941"),
    ("Nashville", "TN", "372"), ("Minneapolis", "MN", "554"), ("Reese", "MI", "487"),
]
STAFF = ["Morgan Ellery", "Devon Hartwell", "Priya Raman", "Sam Okonkwo", "Lena Fischer"]
CHANNELS = ["web", "email", "direct-mail", "event", "peer-to-peer", "paid-social", "major-gifts"]
EMAIL_DOMAINS = ["example.com", "example.org", "example.net"]

TRIBUTE_TEMPLATES = [
    ("In honor of {full}", "full"),
    ("In memory of {full}", "full"),
    ("In loving memory of {full} - forever in our hearts", "full"),
    ("{full}'s 40th Birthday Campaign", "full"),
    ("Happy Birthday {first}!", "first"),
    ("{first}'s Birthday Wish", "first"),
    ("{first} and {first2} Turn 30", "two_first"),
    ("Team {last} 5K Fun Run", "last"),
    ("The {last} Family Christmas Gift", "last"),
    ("{full} and {full2} Wedding Fund", "two_full"),
    ("Thank you {full} for an amazing year", "full"),
    # Harder: no tribute phrase around the name.
    ("{first} loves this cause", "first"),
    ("Go {first}! You can do it", "first"),
    ("miss you every day, {first}", "first"),
    ("{first} + {first2} 2024", "two_first"),
    ("from {full} with love", "full"),
    ("{last} reunion fundraiser", "last"),
    ("Class of 2019 Annual Challenge", "none"),
    ("Grace and Hope for every family", "none"),
    ("Will you join us this June?", "none"),
    ("Happy Holidays from all of us", "none"),
    ("For Grandma, with love", "none"),
    ("Spring Marathon Team Drive", "none"),
    ("https://example.org/campaigns/12345", "none"),
]

HARD_FROM = next(i for i, (t, _) in enumerate(TRIBUTE_TEMPLATES) if t.startswith("{first} loves"))

OUTREACH_ORGS = ["Riverbend Weekly", "Maple Street Weekly", "The Morning Ledger",
                 "Harbor Light Podcast", "Open Road Review", "Northfield Gazette"]


def weighted(rng: random.Random, pairs):
    total = sum(w for _, w in pairs)
    x = rng.random() * total
    for value, w in pairs:
        x -= w
        if x <= 0:
            return value
    return pairs[-1][0]


def ascii_fold(s: str) -> str:
    table = str.maketrans("éëèêáàâäåÅíïóöôúüñçÉ", "eeeeaaaaaAiiooouuncE")
    return s.translate(table)


def email_for(rng, first, last, n):
    local_first = "".join(c for c in ascii_fold(first).lower() if c.isalpha())
    local_last = "".join(c for c in ascii_fold(last).lower() if c.isalpha())
    style = rng.random()
    if style < 0.55:
        local = f"{local_first}.{local_last}"
    elif style < 0.8:
        local = f"{local_first[:1]}{local_last}"
    else:
        local = f"{local_first}{local_last[:1]}"
    return f"{local}{n}@{rng.choice(EMAIL_DOMAINS)}"


def typo(rng, s: str) -> str:
    """One realistic keyboard slip: swap, drop or double a letter."""
    letters = [i for i, c in enumerate(s) if c.isalpha()]
    if len(letters) < 4:
        return s
    i = rng.choice(letters[1:-1])
    kind = rng.random()
    if kind < 0.4 and i + 1 < len(s) and s[i + 1].isalpha():
        return s[:i] + s[i + 1] + s[i] + s[i + 2:]
    if kind < 0.7:
        return s[:i] + s[i + 1:]
    return s[:i] + s[i] + s[i:]


def lognormal_amount(rng, median, sigma):
    return max(5.0, math.exp(rng.gauss(math.log(median), sigma)))


def round_gift(x: float) -> float:
    """People give round numbers."""
    if x < 100:
        return float(round(x / 5) * 5) or 5.0
    if x < 1000:
        return float(round(x / 25) * 25)
    if x < 10000:
        return float(round(x / 250) * 250)
    return float(round(x / 2500) * 2500)


def build(donors: int, first_year: int, last_year: int, seed: int, as_of: date | None = None):
    rng = random.Random(seed)
    as_of = as_of or date(last_year, 12, 15)
    years = list(range(first_year, last_year + 1))
    # cohort sizes grow about 6% a year
    weights = [1.06 ** i for i in range(len(years))]

    contacts, gifts, dup_truth = [], [], []
    tribute_names: dict[str, dict] = {}
    people = []        # (contact_id, first, last, email) for outreach and tributes
    gift_n = 0
    contact_n = 0

    def new_contact(account_id, account_name, first, last, email, place, owner, extra=None):
        nonlocal contact_n
        contact_n += 1
        cid = f"C-{contact_n:07d}"
        city, state, zip3 = place
        zip_full = f"{zip3}{rng.randrange(100):02d}"
        # A CSV export drops the leading zero about half the time.
        zip_out = zip_full.lstrip("0") if zip_full.startswith("0") and rng.random() < 0.5 else zip_full
        if rng.random() < 0.15:
            zip_out = f"{zip_full}-{rng.randrange(10000):04d}"
        row = {
            "Contact ID": cid, "Account ID": account_id, "Account Name": account_name,
            "First Name": first, "Last Name": last, "Email": email,
            "Alternate Email": "", "Phone": "",
            "Mailing Street": f"{rng.randrange(1, 9900)} {rng.choice(STREETS)} {rng.choice(STREET_TYPES)}",
            "Mailing City": city, "Mailing State": state, "Mailing Zip": zip_out,
            "Account Owner": owner,
            "Boat Owner": "TRUE" if rng.random() < 0.03 else "FALSE",
            "Assignment Status": rng.choice(["Assigned", "Unassigned", "Pending"]),
        }
        if rng.random() < 0.6:
            row["Phone"] = f"({rng.randrange(201, 990)}) 555-01{rng.randrange(100):02d}"
        if rng.random() < 0.12:
            row["Alternate Email"] = email_for(rng, first, last, rng.randrange(10, 99))
        if rng.random() < 0.05:
            row["Mailing Street"] = ""
        if extra:
            row.update(extra)
        contacts.append(row)
        return row

    for d in range(1, donors + 1):
        cohort = weighted(rng, list(zip(years, weights)))
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        if rng.random() < 0.02:
            last = f"{last} {rng.choice(SUFFIXES)}"
        account_id = f"A-{d:07d}"
        place = rng.choice(PLACES)
        owner = rng.choice(STAFF) if rng.random() < 0.25 else ""
        org_donor = rng.random() < 0.03
        if org_donor:
            account_name = f"{rng.choice(LAST_NAMES)} Family Foundation"
        else:
            account_name = f"{last} Household"
        email = email_for(rng, first, last, d)
        primary = new_contact(account_id, account_name, first, last, email, place, owner)
        people.append((primary["Contact ID"], first, last, email))

        if rng.random() < 0.15:                       # a second household member
            first2 = rng.choice(FIRST_NAMES)
            c2 = new_contact(account_id, account_name, first2, last,
                             email_for(rng, first2, last, d), place, owner)
            people.append((c2["Contact ID"], first2, last, c2["Email"]))

        if rng.random() < 0.03:                       # a duplicate of the primary contact
            kind = rng.choice(["nickname", "typo", "email", "case"])
            f2, l2, e2 = first, last, email
            if kind == "nickname" and first in NICKNAMES:
                f2, e2 = NICKNAMES[first], email_for(rng, NICKNAMES[first], last, d)
            elif kind == "typo":
                l2, e2 = typo(rng, last), ""
            elif kind == "email":
                e2 = email_for(rng, first, last, d + 500000)
            else:
                f2, l2, e2 = first.upper(), last.upper(), email.upper()
            dup = new_contact(f"A-D{d:06d}", f"{l2} Household", f2, l2, e2, place, "")
            dup_truth.append({"Contact ID": dup["Contact ID"],
                              "Duplicate Of": primary["Contact ID"], "Kind": kind})

        # --- giving history ---------------------------------------------------
        tier = weighted(rng, [("mass", 0.90), ("mid", 0.085), ("major", 0.015)])
        median = {"mass": 60, "mid": 1500, "major": 25000}[tier]
        channel = "major-gifts" if tier == "major" else rng.choice(CHANNELS[:-1])
        recurring = tier == "mass" and rng.random() < 0.22

        def add_gift(day, amount, is_recurring, tribute=""):
            nonlocal gift_n
            if day > as_of:
                return
            gift_n += 1
            gifts.append({
                "Gift ID": f"G-{gift_n:08d}", "Donor ID": account_id,
                "Close Date": day.isoformat(), "Amount": f"{amount:.2f}",
                "Channel": channel, "Recurring": "TRUE" if is_recurring else "FALSE",
                "Tribute Message": tribute,
            })

        def tribute():
            if rng.random() > 0.08:
                return ""
            template, kind = rng.choice(TRIBUTE_TEMPLATES)
            held_out = rng.random() < 0.3
            firsts, lasts = (HELD_OUT_FIRST, HELD_OUT_LAST) if held_out else (FIRST_NAMES, LAST_NAMES)
            f1, l1 = rng.choice(firsts), rng.choice(lasts)
            f2, l2 = rng.choice(firsts), rng.choice(lasts)
            text = template.format(full=f"{f1} {l1}", full2=f"{f2} {l2}",
                                   first=f1, first2=f2, last=l1)
            names = {"full": [f"{f1} {l1}"], "two_full": [f"{f1} {l1}", f"{f2} {l2}"],
                     "first": [f1], "two_first": [f1, f2], "last": [l1], "none": []}[kind]
            tribute_names[text] = {
                "Tribute Message": text, "Kind": kind.replace("two_", ""),
                "Phrasing": "plain" if TRIBUTE_TEMPLATES.index((template, kind)) >= HARD_FROM else "tribute",
                "Names": " | ".join(names),
                "Names In Contacts": "" if not names else ("no" if held_out else "yes")}
            return text

        start = date(cohort, 1, 1) + timedelta(days=rng.randrange(365))
        if recurring:
            amount = round_gift(lognormal_amount(rng, 30, 0.5))
            day = start
            while day <= as_of:
                add_gift(day, amount, True)
                # churn is steepest in the first months
                months_in = (day.year - start.year) * 12 + day.month - start.month
                if rng.random() < (0.08 if months_in < 3 else 0.02):
                    break
                month = day.month % 12 + 1
                day = date(day.year + (1 if month == 1 else 0), month, min(day.day, 28))
        else:
            # Year-by-year renewal. Probability depends on how many years in a row
            # the donor has given, or how long they have been away.
            streak, gap = 0, 0
            for year in range(cohort, last_year + 1):
                if year == cohort:
                    gives = True
                elif gap == 0:
                    base = {1: 0.32, 2: 0.52, 3: 0.62}.get(streak, 0.70)
                    gives = rng.random() < min(0.92, base + {"mass": 0, "mid": 0.12, "major": 0.18}[tier])
                else:
                    gives = rng.random() < {1: 0.09, 2: 0.05}.get(gap, 0.02)
                if not gives:
                    streak, gap = 0, gap + 1
                    continue
                streak, gap = streak + 1, 0
                n = 1 if rng.random() < 0.75 else rng.randrange(2, 5)
                for k in range(n):
                    if year == cohort and k == 0:
                        day = start
                    else:
                        # giving clusters at the end of the calendar year
                        month = weighted(rng, [(m, 3.5 if m == 12 else 1.6 if m == 11 else 1)
                                               for m in range(1, 13)])
                        day = date(year, month, rng.randrange(1, 29))
                        if year == cohort and day < start:
                            day = start + timedelta(days=rng.randrange(1, 60))
                            if day.year != year:
                                continue
                    amount = round_gift(lognormal_amount(rng, median, 0.8))
                    add_gift(day, amount, False, tribute())
                    if rng.random() < 0.004:          # refunded a few days later
                        add_gift(day + timedelta(days=rng.randrange(1, 20)), -amount, False)

    # --- outreach list, with ground truth ---------------------------------------
    outreach, outreach_truth = [], []
    sample = rng.sample(people, min(len(people), max(40, donors // 25)))
    n_known = len(sample) * 2 // 3
    in_crm = {(f, l) for _, f, l, _ in people}
    for i, (cid, first, last, email) in enumerate(sample, 1):
        known = i <= n_known
        absent = ""
        if not known:                                  # a person who is not in the CRM
            absent = rng.choice(["stranger", "relative", "near_surname"])
            if absent == "stranger":                   # nobody like them on file
                first, last = rng.choice(HELD_OUT_FIRST), rng.choice(HELD_OUT_LAST)
            elif absent == "relative":                 # shares a contact's surname, different person
                first = next(f for f in rng.sample(FIRST_NAMES, len(FIRST_NAMES))
                             if (f, last) not in in_crm and NICKNAMES.get(f) != first)
            else:                                      # a surname one step from a contact's
                first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES) + "son"
            email, cid = email_for(rng, first, last, 900000 + i), ""
        style = rng.choice(["plain", "nickname", "typo", "email_only", "handle", "reversed", "title"])
        name_cell, handle_cell, email_cell = f"{first} {last}", "", ""
        if style == "nickname" and first in NICKNAMES:
            name_cell = f"{NICKNAMES[first]} {last}"
        elif style == "typo":
            name_cell = f"{first} {typo(rng, last)}"
        elif style == "email_only":
            name_cell, email_cell = rng.choice(OUTREACH_ORGS), email
        elif style == "handle":
            handle = "".join(c for c in ascii_fold(first + last) if c.isalpha())
            name_cell, handle_cell = rng.choice(OUTREACH_ORGS), f"@{handle} (X)"
        elif style == "reversed":
            name_cell = f"{last}, {first}"
        elif style == "title":
            name_cell = f"{first} {last}, Senior Editor"
        if style not in ("email_only",) and rng.random() < 0.3:
            email_cell = email
        outreach.append({"Row": i, "Name": name_cell, "Contact / Handle": handle_cell,
                         "Email / Website": email_cell,
                         "Notes": rng.choice(["", "follow up in Q2", "met at gala", "warm intro"])})
        outreach_truth.append({"Row": i, "Contact ID": cid, "Style": style, "Not In CRM": absent,
                               "True First": first, "True Last": last})

    gifts.sort(key=lambda g: (g["Close Date"], g["Gift ID"]))
    used_tributes = {g["Tribute Message"] for g in gifts}
    return {"contacts": contacts, "gifts": gifts, "outreach": outreach,
            "truth_duplicates": dup_truth, "truth_outreach": outreach_truth,
            "truth_tributes": sorted((t for t in tribute_names.values() if t["Tribute Message"] in used_tributes),
                                     key=lambda r: r["Tribute Message"])}


def write(rows, path: Path, fields=None):
    if not rows and not fields:
        path.write_text("")
        return
    fields = fields or list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Generate a synthetic donor file. All data is invented.")
    p.add_argument("--donors", type=int, default=5000)
    p.add_argument("--first-year", type=int, default=2018)
    p.add_argument("--last-year", type=int, default=2026)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--out", default="synthetic")
    a = p.parse_args(argv)
    if a.first_year > a.last_year:
        print("error: --first-year is after --last-year", file=sys.stderr)
        return 1
    data = build(a.donors, a.first_year, a.last_year, a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    write(data["truth_duplicates"], out / "truth_duplicates.csv", ["Contact ID", "Duplicate Of", "Kind"])
    for name in ("contacts", "gifts", "outreach", "truth_outreach", "truth_tributes"):
        write(data[name], out / f"{name}.csv")
    print(f"wrote {out}/  contacts={len(data['contacts']):,}  gifts={len(data['gifts']):,}  "
          f"outreach={len(data['outreach']):,}  duplicates={len(data['truth_duplicates']):,}")
    print("All data is synthetic. Seed", a.seed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
