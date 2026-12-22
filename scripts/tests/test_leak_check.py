import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from leak_check import check_line, scan  # noqa: E402

# Flagged values are assembled at run time so this file passes the check it tests.
REAL_EMAIL = "pat.lee@" + "gmail.com"
SF_ID = "003" + "Qj00000ZFiKkIAL"
PHONE = "212-" + "867-5309"


def kinds(line, terms=()):
    return [k for k, _ in check_line(line, list(terms))]


def test_example_domains_pass():
    assert kinds("jane@example.org, j@example.com, x@example.net, y@example.invalid") == []


def test_other_email_domains_fail():
    assert kinds("contact " + REAL_EMAIL) == ["email"]


def test_salesforce_id_fails_but_short_placeholders_pass():
    assert kinds("Id " + SF_ID) == ["sf-id"]
    assert kinds('"003AAA", "003Qj1", "003REAL"') == []
    assert kinds("0010000000000000 and 001234567890123") == []


def test_phone_outside_fictional_range_fails():
    assert kinds("call " + PHONE) == ["phone"]
    assert kinds("call 212-555-0101 or (212) 555-0199") == []
    assert kinds("version 1.212.867.5309-rc") == []


def test_custom_terms_are_case_insensitive():
    assert kinds("Built by Acme Relief", ["acme relief"]) == ["term"]


def test_scan_flags_data_files_and_honors_allow_mark(tmp_path):
    (tmp_path / "donors.csv").write_text("a,b\n")
    (tmp_path / "ok.md").write_text("mail " + REAL_EMAIL + "  <!-- leak-check: allow -->\n")
    (tmp_path / "bad.md").write_text("mail " + REAL_EMAIL + "\n")
    problems = scan(tmp_path, [])
    assert problems == ["bad.md:1: email: " + REAL_EMAIL, "donors.csv: data-file"]


def test_the_authorship_credit_is_allowed_and_nothing_else_is():
    from leak_check import ATTRIBUTION, check_line
    org = ATTRIBUTION.split(" and ")[1]
    term = [org.lower()]
    assert check_line(f"Copyright (c) 2026 {ATTRIBUTION}", term) == []
    assert check_line(f'"name": "{ATTRIBUTION}"', term) == []
    assert check_line(f"Built for {org} staff", term) == [("term", term[0])]
    assert check_line(f"{ATTRIBUTION}, for {org} donors", term) == [("term", term[0])]
