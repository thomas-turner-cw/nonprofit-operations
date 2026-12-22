"""The generator is the yardstick for the other skills, so it gets its own checks."""
import csv
import re
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import make_synthetic_donors as gen  # noqa: E402


@pytest.fixture(scope="module")
def data():
    return gen.build(donors=1500, first_year=2019, last_year=2025, seed=3)


def test_same_seed_same_file():
    a = gen.build(donors=300, first_year=2021, last_year=2024, seed=5)
    b = gen.build(donors=300, first_year=2021, last_year=2024, seed=5)
    c = gen.build(donors=300, first_year=2021, last_year=2024, seed=6)
    assert a == b
    assert a["gifts"] != c["gifts"]


def test_every_gift_belongs_to_a_household_on_file(data):
    accounts = {c["Account ID"] for c in data["contacts"]}
    assert {g["Donor ID"] for g in data["gifts"]} <= accounts
    assert len({g["Gift ID"] for g in data["gifts"]}) == len(data["gifts"])


def test_dates_and_amounts_are_well_formed(data):
    for g in data["gifts"]:
        d = date.fromisoformat(g["Close Date"])
        assert 2019 <= d.year <= 2025
        assert float(g["Amount"]) != 0
    assert any(float(g["Amount"]) < 0 for g in data["gifts"])          # refunds exist


def test_contact_details_are_fictional(data):
    for c in data["contacts"]:
        for col in ("Email", "Alternate Email"):
            if c[col]:
                assert re.search(r"@example\.(org|com|net)$", c[col], re.I), c[col]
        if c["Phone"]:
            assert re.fullmatch(r"\(\d{3}\) 555-01\d\d", c["Phone"]), c["Phone"]


def test_the_messiness_is_there(data):
    contacts = data["contacts"]
    assert any(len(c["Mailing Zip"]) == 4 for c in contacts)                 # lost leading zero
    assert any("-" in c["Mailing Zip"] for c in contacts)                    # ZIP+4
    assert any(not c["Last Name"].isascii() or not c["First Name"].isascii() for c in contacts)
    assert any("-" in c["Last Name"] for c in contacts)
    assert any("'" in c["Last Name"] for c in contacts)
    assert any(" " in c["Last Name"] for c in contacts)                      # Van Dyke, Smith Jr.
    assert any(c["Last Name"].isupper() for c in contacts)
    assert {"TRUE", "FALSE"} >= {c["Boat Owner"] for c in contacts}


def test_duplicate_answer_key_points_at_real_contacts(data):
    ids = {c["Contact ID"] for c in data["contacts"]}
    assert data["truth_duplicates"]
    for t in data["truth_duplicates"]:
        assert t["Contact ID"] in ids and t["Duplicate Of"] in ids and t["Contact ID"] != t["Duplicate Of"]


def test_outreach_answer_key(data):
    by_id = {c["Contact ID"]: c for c in data["contacts"]}
    assert len(data["outreach"]) == len(data["truth_outreach"])
    known = [t for t in data["truth_outreach"] if t["Contact ID"]]
    absent = [t for t in data["truth_outreach"] if not t["Contact ID"]]
    assert known and absent
    for t in known:
        c = by_id[t["Contact ID"]]
        assert (c["First Name"], c["Last Name"]) == (t["True First"], t["True Last"])
        assert t["Not In CRM"] == ""
    names_on_file = {(c["First Name"], c["Last Name"]) for c in data["contacts"]}
    for t in absent:
        assert t["Not In CRM"] in {"stranger", "relative", "near_surname"}
        assert (t["True First"], t["True Last"]) not in names_on_file


def test_tribute_answer_key_matches_the_messages(data):
    truth = {t["Tribute Message"]: t for t in data["truth_tributes"]}
    used = {g["Tribute Message"] for g in data["gifts"] if g["Tribute Message"]}
    assert used == set(truth)
    on_file = set()
    for c in data["contacts"]:
        on_file.update(re.split(r"[\s\-]+", c["First Name"]) + re.split(r"[\s\-]+", c["Last Name"]))
    for text, t in truth.items():
        names = [n for n in t["Names"].split(" | ") if n]
        assert all(n in text for n in names)
        assert t["Phrasing"] in {"tribute", "plain"}
        if t["Names In Contacts"] == "no":
            assert not any(w in on_file for n in names for w in n.split())
    assert {t["Kind"] for t in truth.values()} == {"full", "first", "last", "none"}


def test_cli_writes_the_files(tmp_path):
    assert gen.main(["--donors", "200", "--first-year", "2022", "--last-year", "2024", "--out", str(tmp_path)]) == 0
    names = {p.name for p in tmp_path.iterdir()}
    assert names == {"contacts.csv", "gifts.csv", "outreach.csv", "truth_duplicates.csv",
                     "truth_outreach.csv", "truth_tributes.csv"}
    with open(tmp_path / "gifts.csv", newline="", encoding="utf-8") as f:
        assert next(csv.reader(f)) == ["Gift ID", "Donor ID", "Close Date", "Amount", "Channel", "Recurring",
                                       "Tribute Message"]
