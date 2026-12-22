"""Tests for the deterministic layer of local-scrub. The LLM layer is not called."""
import csv
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scrub  # noqa: E402
from scrub import Ledger, apply_llm_names, classify, plausible_person, scrub_text  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "scrub.py"

ROWS = [
    ["Contact ID", "First Name", "Last Name", "Email", "Mailing Street", "Mailing City",
     "Mailing Zip", "Phone", "Boat Owner", "Total Giving"],
    ["C-001", "Jane", "Doe", "jane.doe@example.org", "12 Elm St", "Springfield",
     "06831", "212-555-0101", "TRUE", "250"],
    ["C-002", "John", "Roe", "john.roe@example.org", "9 Oak Ave", "Portland",
     "97201", "212-555-0102", "FALSE", "1000"],
    ["C-003", "Jane", "Poe", "jane.poe@example.org", "", "Portland",
     "97201-1234", "", "FALSE", "50"],
]


def write_csv(path, rows=ROWS):
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    return path


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)


# --- classify ---------------------------------------------------------------

@pytest.mark.parametrize("col,kind", [
    ("First Name", "person"), ("Last Name", "person"), ("Account Name", "person"),
    ("Account Owner", "person"), ("Owner", "person"), ("Relationship Manager", "person"),
    ("Email", "email"), ("Personal E-mail", "email"),
    ("Mailing Street", "street"), ("Mailing Zip", "zip"), ("Postal Code", "zip"),
    ("Mobile Phone", "phone"), ("Contact ID", "id"),
    ("Mailing City", "keep"), ("Mailing State", "keep"), ("Country", "keep"),
    ("Total Giving", "keep"),
])
def test_classify(col, kind):
    assert classify(col) == kind


@pytest.mark.parametrize("col", ["Boat Owner", "Plane Owner", "Multi-property Owner",
                                 "Assignment Status"])
def test_classify_keeps_owner_and_assignment_traps(col):
    assert classify(col) == "keep"


# --- ledger -----------------------------------------------------------------

def test_fake_is_stable_and_reloads_from_disk(tmp_path):
    led = Ledger(tmp_path / "l.json")
    first = led.fake("Jane Doe", "person")
    assert led.fake("Jane Doe", "person") == first
    led.save()
    assert Ledger(tmp_path / "l.json").fake("Jane Doe", "person") == first


def test_every_kind_is_a_bijection_at_scale(tmp_path):
    led = Ledger(tmp_path / "l.json")
    n = 20000
    cases = {
        # "Zq" cannot start an invented word, so no fake can equal one of these
        "person": ["Zq%s" % "".join(chr(97 + int(c)) for c in str(i)) for i in range(n)],
        "email": ["donor%d@example.org" % i for i in range(n)],
        "phone": ["(212) 444-%04d" % i for i in range(10000)] + ["(646) 444-%04d" % i for i in range(10000)],  # leak-check: allow
        "street": ["%d Elm St" % i for i in range(n)],
        "id": ["003%09d" % i for i in range(n)],
    }
    for kind, values in cases.items():
        fakes = [led.fake(v, kind) for v in values]
        assert len(set(fakes)) == len(values), kind
        assert not set(fakes) & set(values), kind
        assert [led.unfake(f, kind) for f in fakes] == values, kind
    assert not led.fallbacks          # no opaque tags at this size


def test_fake_shapes(tmp_path):
    led = Ledger(tmp_path / "l.json")
    assert len(led.fake("Jane Doe", "person").split()) == 2
    assert len(led.fake("Jane", "person").split()) == 1
    assert led.fake("jane@example.org", "email").endswith("@example.invalid")
    assert led.fake("C-001", "id").startswith("ID-")
    assert led.fake("  ", "person") == "  "


def test_names_are_replaced_word_by_word_and_stay_linked(tmp_path):
    led = Ledger(tmp_path / "l.json")
    last = led.fake("Haddad", "person")
    first = led.fake("Karen", "person")
    assert led.fake("Haddad Household", "person") == f"{last} Household"
    assert led.fake("Karen Haddad", "person") == f"{first} {last}"
    assert led.fake("The Haddad Family Foundation", "person") == f"The {last} Family Foundation"
    assert led.fake("Haddad, Karen", "person") == f"{last}, {first}"
    assert led.fake("Karen Haddad Jr.", "person") == f"{first} {last} Jr."
    assert led.fake("Karen & John Haddad", "person").endswith(last)
    assert led.fake("Haddad-Karen", "person") == f"{last}-{first}"


def test_case_variants_share_one_word(tmp_path):
    led = Ledger(tmp_path / "l.json")
    mixed = led.fake("Haddad", "person")
    assert led.fake("HADDAD", "person") == mixed.upper()
    assert led.fake("haddad", "person") == mixed.lower()
    # a second mixed-case spelling must not collide, or restore would be ambiguous
    a, b = led.fake("Mcallister", "person"), led.fake("McAllister", "person")
    assert a != b
    assert led.unfake(a, "person") == "Mcallister" and led.unfake(b, "person") == "McAllister"


@pytest.mark.parametrize("name", ["O'Brien", "José", "Müller-Schmidt", "De la Cruz", "St. James",
                                  "Nguyễn", "D’Angelo", "van der Berg"])
def test_unusual_names_round_trip(tmp_path, name):
    led = Ledger(tmp_path / "l.json")
    fake = led.fake(name, "person")
    assert fake != name
    assert led.unfake(fake, "person") == name


def test_phone_keeps_format_and_links_formats(tmp_path):
    led = Ledger(tmp_path / "l.json")
    a = led.fake("(212) 555-0147", "phone")
    b = led.fake("212.555.0147", "phone")
    c = led.fake("+1 212 555 0147", "phone")
    digits = lambda v: "".join(ch for ch in v if ch.isdigit())[-10:]  # noqa: E731
    assert a[0] == "(" and a[4:6] == ") " and a[9] == "-"
    assert digits(a) == digits(b) == digits(c) != "2125550147"
    assert digits(a)[3:8] == "55501" or digits(a)[0] in "01"    # never a real number
    for fake, real in ((a, "(212) 555-0147"), (b, "212.555.0147"), (c, "+1 212 555 0147")):
        assert led.unfake(fake, "phone") == real


@pytest.mark.parametrize("raw,out", [
    ("97201-1234", "972XX"), ("97201", "972XX"), ("6831", "068XX"), ("6831-1234", "068XX"),
    ("068311234", "068XX"), ("68311234", "068XX"), ("501", "005XX"), (" 02139 ", "021XX"),
    ("SW1A 1AA", "SW1A XXX"), ("K1A 0B1", "K1A XXX"),
])
def test_zip_is_truncated(tmp_path, raw, out):
    led = Ledger(tmp_path / "l.json")
    assert led.fake(raw, "zip") == out
    assert led.n_mappings == 0            # one-way: nothing recorded


@pytest.mark.parametrize("raw,out", [("1984-03-07", "1984"), ("3/7/1984", "1984"),
                                     ("March 7, 2001", "2001"), ("03/07", ""), ("unknown", "")])
def test_date_of_birth_keeps_the_year_only(tmp_path, raw, out):
    assert Ledger(tmp_path / "l.json").fake(raw, "dob") == out


def test_old_ledger_version_is_refused(tmp_path):
    (tmp_path / "l.json").write_text('{"key": "00", "mapping": {}}')
    with pytest.raises(SystemExit):
        Ledger(tmp_path / "l.json")


def test_ledger_file_is_private(tmp_path):
    led = Ledger(tmp_path / "l.json")
    led.fake("Jane Doe", "person")
    led.save()
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(tmp_path / "l.json").st_mode) == 0o600


# --- free-text filter -------------------------------------------------------

@pytest.mark.parametrize("span,ok", [
    ("Jane Doe", True), ("Jane Q. Doe", True), ("Jane & John Doe", True),
    ("Jane", False),                      # single token
    ("Birthday Campaign", False),         # campaign vocabulary
    ("jane doe", False),                  # not capitalized
    ("Jane Doe 2026", False),             # digits
    ("Jane Doe example.org", False),      # URL-like
    ("A B C D E", False),                 # too many tokens
])
def test_plausible_person(span, ok):
    assert plausible_person(span, "In honor of " + span) is ok


def test_llm_names_pass_through_the_filter(tmp_path):
    led = Ledger(tmp_path / "l.json")
    out, rejected = apply_llm_names("Party for Jane Doe - Birthday Campaign",
                                    ["Jane Doe", "Birthday Campaign"], led)
    assert "Jane Doe" not in out
    assert "Birthday Campaign" in out
    assert rejected == 1


# --- deterministic text pass ---------------------------------------------------

VOCAB = {"jane", "doe", "john", "roe", "karen", "haddad", "grace", "will", "dyke", "young"}
FIRST = {"jane", "john", "karen", "grace", "will"}


def text(value, tmp_path, single=False):
    return scrub_text(value, Ledger(tmp_path / "l.json"), VOCAB, FIRST, single)


@pytest.mark.parametrize("value,gone", [
    ("In honor of Jane Doe", ["Jane", "Doe"]),
    ("Gift from Karen Haddad and family", ["Karen", "Haddad"]),            # vocabulary run
    ("with Jane Q. Doe", ["Jane", "Doe"]),                                  # middle initial
    ("for John Van Dyke", ["John", "Dyke"]),                                # particle
    ("In loving memory of Beatrix Abernathy", ["Beatrix", "Abernathy"]),    # cue, not in vocabulary
    ("Happy Birthday Florian!", ["Florian"]),
    ("Happy 40th Birthday Florian", ["Florian"]),
    ("Thank you Gwendolyn for everything", ["Gwendolyn"]),
    ("In honor of Karen and Leopold Abernathy", ["Karen", "Leopold", "Abernathy"]),
    ("In memory of Grandpa Horatio", ["Horatio"]),
    ("Isolde's Birthday Wish", ["Isolde"]),
    ("Isolde Beaumont's 40th Birthday Campaign", ["Isolde", "Beaumont"]),
    ("Cormac and Delphine Wedding Fund", ["Cormac", "Delphine"]),
    ("Jane and John Turn 30", ["Jane", "John"]),
    ("The Haddad Family Christmas Gift", ["Haddad"]),
    ("The Abernathy Family Christmas Gift", ["Abernathy"]),
    ("Team Roe 5K", ["Roe"]),
    ("write to jane.doe@example.org or 212-555-0147", ["jane.doe@example.org", "212-555-0147"]),
])
def test_text_pass_replaces(tmp_path, value, gone):
    out = text(value, tmp_path)
    for word in gone:
        assert word not in out, out


@pytest.mark.parametrize("value", [
    "Class of 2019 Annual Challenge",
    "Books for Every Child",
    "Happy Holidays from all of us",
    "In memory of Mom",
    "Thank you for everything",
    "Grace and Hope for every family",
    "Will you join us this June?",
    "The Whole Family Gives Back",
    "https://example.org/campaigns/12345",
    "Order 2024-03-07 ref 1234567",
    "Jane loves this cause",                 # single name, no cue: left unless --text-single-names
])
def test_text_pass_leaves_alone(tmp_path, value):
    assert text(value, tmp_path) == value


def test_single_names_option(tmp_path):
    assert "Jane" not in text("Jane loves this cause", tmp_path, single=True)
    assert "Haddad" not in text("Haddad reunion fundraiser", tmp_path, single=True)
    # names that are also ordinary words are left alone even then
    assert text("Grace and Hope for every family", tmp_path, single=True) == "Grace and Hope for every family"
    assert text("Young at heart", tmp_path, single=True) == "Young at heart"


def test_text_names_match_the_name_columns(tmp_path):
    led = Ledger(tmp_path / "l.json")
    last = led.fake("Haddad", "person")
    assert scrub_text("The Haddad Family Christmas Gift", led, VOCAB, FIRST) == f"The {last} Family Christmas Gift"


# --- command line -----------------------------------------------------------

def test_plan_writes_nothing(tmp_path):
    src = write_csv(tmp_path / "in.csv")
    r = run(src, "--plan", "--ledger", tmp_path / "l.json")
    assert r.returncode == 0
    assert "7 column(s) will be pseudonymized" in r.stdout
    assert sorted(p.name for p in tmp_path.iterdir()) == ["in.csv"]


def test_scrub_then_restore_round_trip(tmp_path):
    src = write_csv(tmp_path / "in.csv")
    out, back, ledger = tmp_path / "out.csv", tmp_path / "back.csv", tmp_path / "l.json"
    assert run(src, "-o", out, "--ledger", ledger).returncode == 0

    original, scrubbed = read_csv(src), read_csv(out)
    real_values = {v for row in original for k, v in row.items()
                   if v and k not in ("Mailing City", "Boat Owner", "Total Giving")}
    scrubbed_values = {v for row in scrubbed for v in row.values()}
    assert not real_values & scrubbed_values

    for o, s in zip(original, scrubbed):                       # kept columns pass through
        for col in ("Mailing City", "Boat Owner", "Total Giving"):
            assert o[col] == s[col]
    assert scrubbed[0]["First Name"] == scrubbed[2]["First Name"]   # same value, same fake
    assert scrubbed[2]["Mailing Street"] == ""                      # blanks stay blank

    # Restore reads the same plan from the header; give it the same ledger.
    assert run(out, "-o", back, "--ledger", ledger, "--restore").returncode == 0
    restored = read_csv(back)
    for o, r in zip(original, restored):
        for col in o:
            if col == "Mailing Zip":
                assert r[col].endswith("XX")                    # zip is one-way by design
            else:
                assert r[col] == o[col]


def test_keep_and_drop_cols(tmp_path):
    src = write_csv(tmp_path / "in.csv")
    out = tmp_path / "out.csv"
    r = run(src, "-o", out, "--ledger", tmp_path / "l.json",
            "--keep-cols", "Contact ID", "--drop-cols", "Phone,Mailing Street")
    assert r.returncode == 0
    rows = read_csv(out)
    assert rows[0]["Contact ID"] == "C-001"
    assert "Phone" not in rows[0] and "Mailing Street" not in rows[0]


def test_same_ledger_gives_same_pseudonyms_across_files(tmp_path):
    a = write_csv(tmp_path / "a.csv")
    b = write_csv(tmp_path / "b.csv", [ROWS[0], ROWS[3], ROWS[1], ROWS[2]])
    ledger = tmp_path / "l.json"
    run(a, "-o", tmp_path / "a_out.csv", "--ledger", ledger)
    run(b, "-o", tmp_path / "b_out.csv", "--ledger", ledger)
    by_id_a = {r["Contact ID"]: r for r in read_csv(tmp_path / "a_out.csv")}
    by_id_b = {r["Contact ID"]: r for r in read_csv(tmp_path / "b_out.csv")}
    assert by_id_a == by_id_b


def test_missing_output_is_an_error(tmp_path):
    src = write_csv(tmp_path / "in.csv")
    r = run(src, "--ledger", tmp_path / "l.json")
    assert r.returncode == 1 and "--output required" in r.stderr


def test_keep_words_extend_the_filter(monkeypatch):
    monkeypatch.setattr(scrub, "CAMPAIGN_WORDS", set(scrub.CAMPAIGN_WORDS))
    assert plausible_person("Example Org", "Thanks from Example Org")
    scrub.CAMPAIGN_WORDS.update({"example"})
    assert not plausible_person("Example Org", "Thanks from Example Org")


GIFTS = [
    ["Gift ID", "Donor ID", "Amount", "Tribute Message", "Notes"],
    ["G-1", "C-001", "50", "In honor of Jane Doe", "call 212-555-0147"],
    ["G-2", "C-002", "75", "The Roe Family Gift", ""],
    ["G-3", "C-003", "20", "Books for Every Child", "ok"],
]


def test_text_columns_use_names_learned_from_an_earlier_file(tmp_path):
    contacts = write_csv(tmp_path / "contacts.csv")
    gifts = write_csv(tmp_path / "gifts.csv", GIFTS)
    ledger = tmp_path / "l.json"
    run(contacts, "-o", tmp_path / "c_out.csv", "--ledger", ledger)
    r = run(gifts, "-o", tmp_path / "g_out.csv", "--ledger", ledger, "--text-cols", "Tribute Message,Notes")
    assert r.returncode == 0, r.stderr
    c_out = {row["Contact ID"]: row for row in read_csv(tmp_path / "c_out.csv")}
    g_out = read_csv(tmp_path / "g_out.csv")
    # ids join across the two scrubbed files
    assert g_out[0]["Donor ID"] in c_out
    # the name in the text is the same invented name as in the contact row
    donor = c_out[g_out[0]["Donor ID"]]
    assert g_out[0]["Tribute Message"] == f"In honor of {donor['First Name']} {donor['Last Name']}"
    assert "Roe" not in g_out[1]["Tribute Message"]
    assert g_out[2]["Tribute Message"] == "Books for Every Child"
    assert "555-0147" not in g_out[0]["Notes"]
    # restore needs no flags: the column plan is in the ledger
    r = run(tmp_path / "g_out.csv", "-o", tmp_path / "g_back.csv", "--ledger", ledger, "--restore")
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "g_back.csv").read_text() == gifts.read_text().replace("\r", "")


def test_verify_passes_on_a_scrubbed_file_and_fails_on_a_leak(tmp_path):
    src = write_csv(tmp_path / "in.csv")
    out = tmp_path / "out.csv"
    ledger = tmp_path / "l.json"
    run(src, "-o", out, "--ledger", ledger)
    r = run(src, "--verify", out, "--ledger", ledger)
    assert r.returncode == 0 and "RESULT: PASS" in r.stdout, r.stdout
    # put one real email and one real last name back
    rows = [list(r_.values()) for r_ in read_csv(out)]
    rows[0][3] = "jane.doe@example.org"
    rows[1][2] = "Roe"
    write_csv(out, [ROWS[0]] + rows)
    r = run(src, "--verify", out, "--ledger", ledger)
    assert r.returncode == 1 and "RESULT: FAIL" in r.stdout
    assert '"Email"' in r.stdout and '"Last Name"' in r.stdout


def test_verify_fails_on_an_unscrubbed_file(tmp_path):
    src = write_csv(tmp_path / "in.csv")
    r = run(src, "--verify", src, "--ledger", tmp_path / "l.json")
    assert r.returncode == 1


def test_plan_warns_about_pii_in_kept_columns(tmp_path):
    rows = [["Id", "Comments", "Volunteer Lead", "Email Opt In", "Region"],
            ["1", "reach me at pat@example.org", "Dana Whitfield", "TRUE", "North"],
            ["2", "cell 212-555-0147", "Sam Okafor", "FALSE", "South"],
            ["3", "", "Priya Marsh", "TRUE", "North"]]
    src = write_csv(tmp_path / "in.csv", rows)
    r = run(src, "--plan", "--ledger", tmp_path / "l.json")
    assert r.returncode == 0
    assert 'WARNING: "Comments" is kept but 1 value(s) contain an email address' in r.stdout
    assert 'WARNING: "Comments" is kept but 1 value(s) contain a phone number' in r.stdout
    assert '"Volunteer Lead" is kept but 100% of its values look like names' in r.stdout
    assert '"Email Opt In" will be pseudonymized as email, but its values look like flags' in r.stdout
    assert not (tmp_path / "l.json").exists()


def test_duplicate_headers_and_unknown_columns_are_errors(tmp_path):
    src = write_csv(tmp_path / "in.csv", [["Name", "Name"], ["a", "b"]])
    assert run(src, "--plan").returncode == 1
    src = write_csv(tmp_path / "in2.csv")
    r = run(src, "--plan", "--text-cols", "No Such Column")
    assert r.returncode != 0 and "No Such Column" in r.stderr


def test_output_cannot_overwrite_input(tmp_path):
    src = write_csv(tmp_path / "in.csv")
    assert run(src, "-o", src, "--ledger", tmp_path / "l.json").returncode == 1


def test_a_fake_is_never_the_value_itself_or_a_known_real_value(tmp_path):
    led = Ledger(tmp_path / "l.json")
    # every number in the fictional range for one area code: the fakes must still differ
    reals = ["(212) 555-01%02d" % i for i in range(100)]
    for v in reals:                      # the command line does this for the whole file first
        led.reserve(v, "phone")
    fakes = [led.fake(v, "phone") for v in reals]
    assert not set(fakes) & set(reals)
    assert len(set(fakes)) == 100


def test_no_fake_equals_a_real_value_anywhere_in_the_file(tmp_path):
    # 800 contacts whose phones fill the fictional range for eight area codes
    rows = [["Contact ID", "Last Name", "Phone"]]
    rows += [[f"C{i}", "Doe", "(%d) 555-01%02d" % (212 + i // 100, i % 100)] for i in range(800)]
    src = write_csv(tmp_path / "in.csv", rows)
    out = tmp_path / "out.csv"
    assert run(src, "-o", out, "--ledger", tmp_path / "l.json").returncode == 0
    real = {r[2] for r in rows[1:]}
    assert not {r["Phone"] for r in read_csv(out)} & real
    r = run(src, "--verify", out, "--ledger", tmp_path / "l.json")
    assert r.returncode == 0 and "NOTE" not in r.stdout
