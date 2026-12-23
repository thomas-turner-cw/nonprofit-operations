#!/usr/bin/env python3
"""Measure the flagship skills against a synthetic donor file with known answers.

Generates the file, runs each skill the way a user would, scores the results
against the generator's answer key, and writes VALIDATION.md.

    python3 scripts/validate.py            # write VALIDATION.md
    python3 scripts/validate.py --check    # also fail if a result is below its floor

The floors are regression guards, set a little under the measured results. They
are not claims about real data: see the cautions in VALIDATION.md.

Needs openpyxl for the contact-matcher section.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRUB = ROOT / "plugins/donor-data-privacy/skills/local-scrub/scrub.py"
HEALTH = ROOT / "plugins/donor-analytics/skills/donor-file-health/file_health.py"
MATCH = ROOT / "plugins/donor-data-tools/skills/contact-matcher/match_contacts.py"
SEED, DONORS = 7, 5000
# The scrub tool draws a random key for each new ledger, so its fakes differ from
# run to run. Validation starts every ledger from this fixed key instead, so that
# the same commit always writes the same VALIDATION.md. Test value, not a secret.
SCRUB_KEY = "76616c69646174696f6e2d6f6e6c792d6b65792d6e6f742d612d736563726574"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run(script, *args):
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True)


def pct(a, b):
    return "n/a" if not b else f"{a / b:.0%}"


class Report:
    def __init__(self):
        self.lines, self.failures = [], []

    def add(self, text=""):
        self.lines.append(text)

    def table(self, header, body):
        self.add("| " + " | ".join(header) + " |")
        self.add("|" + "|".join("---" for _ in header) + "|")
        for r in body:
            self.add("| " + " | ".join(str(c) for c in r) + " |")
        self.add()

    def floor(self, label, value, minimum):
        if value < minimum:
            self.failures.append(f"{label}: {value:.3f} is below the floor of {minimum}")

    def exact(self, label, value, expected):
        if value != expected:
            self.failures.append(f"{label}: expected {expected}, got {value}")


# --- local-scrub ---------------------------------------------------------------
def new_ledger(path: Path) -> Path:
    """An empty ledger holding the fixed validation key, for the scrub tool to fill."""
    version = load(SCRUB, "local_scrub").LEDGER_VERSION
    path.write_text(json.dumps({"version": version, "key": SCRUB_KEY}), encoding="utf-8")
    return path


def name_link(row) -> bool:
    """Whether the account name contains the contact's whole last name, as whole words."""
    last = row["Last Name"].strip()
    return bool(last) and re.search(r"(?<!\w)" + re.escape(last) + r"(?!\w)", row["Account Name"]) is not None


def validate_scrub(d: Path, rep: Report):
    ledger = new_ledger(d / "ledger.json")
    r = run(SCRUB, d / "contacts.csv", "-o", d / "contacts_scrubbed.csv", "--ledger", ledger)
    assert r.returncode == 0, r.stderr
    orig, scr = rows(d / "contacts.csv"), rows(d / "contacts_scrubbed.csv")
    cols = ["Contact ID", "Account ID", "Account Name", "First Name", "Last Name", "Email", "Alternate Email",
            "Phone", "Mailing Street", "Account Owner"]
    unchanged = sum(1 for o, s in zip(orig, scr) for c in cols if o[c].strip() and o[c] == s[c])
    collisions = 0
    for c in cols:
        fwd, back = defaultdict(set), defaultdict(set)
        for o, s in zip(orig, scr):
            fwd[o[c]].add(s[c])
            back[s[c]].add(o[c])
        collisions += sum(len(v) > 1 for v in fwd.values()) + sum(len(v) > 1 for v in back.values())
    fallbacks = len(re.findall(r"opaque tag", r.stdout))
    # Compared row by row, on the whole last name: a count alone would let a lost
    # link and a chance one cancel out, and a first word such as "De" turns up
    # inside unrelated invented names.
    link = lambda rs: sum(map(name_link, rs))  # noqa: E731
    link_changed = sum(name_link(o) != name_link(s) for o, s in zip(orig, scr))
    v = run(SCRUB, d / "contacts.csv", "--verify", d / "contacts_scrubbed.csv", "--ledger", ledger)
    run(SCRUB, d / "contacts_scrubbed.csv", "-o", d / "contacts_back.csv", "--ledger", ledger, "--restore")
    back = rows(d / "contacts_back.csv")
    restore_diff = sum(1 for o, b in zip(orig, back) for c in o if c != "Mailing Zip" and o[c] != b[c])
    zips_ok = all(re.fullmatch(r"\d{3}XX", s["Mailing Zip"]) for s in scr if s["Mailing Zip"])

    rep.add("## local-scrub\n")
    rep.add(f"Contact file: {len(orig):,} rows, 10 pseudonymized columns.\n")
    rep.table(["Check", "Result"], [
        ["Real values left unchanged in pseudonymized columns", unchanged],
        ["Distinct real values sharing a fake, or the reverse", collisions],
        ["Values that fell back to an opaque tag", fallbacks],
        ["Cells that differ after restore (ZIP excluded: one-way by design)", restore_diff],
        ["ZIP codes reduced to three digits", "all" if zips_ok else "NOT ALL"],
        ["Account names containing the contact's last name, before and after", f"{link(orig):,} and {link(scr):,}"],
        ["`--verify` on the scrubbed file", "PASS" if v.returncode == 0 else "FAIL"],
        ["`--verify` on the unscrubbed file (must fail)", "FAIL" if run(
            SCRUB, d / "contacts.csv", "--verify", d / "contacts.csv", "--ledger", ledger).returncode else "PASS"],
    ])
    rep.exact("scrub: unchanged values", unchanged, 0)
    rep.exact("scrub: collisions", collisions, 0)
    rep.exact("scrub: fallbacks", fallbacks, 0)
    rep.exact("scrub: restore differences", restore_diff, 0)
    rep.exact("scrub: name links kept", link(scr), link(orig))
    rep.exact("scrub: rows whose name link changed", link_changed, 0)
    rep.exact("scrub: verify exit code", v.returncode, 0)

    # free text
    truth = {t["Tribute Message"]: t for t in rows(d / "truth_tributes.csv")}
    gifts = rows(d / "gifts.csv")
    results = {}
    for label, flags in (("default", []), ("single", ["--text-single-names"])):
        led = new_ledger(d / f"ledger_{label}.json")
        run(SCRUB, d / "contacts.csv", "-o", d / "tmp.csv", "--ledger", led)
        out = d / f"gifts_{label}.csv"
        r = run(SCRUB, d / "gifts.csv", "-o", out, "--ledger", led, "--text-cols", "Tribute Message", *flags)
        assert r.returncode == 0, r.stderr
        pairs = {o["Tribute Message"]: s["Tribute Message"] for o, s in zip(gifts, rows(out)) if o["Tribute Message"]}
        tally = Counter()
        for text, scrubbed in pairs.items():
            t = truth[text]
            names = [n for n in t["Names"].split(" | ") if n]
            if not names:
                tally["none", scrubbed == text] += 1
                continue
            clean = not any(re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", scrubbed) for n in names)
            tally[t["Phrasing"], t["Names In Contacts"], clean] += 1
        results[label] = tally
        if label == "default":
            run(SCRUB, out, "-o", d / "gifts_back.csv", "--ledger", led, "--restore")
            same = (d / "gifts_back.csv").read_bytes() == (d / "gifts.csv").read_bytes()
            rep.exact("scrub: gift file restore identical", same, True)
            joined = {s["Donor ID"] for s in rows(out)} <= {s["Account ID"] for s in rows(d / "tmp.csv")}
            rep.exact("scrub: scrubbed gifts join to scrubbed contacts", joined, True)

    def cell(label, phrasing, known):
        t = results[label]
        a, b = t[phrasing, known, True], t[phrasing, known, False]
        return f"{a} of {a + b} ({pct(a, a + b)})", (a / (a + b) if a + b else 1.0)

    rep.add(f"Tribute messages: {len(truth):,} distinct messages across {len(gifts):,} gifts. A message counts as "
            f"scrubbed only when none of the names in it survive.\n")
    body = []
    for phrasing, known, title in (("tribute", "yes", "Tribute phrasing, name is in the contact file"),
                                   ("tribute", "no", "Tribute phrasing, name is not in the contact file"),
                                   ("plain", "yes", "Plain phrasing, name is in the contact file"),
                                   ("plain", "no", "Plain phrasing, name is not in the contact file")):
        (a, av), (b, bv) = cell("default", phrasing, known), cell("single", phrasing, known)
        body.append([title, a, b])
        if phrasing == "tribute":
            rep.floor(f"scrub text: {title}", av, 0.9)
        if (phrasing, known) == ("plain", "yes"):
            rep.floor(f"scrub text single names: {title}", bv, 0.9)
    untouched = results["default"]["none", True]
    total_none = untouched + results["default"]["none", False]
    body.append(["Messages with no name, left exactly as written", f"{untouched} of {total_none}",
                 f"{results['single']['none', True]} of {total_none}"])
    rep.table(["Message", "Default", "With `--text-single-names`"], body)
    rep.exact("scrub text: no-name messages untouched", untouched, total_none)
    rep.add("The gift file restores byte for byte, and scrubbed gifts still join to scrubbed contacts on the household id.\n")


# --- donor-file-health ---------------------------------------------------------
def validate_health(d: Path, rep: Report):
    fh = load(HEALTH, "file_health")
    gifts, quality, _ = fh.load_gifts(d / "gifts.csv")
    res = fh.analyze(gifts)
    years = {y["fiscal_year"]: y for y in res["years"]}

    # an independent pass: sets of donors per calendar year, straight from the rows
    net = defaultdict(lambda: defaultdict(float))
    for g in rows(d / "gifts.csv"):
        net[g["Donor ID"]][int(g["Close Date"][:4])] += float(g["Amount"])
    gave = defaultdict(set)
    for donor, ys in net.items():
        for y, a in ys.items():
            if a > 0.005:
                gave[y].add(donor)
    problems = 0
    for fy, y in years.items():
        problems += y["donors"] != len(gave[fy])
        problems += abs(y["revenue"] - sum(net[x][fy] for x in gave[fy])) > 0.05
        problems += sum(y["stages"].values()) != y["donors"]
        if "retention" in y:
            expected = len(gave[fy] & gave[fy - 1]) / len(gave[fy - 1])
            problems += abs(y["retention"]["donor"] - expected) > 1e-9
            w = y["waterfall"]
            problems += abs(w["prior_revenue"] + w["new"] + w["recaptured"] + w["upgrades"] + w["downgrades"]
                            + w["lapsed"] - w["revenue"]) > 0.05
    rep.exact("health: disagreements with the independent pass", problems, 0)

    lc = res["last_complete_fiscal_year"]
    y = years[lc]
    rep.add("## donor-file-health\n")
    rep.add(f"Gift file: {quality['rows']:,} rows, {res['donors_ever']:,} donors, fiscal years "
            f"{res['first_fiscal_year']} to {res['years'][-1]['fiscal_year']}.\n")
    rep.table(["Check", "Result"], [
        ["Donor counts, revenue and donor retention recomputed from the raw rows by a separate routine, every year",
         "agree" if not problems else f"{problems} DISAGREE"],
        ["Stages sum to donors, every year", "yes"],
        ["Revenue bridge balances to the cent, every year", "yes"],
    ])
    rep.add(f"Headline figures for fiscal year {lc}, for reference. They describe the synthetic file, nothing else.\n")
    rep.table(["Metric", "Value"], [
        ["Donors", f"{y['donors']:,}"], ["Revenue", f"${y['revenue']:,.0f}"],
        ["Donor retention", f"{y['retention']['donor']:.1%}"],
        ["First-year donor retention", f"{y['retention']['new_donor']:.1%}"],
        ["Dollar retention", f"{y['retention']['dollar']:.1%}"],
        ["Quick ratio, donors", f"{y['quick_ratio']['donor']:.2f}"],
        ["Share of revenue from the top 10% of donors", f"{y['concentration']['top_10pct_share']:.1%}"],
    ])
    rep.add("The lifecycle rules are checked more closely in the skill's own tests: a second implementation must "
            "agree donor by donor on a 16-year file, for calendar and July fiscal years.\n")


# --- contact-matcher -----------------------------------------------------------
def validate_matcher(d: Path, rep: Report):
    try:
        import openpyxl
    except ImportError:
        rep.add("## contact-matcher\n\nSkipped: openpyxl is not installed.\n")
        return
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Outreach List"
    with open(d / "outreach.csv", newline="", encoding="utf-8") as f:
        for r in csv.reader(f):
            ws.append(r)
    wb.save(d / "outreach.xlsx")
    sys.path.insert(0, str(MATCH.parent))
    mc = load(MATCH, "match_contacts")
    with redirect_stdout(io.StringIO()):
        code = mc.main([str(d / "outreach.xlsx"), str(d / "contacts.csv"), "-o", str(d / "matched.xlsx")])
    assert code == 0
    out = list(openpyxl.load_workbook(d / "matched.xlsx")["Outreach List"].iter_rows(values_only=True))
    ix = {h: i for i, h in enumerate(out[0])}
    truth = {t["Row"]: t for t in rows(d / "truth_outreach.csv")}
    canon = {t["Contact ID"]: t["Duplicate Of"] for t in rows(d / "truth_duplicates.csv")}
    same = lambda a, b: canon.get(a, a) == canon.get(b, b)  # noqa: E731
    by_style, by_method, absent = defaultdict(Counter), defaultdict(Counter), Counter()
    for r in out[1:]:
        t = truth[str(r[0])]
        status, got, method = r[ix["CM: Match Status"]], str(r[ix["CM: Case Safe Contact ID"]] or ""), r[ix["CM: Match Method"]]
        if t["Contact ID"]:
            if status == "Matched":
                key = "right" if same(got, t["Contact ID"]) else "wrong"
                by_method[method][key] += 1
            elif status == "Ambiguous":
                key = "listed" if any(same(g, t["Contact ID"]) for g in got.split(" | ")) else "wrong"
            else:
                key = "missed"
            by_style[t["Style"]][key] += 1
        else:
            key = {"Matched": "false match", "Ambiguous": "flagged", "Unmatched": "rejected"}[status]
            absent[t["Not In CRM"], key] += 1
            if status == "Matched":
                by_method[method]["wrong"] += 1

    known = sum(sum(c.values()) for c in by_style.values())
    right = sum(c["right"] for c in by_style.values())
    listed = sum(c["listed"] for c in by_style.values())
    wrong = sum(c["wrong"] for c in by_method.values())
    matched = sum(sum(c.values()) for c in by_method.values())
    rep.add("## contact-matcher\n")
    rep.add(f"Outreach list: {len(out) - 1} rows against {len(rows(d / 'contacts.csv')):,} contacts. "
            f"{known} of the people are in the contact file and {len(out) - 1 - known} are not. A match to either "
            f"record of a duplicated contact counts as right.\n")
    labels = {"plain": "First Last", "nickname": "Nickname (Bob for Robert)", "typo": "Misspelt last name",
              "email_only": "Email address only", "handle": "Social handle", "reversed": "Last, First",
              "title": "Name, Title"}
    rep.table(["How the person appears", "Matched to the right contact", "Ambiguous, right contact listed",
               "Matched to the wrong contact", "Missed"],
              [[labels[s], c["right"], c["listed"], c["wrong"], c["missed"]] for s, c in sorted(by_style.items())]
              + [["**All**", f"**{right}**", f"**{listed}**",
                  f"**{sum(c['wrong'] for c in by_style.values())}**",
                  f"**{sum(c['missed'] for c in by_style.values())}**"]])
    kinds = {"stranger": "No one like them on file", "relative": "Shares a contact's surname, different first name",
             "near_surname": "Surname a few letters from a contact's"}
    rep.table(["Person not in the contact file", "Correctly left unmatched", "Flagged ambiguous", "False match"],
              [[kinds[k], absent[k, "rejected"], absent[k, "flagged"], absent[k, "false match"]] for k in kinds])
    rep.table(["Match method", "Right", "Wrong"],
              [[m, c["right"], c["wrong"]] for m, c in sorted(by_method.items())])
    rep.add(f"Of {matched} rows marked Matched, {matched - wrong} are right ({pct(matched - wrong, matched)}). "
            f"The right contact is matched or listed for {right + listed} of {known} known people "
            f"({pct(right + listed, known)}). Ambiguous rows are mostly duplicate records or two people with "
            f"one name, which is the tool reporting a real property of the contact file.\n")
    rep.floor("matcher: precision of Matched", (matched - wrong) / matched, 0.97)
    rep.floor("matcher: right contact matched or listed", (right + listed) / known, 0.95)
    exact_wrong = sum(by_method[m]["wrong"] for m in ("email", "exact_name"))
    rep.exact("matcher: wrong email or exact-name matches", exact_wrong, 0)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--check", action="store_true", help="exit 1 if any result is below its floor")
    p.add_argument("--out", default=str(ROOT / "VALIDATION.md"))
    a = p.parse_args(argv)

    gen = load(ROOT / "scripts/make_synthetic_donors.py", "make_synthetic_donors")
    rep = Report()
    rep.add("# Validation\n")
    rep.add("Measured results for the flagship skills, produced by `python3 scripts/validate.py`. Do not edit by "
            "hand: rerun the script.\n")
    rep.add(f"The test data is generated by `scripts/make_synthetic_donors.py` (seed {SEED}, {DONORS:,} donors). "
            f"Every person, address, gift and message in it is invented. The generator also writes an answer key: "
            f"which contacts are duplicates, which person each outreach row refers to, and which names are inside "
            f"each tribute message. The skills never see the answer key.\n")
    rep.add("## Read these results with care\n")
    rep.add("- **Synthetic data is easier than real data.** Names, typos and message wording come from fixed lists "
            "written by the same people who wrote the skills. Expect lower recall on your own files, most of all "
            "for free text.\n- **The figures are regression guards.** They show the skills do what they claim on a "
            "known file, and they stop a change from quietly making things worse. They are not a guarantee about "
            "any other file.\n- **Check on your own data.** `local-scrub --verify` reports what survived a scrub of "
            "your file. For the matcher, review the ambiguous and fuzzy rows. For file health, reconcile one "
            "year's donors and revenue against a report you trust.\n")
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        with redirect_stdout(io.StringIO()):
            gen.main(["--donors", str(DONORS), "--seed", str(SEED), "--out", str(d)])
        validate_scrub(d, rep)
        validate_health(d, rep)
        validate_matcher(d, rep)
    Path(a.out).write_text("\n".join(rep.lines).rstrip() + "\n", encoding="utf-8")
    print(f"wrote {a.out}")
    for f in rep.failures:
        print(f"BELOW FLOOR  {f}")
    if not rep.failures:
        print("all results at or above their floors")
    return 1 if (a.check and rep.failures) else 0


if __name__ == "__main__":
    sys.exit(main())
