import csv

import openpyxl
import pytest

from match_contacts import (
    Candidate,
    EmailHit,
    build_crm_indexes,
    canonical_first_name,
    detect_contact_columns,
    extract_emails,
    extract_handles,
    extract_row_candidates,
    find_header_row,
    fuzzy_score,
    is_name_column,
    load_crm,
    main,
    match_row,
    name_from_email,
    name_from_handle,
    name_from_plain_text,
)


# ---------------------------------------------------------------------------
# Per-cell extractors
# ---------------------------------------------------------------------------

def test_name_from_handle_splits_camel_case_and_drops_credentials():
    assert name_from_handle("AaronWhitfieldCFP") == ("Aaron", "Whitfield")
    assert name_from_handle("danaOkafor") == ("Dana", "Okafor")


def test_name_from_handle_returns_none_when_unsplittable_or_ambiguous():
    assert name_from_handle("pennywiseshow") is None  # single token, no case cues
    assert name_from_handle("priya") is None  # single token
    assert name_from_handle("DCGardener") is None  # "DC" dropped as short acronym, 1 word left
    assert name_from_handle("KatieMarshTorres") is None  # 3 name-like words, too ambiguous to pick 2


def test_name_from_email_parses_dotted_local_part():
    assert name_from_email("jane.doe@example.org") == ("Jane", "Doe")
    assert name_from_email("john_smith@example.com") == ("John", "Smith")


def test_name_from_email_skips_generic_and_unsplittable():
    assert name_from_email("info@example.net") is None
    assert name_from_email("podcast@example.com") is None
    assert name_from_email("jdoe@example.com") is None  # concatenated, ambiguous


def test_name_from_plain_text_takes_first_line_and_strips_title():
    assert name_from_plain_text("Robert Hale\nSenior Correspondent") == ("Robert", "Hale")
    assert name_from_plain_text("Sam Bennett & Lee Castellano") is None  # not 2-3 tokens


def test_name_from_plain_text_rejects_show_names_and_non_titlecase():
    assert name_from_plain_text("GardenLab") is None  # single token
    assert name_from_plain_text("example.com/contact") is None


def test_extract_emails_and_handles():
    text = "@pennywiseshow (YT/IG)\n@AaronWhitfieldCFP (X)\n@JoMarloweCFP (X)"
    assert extract_handles(text) == ["pennywiseshow", "AaronWhitfieldCFP", "JoMarloweCFP"]
    assert extract_emails("example.com/contact\npodcast@example.com") == ["podcast@example.com"]


def test_extract_handles_ignores_the_domain_part_of_an_email():
    # "@example" must not be pulled out of "podcast@example.com" as a handle
    assert extract_handles("example.com/contact\npodcast@example.com") == []


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------

def test_canonical_first_name_resolves_nicknames():
    assert canonical_first_name("Katie") == canonical_first_name("Katherine") == "katherine"
    assert canonical_first_name("Bob") == canonical_first_name("Robert") == "robert"


# ---------------------------------------------------------------------------
# Header / column detection
# ---------------------------------------------------------------------------

def test_find_header_row_skips_banner_rows():
    rows = [
        ["Tracker Title", None, None],
        ["Subtitle line", None, None],
        ["Tier", "Name", "Contact / Handle"],
        ["1", "Jane Doe", "@janedoe"],
    ]
    assert find_header_row(rows) == 2


def test_detect_contact_columns_by_keyword_with_fallback():
    header = ["Tier", "Name / Show", "Audience Size", "Contact / Handle", "Email / Website"]
    assert detect_contact_columns(header) == [1, 3, 4]
    assert detect_contact_columns(["Foo", "Bar"]) == [0, 1]  # no keyword hits -> scan everything


# ---------------------------------------------------------------------------
# Row candidate extraction
# ---------------------------------------------------------------------------

def test_extract_row_candidates_from_mixed_columns():
    header = ["Name / Show", "Contact / Handle", "Email / Website"]
    row = [
        "Robert Hale",
        "@AaronWhitfieldCFP (X)",
        "example.com/contact\npodcast@example.com",
    ]
    emails, candidates = extract_row_candidates(header, row, [0, 1, 2])
    assert emails == [EmailHit("podcast@example.com", "Email / Website")]
    names = {(c.first, c.last) for c in candidates}
    assert ("Robert", "Hale") in names
    assert ("Aaron", "Whitfield") in names
    assert len(candidates) == 2  # generic email produced no name candidate


# ---------------------------------------------------------------------------
# Matching tiers
# ---------------------------------------------------------------------------

def _crm(rows):
    return build_crm_indexes(rows)


def test_fuzzy_score_gates_on_last_name_similarity():
    assert fuzzy_score("Katie", "Marsh", "Katherine", "Marsh") == pytest.approx(100.0)
    assert fuzzy_score("Jane", "Doe", "Jane", "Smith") is None


def test_match_row_email_tier_wins_over_fuzzy():
    from match_contacts import CrmContact
    crm_rows = [CrmContact(0, "003X", "Jane", "Doe", {"jane.doe@example.org"})]
    email_index, exact_index = _crm(crm_rows)
    emails = [EmailHit("jane.doe@example.org", "Email")]
    candidates = [Candidate("Janet", "Doey", "plain_name", "Name", "Janet Doey")]
    result = match_row(emails, candidates, crm_rows, email_index, exact_index)
    assert result.status == "Matched"
    assert result.method == "email"
    assert result.crm_indexes == [0]


def test_match_row_exact_name_tier():
    from match_contacts import CrmContact
    crm_rows = [CrmContact(0, "003X", "Katherine", "Marsh", set())]
    email_index, exact_index = _crm(crm_rows)
    candidates = [Candidate("Katie", "Marsh", "handle", "Contact / Handle", "@KatieMarsh")]
    result = match_row([], candidates, crm_rows, email_index, exact_index)
    assert result.status == "Matched"
    assert result.method == "exact_name"
    assert result.crm_indexes == [0]


def test_match_row_fuzzy_tier_below_threshold_is_unmatched():
    from match_contacts import CrmContact
    crm_rows = [CrmContact(0, "003X", "Robert", "Frankfurt", set())]
    email_index, exact_index = _crm(crm_rows)
    candidates = [Candidate("Robert", "Hale", "plain_name", "Name", "Robert Hale")]
    result = match_row([], candidates, crm_rows, email_index, exact_index, threshold=95)
    assert result.status == "Unmatched"
    assert result.extracted_name == "Robert Hale"  # still surfaced for review


def test_match_row_ambiguous_when_multiple_crm_rows_tie():
    from match_contacts import CrmContact
    crm_rows = [
        CrmContact(0, "003A", "Katherine", "Marsh", set()),
        CrmContact(1, "003B", "Katherine", "Marsh", set()),
    ]
    email_index, exact_index = _crm(crm_rows)
    candidates = [Candidate("Katie", "Marsh", "handle", "Contact / Handle", "@KatieMarsh")]
    result = match_row([], candidates, crm_rows, email_index, exact_index)
    assert result.status == "Ambiguous"
    assert result.crm_indexes == [0, 1]


def test_match_row_unmatched_with_no_candidates():
    result = match_row([], [], [], {}, {})
    assert result.status == "Unmatched"
    assert result.extracted_name == ""


# ---------------------------------------------------------------------------
# CRM loading
# ---------------------------------------------------------------------------

def test_load_crm_detects_id_first_last_and_multiple_email_columns(tmp_path):
    path = tmp_path / "crm.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "Case Safe Contact ID", "First Name", "Last Name",
            "Email", "Alternate Email", "Personal Email",
        ])
        w.writerow(["003Qj1", "Samuel", "Bennett", "sbennett@example.com", "", "sbennett@example.com"])
    rows = load_crm(str(path))
    assert len(rows) == 1
    r = rows[0]
    assert r.id == "003Qj1"
    assert r.first == "Samuel"
    assert r.last == "Bennett"
    assert r.emails == {"sbennett@example.com"}


def test_load_crm_raises_without_first_last_columns(tmp_path):
    path = tmp_path / "bad.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Email"])
        w.writerow(["a@example.com"])
    with pytest.raises(ValueError):
        load_crm(str(path))


# ---------------------------------------------------------------------------
# Name-column detection
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("header", [
    "First Name", "first name", "FirstName", "Contact First Name",
    "Given Name", "Forename", "first_name",
])
def test_is_name_column_accepts_real_first_name_headers(header):
    assert is_name_column(header, "first")


@pytest.mark.parametrize("header", [
    "Last Name", "LastName", "Surname", "Family Name", "Contact Last Name",
])
def test_is_name_column_accepts_real_last_name_headers(header):
    assert is_name_column(header, "last")


@pytest.mark.parametrize("header,kind", [
    ("First Gift Date", "first"),
    ("First Gift Amount", "first"),
    ("First Gift Amount Currency", "first"),
    ("Last Gift Date", "last"),
    ("Last Gift Amount", "last"),
    ("Last Activity Date", "last"),
    ("Last Modified Date", "last"),
    ("Total Gifts Last FY", "last"),
    ("Largest Gift Date", "last"),
    ("Primary Contact", "first"),
    ("Account Name", "first"),
    ("", "first"),
])
def test_is_name_column_rejects_measures_and_non_names(header, kind):
    assert not is_name_column(header, kind)


def test_load_crm_refuses_a_salesforce_export_whose_only_matches_are_gift_dates(tmp_path):
    """The production failure: 'First Gift Date' / 'Last Gift Date' used to bind
    silently, so every row was compared against a date and came back Unmatched
    with no signal that the run was meaningless."""
    path = tmp_path / "sf_export.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Case Safe Contact ID", "Account Name", "Primary Contact",
                    "Email", "Last Gift Date", "First Gift Date"])
        w.writerow(["003AAA", "Smith Household", "Jane Smith",
                    "jane@example.com", "2026-01-05", "2019-04-02"])
    with pytest.raises(ValueError) as exc:
        load_crm(str(path))
    msg = str(exc.value)
    assert "First Gift Date" in msg and "Last Gift Date" in msg
    assert "not name-like" in msg


def test_load_crm_error_lists_the_headers_it_saw(tmp_path):
    path = tmp_path / "bad.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Account Name", "Email"])
        w.writerow(["Acme", "a@example.com"])
    with pytest.raises(ValueError, match="Account Name"):
        load_crm(str(path))


def test_load_crm_warns_about_duplicate_headers(tmp_path, capsys):
    """csv.DictReader silently keeps only the last column of a repeated header."""
    path = tmp_path / "dupes.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Primary Contact", "Primary Contact", "First Name",
                    "Last Name", "Email"])
        w.writerow(["Jane", "Smith", "Jane", "Smith", "jane@example.com"])
    rows = load_crm(str(path))
    assert len(rows) == 1 and rows[0].first == "Jane"
    err = capsys.readouterr().err
    assert "duplicate header" in err and "Primary Contact" in err


def test_load_crm_does_not_warn_on_a_clean_header_row(tmp_path, capsys):
    path = tmp_path / "clean.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["First Name", "Last Name", "Email"])
        w.writerow(["Jane", "Smith", "jane@example.com"])
    load_crm(str(path))
    assert capsys.readouterr().err == ""


def test_load_crm_still_accepts_compact_and_qualified_name_headers(tmp_path):
    path = tmp_path / "variants.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Contact First Name", "Surname", "Email", "Last Gift Date"])
        w.writerow(["Samuel", "Bennett", "s@example.com", "2026-01-05"])
    rows = load_crm(str(path))
    assert (rows[0].first, rows[0].last) == ("Samuel", "Bennett")


# ---------------------------------------------------------------------------
# End-to-end CLI
# ---------------------------------------------------------------------------

def _write_source_workbook(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Outreach List"
    ws.append(["SPRING APPEAL — Tracker"])
    ws.append(["Example Org | Soft Launch"])
    ws.append(["Tier", "Name / Show", "Contact / Handle", "Email / Website"])
    ws.append(["1", "Notes with Katie", "@noteswithkatie (IG)\n@KatieMarshTorres (X)",
               "example.org\nkatie@example.org"])
    ws.append(["2", "Maple Street Weekly", "@maplestreetweekly (IG)",
               "example.net/contact\ninfo@example.net"])
    wb.save(path)


def _write_crm_csv(path):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Case Safe Contact ID", "First Name", "Last Name", "Email", "Personal Email"])
        w.writerow(["003AAA", "Katherine", "Marsh Torres", "katie@example.org", ""])


def test_cli_annotates_source_workbook_in_place_copy(tmp_path):
    source = tmp_path / "tracker.xlsx"
    crm = tmp_path / "crm.csv"
    _write_source_workbook(source)
    _write_crm_csv(crm)

    rc = main([str(source), str(crm), "--threshold", "80"])
    assert rc == 0

    out_path = tmp_path / "tracker_matched.xlsx"
    assert out_path.exists()

    wb = openpyxl.load_workbook(out_path)
    ws = wb["Outreach List"]
    header = [c.value for c in ws[3]]
    assert "CM: Match Status" in header
    assert "CM: Case Safe Contact ID" in header

    status_col = header.index("CM: Match Status") + 1
    contact_id_col = header.index("CM: Case Safe Contact ID") + 1

    # Row 4 (Notes with Katie): email matches CRM directly -> Matched
    assert ws.cell(row=4, column=status_col).value == "Matched"
    assert ws.cell(row=4, column=contact_id_col).value == "003AAA"

    # Row 5 (Maple Street Weekly): no CRM record -> Unmatched
    assert ws.cell(row=5, column=status_col).value == "Unmatched"

    # Source file itself must be untouched
    src_wb = openpyxl.load_workbook(source)
    src_ws = src_wb["Outreach List"]
    assert src_ws.max_column == 4


def test_cli_refuses_to_overwrite_source(tmp_path):
    source = tmp_path / "tracker.xlsx"
    crm = tmp_path / "crm.csv"
    _write_source_workbook(source)
    _write_crm_csv(crm)
    rc = main([str(source), str(crm), "-o", str(source)])
    assert rc != 0


# ---------------------------------------------------------------------------
# Name forms, accents and the fuzzy gate
# ---------------------------------------------------------------------------

from match_contacts import (  # noqa: E402
    canonical_last_name,
    edit_distance,
    names_from_plain_text,
)


@pytest.mark.parametrize("text,expected", [
    ("Robert Hale", [("Robert", "Hale")]),
    ("Robert Hale, Senior Editor", [("Robert", "Hale")]),
    ("Robert Hale, CFP", [("Robert", "Hale")]),
    ("Hale, Robert", [("Robert", "Hale")]),
    ("Garcia-Lopez, Ronald", [("Ronald", "Garcia-Lopez")]),
    ("Hale, Robert J.", [("Robert", "Hale")]),
    ("Noor Van Dyke", [("Noor", "Van Dyke")]),
    ("Maria De la Cruz", [("Maria", "De la Cruz")]),
    ("Jane Q. Doe", [("Jane", "Doe")]),
    ("Renée Gómez", [("Renée", "Gómez")]),
    ("Björn O'Brien", [("Björn", "O'Brien")]),
    ("Olu Ivanov Jr.", [("Olu", "Ivanov")]),
    ("The Morning Ledger", []),
    ("Maple Street Weekly Podcast", []),
    ("robert frank", []),
    ("", []),
])
def test_names_from_plain_text(text, expected):
    assert names_from_plain_text(text) == expected


def test_a_two_word_surname_before_a_comma_offers_both_readings():
    # "Van Dyke, Noor" is Last, First. "Sarah Moore, Editor" is Name, Title. The
    # shapes are the same, so both readings are offered and the CRM decides.
    assert ("Noor", "Van Dyke") in names_from_plain_text("Van Dyke, Noor")
    assert ("Sarah", "Moore") in names_from_plain_text("Sarah Moore, Editor")


@pytest.mark.parametrize("a,b", [("Muñoz", "Munoz"), ("Müller", "Muller"), ("Ivanov Jr.", "Ivanov"),
                                 ("Van Dyke", "VanDyke"), ("O'Brien", "OBrien"), ("Peña III", "Pena")])
def test_canonical_last_name_folds_accents_suffixes_and_spacing(a, b):
    assert canonical_last_name(a) == canonical_last_name(b)


@pytest.mark.parametrize("a,b,d", [("lopez", "loez", 1), ("martin", "martni", 1), ("miller", "miiller", 1),
                                   ("wilson", "wilsonson", 3), ("smith", "smith", 0), ("doe", "roe", 1)])
def test_edit_distance_counts_a_swap_as_one(a, b, d):
    assert edit_distance(a, b) == d


@pytest.mark.parametrize("cand,crm", [
    (("Ashley", "Loez"), ("Ashley", "Lopez")),            # dropped letter
    (("Timothy", "Martni"), ("Timothy", "Martin")),       # swapped letters
    (("Chen", "Miiller"), ("Chen", "Miller")),            # doubled letter
    (("Katie", "Marsh"), ("Katherine", "Marsh")),         # nickname
    (("Jonathon", "Whitfield"), ("Jonathan", "Whitfield")),   # first name one slip off
])
def test_fuzzy_accepts_typing_slips(cand, crm):
    assert fuzzy_score(*cand, *crm) is not None


@pytest.mark.parametrize("cand,crm", [
    (("Sarah", "Wilsonson"), ("Sarah", "Wilson")),        # a different surname that shares letters
    (("Sarah", "Johns"), ("Sarah", "Johnson")),
    (("Karen", "Haddad"), ("Kevin", "Haddad")),           # a relative
    (("Dan", "Okafor"), ("Dana", "Okafor")),              # short first names are not slips of each other
    (("Maria", "Loez"), ("Mario", "Lopez")),              # slips in both names at once
])
def test_fuzzy_rejects_different_people(cand, crm):
    assert fuzzy_score(*cand, *crm) is None


def test_accented_and_reversed_names_match_end_to_end():
    from match_contacts import CrmContact
    people = [("Renée", "Muñoz"), ("Ronald", "Garcia-Lopez"), ("Noor", "Van Dyke"), ("Olu", "Ivanov Jr.")]
    crm = [CrmContact(i, f"C{i}", first, last, set()) for i, (first, last) in enumerate(people)]
    email_index, exact_index = build_crm_indexes(crm)
    header = ["Name"]
    for cell, want in [("Renee Munoz", 0), ("Renée Muñoz, Senior Editor", 0), ("Garcia-Lopez, Ronald", 1),
                       ("Noor Van Dyke", 2), ("Van Dyke, Noor", 2), ("Olu Ivanov", 3)]:
        emails, candidates = extract_row_candidates(header, [cell], [0])
        result = match_row(emails, candidates, crm, email_index, exact_index)
        assert (result.status, result.crm_indexes) == ("Matched", [want]), cell
