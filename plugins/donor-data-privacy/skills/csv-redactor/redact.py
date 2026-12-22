"""Donor-data CSV redactor — mask or pseudonymize PII in a CSV export.

Usage: python3 redact.py INPUT.csv [-o OUTPUT.csv] [--hash] [--bucket]
                          [--columns C[,C...]] [--keep C[,C...]]
                          [--salt SALT] [--yes]
"""
import argparse
import csv
import hashlib
import os
import re
import sys

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[\d][\d\s().\-]{6,}$")
_DIGIT = re.compile(r"\d")

# header keyword -> PII kind (first match wins; matched as normalized substring)
HEADER_PATTERNS = [
    ("email",  ("email", "e-mail", "emailaddress")),
    ("phone",  ("phone", "mobile", "cell", "telephone", "tel", "fax")),
    ("name",   ("name", "firstname", "lastname", "fullname", "contactname")),
    ("street", ("address", "street", "addr", "mailing")),
    ("city",   ("city", "town")),
    ("state",  ("state", "province", "region")),
    ("zip",    ("zip", "postal", "postcode")),
]
# kinds we KEEP (geographic context is useful and low-risk); never masked/hashed
KEEP_KINDS = {"city", "state"}
AMOUNT_KEYWORDS = ("amount", "gift", "donation", "total", "revenue", "pledge", "value", "contribution")

def _norm(s):  # normalize a header for matching
    return re.sub(r"[^a-z0-9]", "", s.lower())

def detect_pii_columns(header, rows, forced=None, keep=None):
    """Return (detected, uncertain).
    detected: {col_index: kind}. uncertain: [col_index,...] flagged by
    content sniffing but NOT by header name (surface for human review)."""
    forced = set(forced or [])
    keep = set(keep or [])
    detected, uncertain = {}, []
    for i, col in enumerate(header):
        kind = None
        norm = _norm(col)
        for k, kws in HEADER_PATTERNS:
            if any(kw in norm for kw in kws):
                kind = k
                break
        if kind is None:
            # content sniff: sample up to 20 non-empty values
            sample = [r[i].strip() for r in rows[:20] if i < len(r) and r[i].strip()]
            if sample and sum(bool(EMAIL_RE.match(v)) for v in sample) >= max(1, len(sample) * 0.6):
                kind, sniffed = "email", True
            elif sample and sum(bool(PHONE_RE.match(v)) and len(_DIGIT.findall(v)) >= 7 for v in sample) >= max(1, len(sample) * 0.6):
                kind, sniffed = "phone", True
            else:
                sniffed = False
            if kind and sniffed:
                uncertain.append(i)
        if kind:
            detected[i] = kind
    for i in keep:
        detected.pop(i, None)
        if i in uncertain:
            uncertain.remove(i)
    for i in forced:
        if i not in detected and 0 <= i < len(header):
            detected[i] = "generic"
    return detected, uncertain

def detect_amount_columns(header):
    return {i for i, col in enumerate(header) if any(kw in _norm(col) for kw in AMOUNT_KEYWORDS)}

def mask_email(v):
    v = v.strip()
    if "@" not in v or not EMAIL_RE.match(v):
        return "[redacted]"
    local, _, domain = v.partition("@")
    return (local[:1] or "*") + "***@" + domain

def mask_name(v):
    parts = [p for p in re.split(r"\s+", v.strip()) if p]
    if not parts:
        return "[redacted]"
    return ".".join(p[0].upper() for p in parts) + "."

def mask_phone(v):
    if len(_DIGIT.findall(v)) < 4:
        return "[redacted]"
    out, kept = [], 0
    for ch in reversed(v):
        if ch.isdigit():
            kept += 1
            out.append(ch if kept <= 4 else "X")
        else:
            out.append(ch)
    return "".join(reversed(out))

def mask_zip(v):
    v = v.strip()
    return v[:3] + "X" * (len(v) - 3) if len(v) > 3 else "X" * len(v)

def mask_generic(v):
    return "[redacted]" if v.strip() else v
def pseudonym(value, salt):
    if not value.strip():
        return value
    return hashlib.sha256((salt + "|" + value).encode("utf-8")).hexdigest()[:12]
def bucket_amount(v):
    s = re.sub(r"[,$\s]", "", v.strip())
    try:
        x = float(s)
    except ValueError:
        return v
    if x < 100: return "$0–99"
    if x < 500: return "$100–499"
    if x < 1000: return "$500–999"
    if x < 5000: return "$1k–4.9k"
    return "$5k+"
_MASKERS = {
    "email": mask_email, "name": mask_name, "phone": mask_phone,
    "zip": mask_zip, "street": mask_generic, "generic": mask_generic,
}

def redact_rows(header, rows, detected, amount_cols, mode, bucket, salt):
    """Return new rows. detected: {idx: kind} (KEEP_KINDS already excluded by
    detection consumers OR handled here). mode: 'mask' | 'hash'."""
    out = []
    for r in rows:
        new = list(r)
        for i, kind in detected.items():
            if i >= len(new) or kind in KEEP_KINDS:
                continue
            val = new[i]
            if not val.strip():
                continue
            if mode == "hash":
                new[i] = pseudonym(val, salt)
            else:
                new[i] = _MASKERS.get(kind, mask_generic)(val)
        if bucket:
            for i in amount_cols:
                if i < len(new):
                    new[i] = bucket_amount(new[i])
        out.append(new)
    return out

def _summary(header, detected, uncertain, amount_cols, bucket):
    lines = ["Detected columns to transform:"]
    for i, kind in sorted(detected.items()):
        keep = " (KEPT, geographic)" if kind in KEEP_KINDS else ""
        lines.append(f"  [{i}] {header[i]} -> {kind}{keep}")
    if bucket and amount_cols:
        lines.append("Amount columns to bucket: " + ", ".join(f"[{i}] {header[i]}" for i in sorted(amount_cols)))
    if uncertain:
        lines.append("UNCERTAIN (flagged by content, not header — verify): "
                     + ", ".join(f"[{i}] {header[i]}" for i in uncertain))
    return "\n".join(lines)

def _parse_cols(spec, header):
    """Accept comma-separated column names or 0-based indices."""
    if not spec:
        return []
    out = []
    for tok in spec.split(","):
        tok = tok.strip()
        if tok.isdigit():
            out.append(int(tok))
        elif tok in header:
            out.append(header.index(tok))
    return out

def main(argv=None):
    p = argparse.ArgumentParser(description="Redact PII in a donor CSV (writes a new file).")
    p.add_argument("input")
    p.add_argument("-o", "--output")
    p.add_argument("--hash", action="store_true", help="pseudonymize instead of mask")
    p.add_argument("--bucket", action="store_true", help="bucket gift amounts into ranges")
    p.add_argument("--columns", help="force these columns (names or 0-based indices)")
    p.add_argument("--keep", help="exempt these columns from redaction")
    p.add_argument("--salt", default="csv-redactor", help="salt for --hash (pin to keep pseudonyms stable across runs)")
    p.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    a = p.parse_args(argv)

    out_path = a.output or (os.path.splitext(a.input)[0] + "_redacted.csv")
    if os.path.abspath(out_path) == os.path.abspath(a.input):
        print("ERROR: output path must differ from the input (never overwrite the source).", file=sys.stderr)
        return 2

    with open(a.input, newline="") as f:
        reader = list(_csv_reader(f))
    if not reader:
        print("ERROR: empty input.", file=sys.stderr)
        return 2
    header, rows = reader[0], reader[1:]

    forced = _parse_cols(a.columns, header)
    keep = _parse_cols(a.keep, header)
    detected, uncertain = detect_pii_columns(header, rows, forced=forced, keep=keep)
    amount_cols = detect_amount_columns(header)

    print(_summary(header, detected, uncertain, amount_cols, a.bucket))
    if not a.yes:
        resp = input(f"\nWrite redacted copy to {out_path}? [y/N] ").strip().lower()
        if resp not in ("y", "yes"):
            print("Aborted.")
            return 1

    new_rows = redact_rows(header, rows, detected, amount_cols,
                           mode="hash" if a.hash else "mask", bucket=a.bucket, salt=a.salt)
    with open(out_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(new_rows)
    print(f"Wrote {len(new_rows)} rows to {out_path}")
    return 0

def _csv_reader(f):
    return csv.reader(f)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
