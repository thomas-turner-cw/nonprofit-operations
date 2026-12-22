"""Tests for donor-file-health.

Three kinds of check:
  1. a small gift table whose answers are worked out by hand in the comments
  2. identities that must hold on any file (the parts add up to the whole)
  3. a second, deliberately naive implementation of the lifecycle rules, compared
     donor by donor on a generated file
"""
import csv
import importlib.util
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
import file_health as fh  # noqa: E402

SCRIPT = HERE.parents[1] / "file_health.py"
GENERATOR = next((p / "scripts" / "make_synthetic_donors.py" for p in HERE.parents
                  if (p / "scripts" / "make_synthetic_donors.py").exists()), None)

# donor, date, amount
HAND = [
    # A gives every year
    ("A", "2020-05-01", 100), ("A", "2021-05-01", 100), ("A", "2022-05-01", 100),
    ("A", "2023-05-01", 100), ("A", "2024-05-01", 100), ("A", "2025-05-01", 100),
    # B skips a year and comes back
    ("B", "2020-03-01", 50), ("B", "2022-03-01", 50),
    # C starts in 2024 and gives more in 2025
    ("C", "2024-03-01", 200), ("C", "2025-03-01", 300),
    # D is new in 2025
    ("D", "2025-06-01", 1000),
    # E gave once, long ago
    ("E", "2020-01-15", 500),
    # F's 2024 gift was refunded in full, so F's first year is 2025
    ("F", "2024-02-01", 100), ("F", "2024-02-20", -100), ("F", "2025-11-01", 40),
    # G gave two years and stopped
    ("G", "2023-07-01", 80), ("G", "2024-07-01", 80),
]


def gifts(rows=HAND):
    return [(d, date.fromisoformat(day), float(a), False) for d, day, a in rows]


@pytest.fixture(scope="module")
def hand():
    res = fh.analyze(gifts(), as_of=date(2025, 12, 31))
    return {y["fiscal_year"]: y for y in res["years"]}, res


# --- 1. hand-worked answers ----------------------------------------------------
def test_donors_and_revenue(hand):
    years, res = hand
    assert res["last_complete_fiscal_year"] == 2025
    assert years[2024]["donors"] == 3            # A, C, G. F netted to zero.
    assert years[2024]["revenue"] == 380
    assert years[2025]["donors"] == 4            # A, C, D, F
    assert years[2025]["revenue"] == 1440
    assert res["donors_ever"] == 7


def test_categories_2025(hand):
    years, _ = hand
    assert years[2025]["categories"] == {
        "Multi-Year Active": 1,   # A
        "Two Year Active": 1,     # C
        "New": 2,                 # D, F
        "Active": 0,
        "Lapsed": 1,              # G, last gave 2024
        "Deeply Lapsed": 1,       # B, last gave 2022
        "Lost": 1,                # E, last gave 2020
        "Off File": 0,
    }


def test_stages(hand):
    years, _ = hand
    assert years[2025]["stages"] == {"New": 2, "Retained": 2, "Reactivated": 0, "Reacquired": 0}
    assert years[2022]["stages"] == {"New": 0, "Retained": 1, "Reactivated": 1, "Reacquired": 0}   # B is back
    assert years[2022]["categories"]["Active"] == 1


def test_retention_2025(hand):
    r = hand[0][2025]["retention"]
    assert r["donor"] == pytest.approx(2 / 3)          # A and C of A, C, G
    assert r["new_donor"] == pytest.approx(1.0)        # C was the only new donor of 2024
    assert r["repeat_donor"] == pytest.approx(0.5)     # A of A, G
    assert r["dollar"] == pytest.approx(400 / 380)     # A 100 + C 300 over 2024 revenue
    assert r["recapture"] == pytest.approx(0.0)        # B and E were lapsed; neither came back


def test_quick_ratio_and_bridge_2025(hand):
    y = hand[0][2025]
    assert y["quick_ratio"]["donors_gained"] == 2 and y["quick_ratio"]["donors_lost"] == 1
    assert y["quick_ratio"]["donor"] == pytest.approx(2.0)
    # gains: new 1,040 + C's increase 100. losses: G's 80.
    assert y["quick_ratio"]["dollar"] == pytest.approx(1140 / 80)
    assert y["waterfall"] == {"prior_revenue": 380, "new": 1040, "recaptured": 0, "upgrades": 100,
                              "downgrades": 0, "lapsed": -80, "revenue": 1440}


def test_concentration_and_bands(hand):
    y = hand[0][2025]
    assert y["concentration"]["largest_donor_share"] == pytest.approx(1000 / 1440)
    assert y["concentration"]["donors_for_half"] == 1
    assert y["concentration"]["donors_for_80pct"] == 2
    by_band = {b["band"]: b["donors"] for b in y["bands"]}
    assert by_band == {"under 100": 1, "100 to 249": 1, "250 to 999": 1, "1,000 to 4,999": 1,
                       "5,000 to 24,999": 0, "25,000 and over": 0}


def test_cohorts(hand):
    cohorts = {c["cohort"]: c for c in hand[1]["cohorts"]}
    assert cohorts[2020]["donors"] == 3                              # A, B, E
    assert cohorts[2020]["active_share"] == pytest.approx([1, 1 / 3, 2 / 3, 1 / 3, 1 / 3, 1 / 3])
    assert cohorts[2025]["donors"] == 2                              # D, F
    assert cohorts[2020]["cumulative_revenue_per_donor"][-1] == pytest.approx(400)   # A 600, B 100, E 500


def test_first_to_second_gift():
    rows = [("A", "2024-03-01", 10), ("A", "2024-03-31", 10),       # again after 30 days
            ("B", "2024-03-01", 10), ("B", "2025-06-01", 10),       # again, but after more than a year
            ("C", "2024-03-01", 10),                                # never again
            ("D", "2024-03-01", 10), ("D", "2024-03-01", 10),       # two gifts on one day are one occasion
            ("E", "2025-09-01", 10)]                                # first gift under a year old
    res = fh.analyze(gifts(rows), as_of=date(2025, 12, 31))
    s = {x["cohort"]: x for x in res["first_to_second_gift"]}
    assert s[2024]["new_donors_with_a_full_year"] == 4
    assert s[2024]["gave_again_within_a_year"] == 1
    assert s[2024]["median_days_to_second_gift"] == 30
    assert s[2025]["too_recent_to_judge"] == 1 and s[2025]["rate"] is None


def test_year_in_progress():
    rows = [("A", "2024-02-01", 100), ("A", "2025-02-01", 100),
            ("B", "2024-09-01", 100), ("B", "2025-09-01", 100),
            ("C", "2024-03-01", 100),
            ("D", "2023-05-01", 10), ("D", "2024-11-01", 10)]
    res = fh.analyze(gifts(rows), as_of=date(2025, 6, 30))
    assert res["last_complete_fiscal_year"] == 2024
    ip = res["year_in_progress"]
    assert ip["fiscal_year"] == 2025 and ip["compared_through"] == "2024-06-30"
    assert ip["revenue"] == 100 and ip["revenue_same_point_last_year"] == 200      # A | A and C
    assert ip["donors"] == 1 and ip["donors_same_point_last_year"] == 2
    assert ip["renewed_so_far"] == pytest.approx(1 / 4)                             # A of A, B, C, D
    assert ip["renewed_by_same_point_last_year"] == pytest.approx(0.0)              # D had not yet given
    years = {y["fiscal_year"]: y for y in res["years"]}
    assert years[2025]["complete"] is False
    assert any("in progress" in n for n in res["notes"])


# --- rules, one at a time ---------------------------------------------------------
@pytest.mark.parametrize("given,fy,cat,stg", [
    ({2023, 2024, 2025}, 2025, "Multi-Year Active", "Retained"),
    ({2024, 2025}, 2025, "Two Year Active", "Retained"),
    ({2025}, 2025, "New", "New"),
    ({2023, 2025}, 2025, "Active", "Reactivated"),          # away 1 year
    ({2020, 2025}, 2025, "Active", "Reactivated"),          # last gave 5 years before
    ({2019, 2025}, 2025, "Active", "Reacquired"),           # last gave 6 years before
    ({2010, 2025}, 2025, "Active", "Reacquired"),
    ({2024}, 2025, "Lapsed", ""), ({2023}, 2025, "Lapsed", ""),
    ({2022}, 2025, "Deeply Lapsed", ""), ({2021}, 2025, "Deeply Lapsed", ""),
    ({2020}, 2025, "Lost", ""), ({2016}, 2025, "Lost", ""),
    ({2015}, 2025, "Off File", ""), ({2001}, 2025, "Off File", ""),
    ({2026}, 2025, None, ""),                               # before the first gift
])
def test_lifecycle_rules(given, fy, cat, stg):
    assert fh.category(given, min(given), fy) == cat
    assert fh.stage(given, min(given), fy) == stg


@pytest.mark.parametrize("day,month,fy", [
    ("2025-06-30", 7, 2025), ("2025-07-01", 7, 2026), ("2025-12-31", 1, 2025), ("2025-01-01", 1, 2025),
    ("2025-09-30", 10, 2025), ("2025-10-01", 10, 2026), ("2024-02-29", 4, 2024),
])
def test_fiscal_year(day, month, fy):
    assert fh.fy_of(date.fromisoformat(day), month) == fy


def test_fiscal_year_bounds():
    assert fh.fy_start(2026, 7) == date(2025, 7, 1) and fh.fy_end(2026, 7) == date(2026, 6, 30)
    assert fh.fy_start(2026, 1) == date(2026, 1, 1) and fh.fy_end(2026, 1) == date(2026, 12, 31)
    assert fh.same_point_last_year(date(2024, 2, 29)) == date(2023, 2, 28)


@pytest.mark.parametrize("raw,value", [
    ("100", 100.0), ("$1,234.50", 1234.5), ("(50.00)", -50.0), ("-25", -25.0), ("1.234,50", 1234.5),
    ("12,50", 12.5), ("1,234", 1234.0), ("€ 40", 40.0), ("", None), ("n/a", None),
])
def test_parse_amount(raw, value):
    assert fh.parse_amount(raw) == value


@pytest.mark.parametrize("raw,dayfirst,value", [
    ("2025-03-04", False, date(2025, 3, 4)), ("3/4/2025", False, date(2025, 3, 4)),
    ("3/4/2025", True, date(2025, 4, 3)), ("2025-03-04T10:15:00Z", False, date(2025, 3, 4)),
    ("2025-03-04 10:15", False, date(2025, 3, 4)), ("04-Mar-2025", False, date(2025, 3, 4)),
    ("", False, None), ("soon", False, None),
])
def test_parse_date(raw, dayfirst, value):
    assert fh.parse_date(raw, dayfirst) == value


# --- 2. identities ----------------------------------------------------------------
def check_identities(res):
    years = {y["fiscal_year"]: y for y in res["years"]}
    for fy, y in years.items():
        assert sum(y["stages"].values()) == y["donors"]
        assert sum(y["categories"][c] for c in fh.GIVING) == y["donors"]
        assert sum(y["stage_revenue"].values()) == pytest.approx(y["revenue"], abs=0.05)
        assert sum(b["donors"] for b in y["bands"]) == y["donors"]
        assert sum(b["revenue"] for b in y["bands"]) == pytest.approx(y["revenue"], abs=0.05)
        # everyone who has ever given is in exactly one category
        assert sum(y["categories"].values()) == sum(c["donors"] for c in res["cohorts"] if c["cohort"] <= fy)
        if "waterfall" in y:
            w = y["waterfall"]
            assert (w["prior_revenue"] + w["new"] + w["recaptured"] + w["upgrades"] + w["downgrades"]
                    + w["lapsed"]) == pytest.approx(w["revenue"], abs=0.05)
            assert w["prior_revenue"] == years[fy - 1]["revenue"]
            r, q = y["retention"], y["quick_ratio"]
            assert r["retained_donors"] == y["stages"]["Retained"]
            assert r["prior_year_donors"] == years[fy - 1]["donors"]
            assert q["donors_lost"] == r["prior_year_donors"] - r["retained_donors"]
            assert y["donors"] == r["prior_year_donors"] - q["donors_lost"] + q["donors_gained"]
    assert sum(c["donors"] for c in res["cohorts"]) == res["donors_ever"]


def test_identities_on_the_hand_file(hand):
    check_identities(hand[1])


# --- 3. a second implementation ------------------------------------------------------
def naive_category(net_by_year, fy):
    """The rules as SKILL.md states them, written the long way."""
    def gave(y):
        return net_by_year.get(y, 0) > 0
    first = min(y for y in net_by_year if gave(y))
    if fy < first:
        return None
    if gave(fy) and gave(fy - 1) and gave(fy - 2):
        return "Multi-Year Active"
    if gave(fy) and gave(fy - 1):
        return "Two Year Active"
    if gave(fy) and first == fy:
        return "New"
    if gave(fy):
        return "Active"
    if gave(fy - 1) or gave(fy - 2):
        return "Lapsed"
    if gave(fy - 3) or gave(fy - 4):
        return "Deeply Lapsed"
    if any(gave(fy - k) for k in range(5, 10)):
        return "Lost"
    return "Off File"


def naive_stage(net_by_year, fy):
    if net_by_year.get(fy, 0) <= 0:
        return ""
    prior = naive_category(net_by_year, fy - 1)
    if prior is None:
        return "New"
    if prior in fh.GIVING:
        return "Retained"
    return "Reactivated" if prior in ("Lapsed", "Deeply Lapsed") else "Reacquired"


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    if GENERATOR is None:
        pytest.skip("generator script not present")
    spec = importlib.util.spec_from_file_location("make_synthetic_donors", GENERATOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path_factory.mktemp("syn")
    # a long history, so Lost, Off File and Reacquired all occur
    mod.write(mod.build(donors=3000, first_year=2010, last_year=2025, seed=11)["gifts"], out / "gifts.csv")
    return out / "gifts.csv"


@pytest.mark.parametrize("month", [1, 7])
def test_matches_the_naive_implementation(generated, month):
    data, _, _ = fh.load_gifts(generated)
    res = fh.analyze(data, month)
    check_identities(res)
    net = {}
    for donor, d, amount, _ in data:
        net.setdefault(donor, {}).setdefault(fh.fy_of(d, month), 0.0)
        net[donor][fh.fy_of(d, month)] += amount
    net = {d: ys for d, ys in net.items() if any(a > 0.005 for a in ys.values())}
    net = {d: {y: (a if a > 0.005 else 0) for y, a in ys.items()} for d, ys in net.items()}
    seen = set()
    for y in res["years"]:
        fy = y["fiscal_year"]
        cats = {c: 0 for c in fh.CATEGORIES}
        stages = {s: 0 for s in fh.STAGES}
        for ys in net.values():
            c = naive_category(ys, fy)
            if c:
                cats[c] += 1
            s = naive_stage(ys, fy)
            if s:
                stages[s] += 1
        assert y["categories"] == cats, fy
        assert y["stages"] == stages, fy
        seen.update(c for c, n in cats.items() if n)
        seen.update(s for s, n in stages.items() if n)
    assert seen == set(fh.CATEGORIES) | set(fh.STAGES)       # the file exercises every rule


def test_donor_rows_agree_with_the_summary(generated):
    data, _, _ = fh.load_gifts(generated)
    res = fh.analyze(data)
    fy = res["last_complete_fiscal_year"]
    year = next(y for y in res["years"] if y["fiscal_year"] == fy)
    rows = fh.donor_rows(data, 1, fy)
    for c in fh.CATEGORIES:
        assert sum(1 for r in rows if r["lifecycle_category"] == c) == year["categories"][c]
    assert sum(r["giving_this_year"] for r in rows) == pytest.approx(year["revenue"], abs=0.05)


# --- command line -------------------------------------------------------------------
def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def test_cli_report_json_and_donor_file(tmp_path):
    src = write_csv(tmp_path / "g.csv", ["Gift ID", "Donor ID", "Close Date", "Amount"],
                    [[f"G{i}", d, day, a] for i, (d, day, a) in enumerate(HAND)])
    r = run(src, "--as-of", "2025-12-31", "--json", tmp_path / "r.json", "--donors-out", tmp_path / "d.csv")
    assert r.returncode == 0, r.stderr
    assert "## Fiscal year 2025 at a glance" in r.stdout
    assert "Donor retention 66.7%" in r.stdout
    res = json.loads((tmp_path / "r.json").read_text())
    assert res["years"][-1]["revenue"] == 1440
    with open(tmp_path / "d.csv", newline="") as f:
        donors = {row["donor_id"]: row for row in csv.DictReader(f)}
    assert donors["B"]["lifecycle_category"] == "Deeply Lapsed"
    assert donors["C"]["lifecycle_stage"] == "Retained" and donors["C"]["giving_prior_year"] == "200.0"


def test_cli_counts_bad_rows_and_skips_repeated_gift_ids(tmp_path):
    src = write_csv(tmp_path / "g.csv", ["Gift ID", "Donor ID", "Close Date", "Amount"], [
        ["G1", "A", "2024-01-05", "100"], ["G1", "A", "2024-01-05", "100"],      # same gift twice
        ["G2", "", "2024-01-05", "100"], ["G3", "A", "not a date", "100"],
        ["G4", "A", "2024-02-05", "abc"], ["G5", "A", "2024-03-05", "0"],
        ["G6", "A", "2025-01-05", "50"]])
    r = run(src, "--as-of", "2025-12-31", "--json", tmp_path / "r.json")
    assert r.returncode == 0, r.stderr
    q = json.loads((tmp_path / "r.json").read_text())["data_quality"]
    assert q == {"rows": 7, "duplicate_gift_id": 1, "missing_donor": 1, "bad_date": 1, "bad_amount": 1,
                 "zero_amount": 1, "used": 2}
    assert "1 skipped for repeated gift id" in r.stdout


def test_cli_asks_when_columns_are_unclear(tmp_path):
    src = write_csv(tmp_path / "g.csv", ["Who", "When", "How Much"], [["A", "2024-01-05", "100"]])
    r = run(src)
    assert r.returncode != 0 and "--donor-col" in r.stderr
    r = run(src, "--donor-col", "Who", "--date-col", "When", "--amount-col", "How Much")
    assert r.returncode == 0, r.stderr
    src = write_csv(tmp_path / "g2.csv", ["Donor ID", "Close Date", "Created Date", "Amount"],
                    [["A", "2024-01-05", "2024-01-06", "100"]])
    r = run(src)
    assert r.returncode != 0 and "more than one column" in r.stderr
