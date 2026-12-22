from redact import detect_pii_columns, mask_email, mask_name, mask_phone, mask_zip, mask_generic, pseudonym
from redact import detect_amount_columns, bucket_amount
from redact import redact_rows
import csv as _csv
from redact import main

def test_detects_by_header_name():
    header = ["Donor Name", "Email", "Gift Amount", "City"]
    rows = [["Jane Doe", "jane@example.org", "100", "Austin"]]
    detected, uncertain = detect_pii_columns(header, rows)
    assert detected[0] == "name"
    assert detected[1] == "email"
    assert detected[3] == "city"      # kept-kind still detected/reported
    assert 2 not in detected           # amount is not PII

def test_content_sniff_flags_uncertain_email_without_header():
    header = ["col_a", "col_b"]
    rows = [["jane@example.org", "hello"], ["bob@example.net", "world"]]
    detected, uncertain = detect_pii_columns(header, rows)
    assert detected[0] == "email"
    assert 0 in uncertain              # flagged by content, not header -> double-check

def test_keep_removes_and_columns_forces():
    header = ["Email", "Notes"]
    rows = [["jane@example.org", "vip"]]
    detected, _ = detect_pii_columns(header, rows, forced=[1], keep=[0])
    assert 0 not in detected           # --keep exempts Email
    assert detected[1] == "generic"    # --columns forces Notes, kind unknown -> generic

def test_mask_email():
    assert mask_email("jane.doe@example.org") == "j***@example.org"
    assert mask_email("notanemail") == "[redacted]"

def test_mask_name():
    assert mask_name("Jane Doe") == "J.D."
    assert mask_name("  ") == "[redacted]"

def test_mask_phone_keeps_last_4_and_formatting():
    assert mask_phone("212-555-0134") == "XXX-XXX-0134"
    assert mask_phone("(212) 555-0134") == "(XXX) XXX-0134"
    assert mask_phone("123") == "[redacted]"

def test_mask_zip():
    assert mask_zip("10001") == "100XX"
    assert mask_zip("10") == "XX"

def test_mask_generic():
    assert mask_generic("anything") == "[redacted]"
    assert mask_generic("") == ""

def test_pseudonym_is_consistent_within_a_salt():
    a = pseudonym("Jane Doe", "s1")
    b = pseudonym("Jane Doe", "s1")
    assert a == b and a != "Jane Doe" and len(a) == 12

def test_pseudonym_differs_by_value_and_salt():
    assert pseudonym("Jane Doe", "s1") != pseudonym("John Roe", "s1")
    assert pseudonym("Jane Doe", "s1") != pseudonym("Jane Doe", "s2")

def test_pseudonym_passes_through_blank():
    assert pseudonym("", "s1") == ""

def test_detect_amount_columns():
    header = ["Donor Name", "Gift Amount", "Total Revenue", "Notes"]
    assert detect_amount_columns(header) == {1, 2}

def test_bucket_amount():
    assert bucket_amount("50") == "$0–99"
    assert bucket_amount("100") == "$100–499"
    assert bucket_amount("750") == "$500–999"
    assert bucket_amount("$2,500") == "$1k–4.9k"
    assert bucket_amount("10000") == "$5k+"
    assert bucket_amount("n/a") == "n/a"   # non-numeric passes through

def _fixture():
    header = ["Donor Name", "Email", "Phone", "City", "Gift Amount"]
    rows = [["Jane Doe", "jane@example.org", "212-555-0134", "Austin", "2500"]]
    detected, _ = detect_pii_columns(header, rows)
    amounts = detect_amount_columns(header)
    return header, rows, detected, amounts

def test_mask_mode_keeps_city_masks_pii():
    header, rows, detected, amounts = _fixture()
    out = redact_rows(header, rows, detected, amounts, mode="mask", bucket=False, salt="s")
    assert out[0] == ["J.D.", "j***@example.org", "XXX-XXX-0134", "Austin", "2500"]

def test_hash_mode_pseudonymizes_pii_keeps_city():
    header, rows, detected, amounts = _fixture()
    out = redact_rows(header, rows, detected, amounts, mode="hash", bucket=False, salt="s")
    assert out[0][0] != "Jane Doe" and len(out[0][0]) == 12   # name hashed
    assert out[0][3] == "Austin"                               # city kept
    assert out[0][4] == "2500"                                 # amount untouched (no --bucket)

def test_bucket_applies_to_amounts():
    header, rows, detected, amounts = _fixture()
    out = redact_rows(header, rows, detected, amounts, mode="mask", bucket=True, salt="s")
    assert out[0][4] == "$1k–4.9k"

def _write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        w = _csv.writer(f); w.writerow(header); w.writerows(rows)

def test_cli_writes_redacted_copy_and_never_touches_source(tmp_path):
    src = tmp_path / "donors.csv"
    _write_csv(src, ["Donor Name", "Email", "City"], [["Jane Doe", "jane@example.org", "Austin"]])
    before = src.read_bytes()
    rc = main([str(src), "--yes"])
    assert rc == 0
    out = tmp_path / "donors_redacted.csv"
    assert out.exists()
    body = out.read_text()
    assert "J.D." in body and "j***@example.org" in body and "Austin" in body
    assert "Jane Doe" not in body and "jane@example.org" not in body
    assert src.read_bytes() == before            # source byte-identical

def test_cli_refuses_to_overwrite_source(tmp_path):
    src = tmp_path / "d.csv"
    _write_csv(src, ["Email"], [["a@example.com"]])
    rc = main([str(src), "-o", str(src), "--yes"])
    assert rc != 0                                 # must refuse
