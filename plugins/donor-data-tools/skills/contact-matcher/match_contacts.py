"""Contact matcher — extract candidate person names from a messy outreach
workbook and match them against a clean CRM export.

Usage: python3 match_contacts.py SOURCE.xlsx CRM.csv [-o OUTPUT.xlsx]
                                 [--sheet NAME [NAME ...]] [--threshold N]
"""
import argparse
import csv
import difflib
import os
import re
import sys
import unicodedata
from collections import namedtuple

import openpyxl

# ---------------------------------------------------------------------------
# Extraction constants
# ---------------------------------------------------------------------------

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
# negative lookbehind excludes the domain part of an email (e.g. the "@example"
# in "podcast@example.com") — a real handle mention is never preceded by a
# local-part character or dot, only by whitespace/newline/start-of-string.
HANDLE_RE = re.compile(r"(?<![\w.])@([A-Za-z][A-Za-z0-9_]*)")

CREDENTIAL_TOKENS = {
    "cfp", "cfa", "cpa", "md", "phd", "esq", "jr", "sr", "rn", "do", "dc",
    "llc", "inc", "mba", "jd",
}

GENERIC_EMAIL_LOCALS = {
    "info", "contact", "podcast", "press", "media", "hello", "support",
    "admin", "team", "business", "editorial", "tips", "advertise", "sales",
    "help", "office", "general", "inquiries", "pr", "marketing",
}

# column headers considered likely to hold contact info (case-insensitive substring)
CONTACT_HEADER_KEYWORDS = (
    "name", "contact", "handle", "journalist", "email", "website",
    "author", "host",
)

NAME_STOPWORDS = {
    "the", "show", "inc", "llc", "team", "group", "podcast", "media",
    "news", "and", "or", "of", "with",
}

# first-name variant -> canonical form, for nickname-aware matching
NICKNAME_MAP = {
    "bob": "robert", "rob": "robert", "robbie": "robert", "bobby": "robert",
    "katie": "katherine", "kate": "katherine", "kathy": "katherine", "katy": "katherine",
    "bill": "william", "will": "william", "billy": "william", "liam": "william",
    "jim": "james", "jimmy": "james", "jamie": "james",
    "mike": "michael", "mick": "michael",
    "dave": "david", "davey": "david",
    "steve": "steven", "stevie": "steven",
    "chris": "christopher", "topher": "christopher",
    "tom": "thomas", "tommy": "thomas",
    "dan": "daniel", "danny": "daniel",
    "matt": "matthew",
    "andy": "andrew", "drew": "andrew",
    "nick": "nicholas",
    "sam": "samuel",
    "joe": "joseph", "joey": "joseph",
    "ben": "benjamin", "benji": "benjamin",
    "alex": "alexander",
    "tony": "anthony",
    "ed": "edward", "eddie": "edward", "ted": "edward",
    "greg": "gregory",
    "ken": "kenneth",
    "larry": "lawrence",
    "rick": "richard", "ricky": "richard", "dick": "richard",
    "beth": "elizabeth", "liz": "elizabeth", "eliza": "elizabeth", "betty": "elizabeth",
    "sue": "susan", "susie": "susan",
    "peggy": "margaret", "meg": "margaret", "maggie": "margaret",
    "patty": "patricia", "pat": "patricia", "tricia": "patricia",
    "cindy": "cynthia",
    "jen": "jennifer", "jenny": "jennifer",
    "vicky": "victoria", "vicki": "victoria",
    "andi": "andrea",
}

Candidate = namedtuple("Candidate", ["first", "last", "method", "source_header", "source_text"])
EmailHit = namedtuple("EmailHit", ["email", "source_header"])
CrmContact = namedtuple("CrmContact", ["idx", "id", "first", "last", "emails"])
MatchResult = namedtuple(
    "MatchResult",
    ["status", "method", "score", "crm_indexes", "extracted_name", "extraction_source"],
)

OUTPUT_COLUMNS = [
    "CM: Extracted Name",
    "CM: Extraction Source",
    "CM: Match Status",
    "CM: Match Method",
    "CM: Match Score",
    "CM: CRM First Name",
    "CM: CRM Last Name",
    "CM: CRM Email",
    "CM: Case Safe Contact ID",
]


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------

def _norm_word(s):
    """Lowercase letters only, with accents folded: 'Muñoz' and 'Munoz' are one name."""
    folded = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z]", "", folded.lower())


def canonical_first_name(s):
    n = _norm_word(s)
    return NICKNAME_MAP.get(n, n)


NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
NAME_PARTICLES = {"van", "von", "de", "la", "del", "della", "di", "da", "le", "du", "st", "bin", "ibn", "al", "el"}


def canonical_last_name(s):
    """'Ivanov Jr.' -> 'ivanov'; 'Van Dyke' -> 'vandyke'."""
    words = [w for w in s.split() if _norm_word(w) not in NAME_SUFFIXES]
    return _norm_word(" ".join(words) if words else s)


# ---------------------------------------------------------------------------
# Per-cell extractors
# ---------------------------------------------------------------------------

def split_camel_case(s):
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return spaced.split()


def strip_credentials(tokens):
    out = []
    for t in tokens:
        if t.lower() in CREDENTIAL_TOKENS:
            continue
        if t.isupper() and len(t) <= 3:
            continue
        out.append(t)
    return out


def name_from_handle(handle):
    """@AaronWhitfieldCFP -> (Aaron, Whitfield); @pennywiseshow -> None (unsplittable)."""
    words = strip_credentials(split_camel_case(handle))
    words = [w for w in words if w.isalpha() and len(w) >= 2]
    if len(words) != 2:
        return None
    return (words[0].capitalize(), words[1].capitalize())


def extract_handles(text):
    return HANDLE_RE.findall(text or "")


def extract_emails(text):
    return EMAIL_RE.findall(text or "")


def is_generic_email(local_part):
    return local_part.lower() in GENERIC_EMAIL_LOCALS


def name_from_email(email):
    """jane.doe@example.org -> (Jane, Doe); info@example.org -> None (generic); jdoe@example.org -> None (unsplittable)."""
    local = email.split("@", 1)[0]
    if is_generic_email(local):
        return None
    for sep in (".", "_", "-"):
        if sep in local:
            parts = [p for p in local.split(sep) if p]
            if len(parts) == 2 and all(p.isalpha() for p in parts):
                return (parts[0].capitalize(), parts[1].capitalize())
            return None
    return None


def _is_name_token(t):
    """A capitalized word of letters, apostrophes and hyphens, in any alphabet."""
    return bool(t) and t[0].isupper() and all(ch.isalpha() or ch in "'\u2019-" for ch in t)


def _split_name(tokens):
    """['Noor', 'Van', 'Dyke'] -> ('Noor', 'Van Dyke'); ['Jane', 'Q', 'Doe'] -> ('Jane', 'Doe')."""
    tokens = strip_credentials(tokens)
    if not 2 <= len(tokens) <= 4:
        return None
    if any(t.lower() in NAME_STOPWORDS for t in tokens):
        return None
    if not _is_name_token(tokens[0]) or not all(_is_name_token(t) or t.lower() in NAME_PARTICLES for t in tokens):
        return None
    for i in range(1, len(tokens) - 1):
        if tokens[i].lower() in NAME_PARTICLES:
            return (tokens[0], " ".join(tokens[i:]))
    if len(tokens) == 4:
        return None
    return (tokens[0], tokens[-1])


def names_from_plain_text(text):
    """Every way the first line of a cell reads as a person's name.

    'Robert Hale'                -> [(Robert, Hale)]
    'Robert Hale, Senior Editor' -> [(Robert, Hale)]
    'Hale, Robert'               -> [(Robert, Hale)]
    'Van Dyke, Noor'              -> [(Noor, Van Dyke), (Van, Dyke)]   the CRM match decides
    """
    if not text:
        return []
    first_line = text.split("\n")[0].strip()
    clean = lambda part: [t.strip(",.") for t in part.split() if t.strip(",.")]  # noqa: E731
    out = []
    if "," in first_line:
        head, _, tail = first_line.partition(",")
        head_tokens, tail_tokens = clean(head), strip_credentials(clean(tail))
        # "Last, First" or "Last, First M.": a one-word surname, a surname that opens
        # with a particle, or two words before the comma and one after
        surname_shaped = (len(head_tokens) == 1
                          or (1 < len(head_tokens) <= 3 and head_tokens[0].lower() in NAME_PARTICLES)
                          or (len(head_tokens) == 2 and len(tail_tokens) == 1))
        if (surname_shaped and 1 <= len(tail_tokens) <= 2
                and all(_is_name_token(t) or t.lower() in NAME_PARTICLES for t in head_tokens)
                and all(_is_name_token(t) for t in tail_tokens)
                and not any(t.lower() in NAME_STOPWORDS for t in head_tokens + tail_tokens)):
            out.append((tail_tokens[0], " ".join(head_tokens)))
        # "First Last, Title"
        name = _split_name(head_tokens)
        if name:
            out.append(name)
        if not tail_tokens:                      # "Jane Doe, CFP": the tail was all credentials
            return out[-1:] if name else out
        return out
    name = _split_name(clean(first_line))
    return [name] if name else []


def name_from_plain_text(text):
    """The most likely reading of a cell as a name, or None."""
    names = names_from_plain_text(text)
    return names[-1] if names else None


# ---------------------------------------------------------------------------
# Row-level candidate extraction
# ---------------------------------------------------------------------------

def detect_contact_columns(header):
    indices = [i for i, h in enumerate(header) if h and any(kw in h.lower() for kw in CONTACT_HEADER_KEYWORDS)]
    if indices:
        return indices
    return [i for i, h in enumerate(header) if h]  # fallback: every named column


def extract_row_candidates(header, row_values, contact_cols):
    emails = []
    candidates = []
    seen_names = set()
    for i in contact_cols:
        if i >= len(row_values) or row_values[i] is None:
            continue
        text = str(row_values[i])
        col_header = header[i] if i < len(header) and header[i] else f"column {i + 1}"

        for addr in extract_emails(text):
            emails.append(EmailHit(addr, col_header))
            name = name_from_email(addr)
            if name and name not in seen_names:
                seen_names.add(name)
                candidates.append(Candidate(name[0], name[1], "email_name", col_header, addr))

        for handle in extract_handles(text):
            name = name_from_handle(handle)
            if name and name not in seen_names:
                seen_names.add(name)
                candidates.append(Candidate(name[0], name[1], "handle", col_header, "@" + handle))

        for name in names_from_plain_text(text):
            if name not in seen_names:
                seen_names.add(name)
                candidates.append(Candidate(name[0], name[1], "plain_name", col_header, text.split("\n")[0].strip()))

    return emails, candidates


def find_header_row(values_rows, max_scan=15):
    """Header row = the one with the most non-empty cells among the first
    max_scan rows (banner/title rows above it typically populate only column A)."""
    scan = values_rows[:max_scan]
    counts = [sum(1 for v in row if v not in (None, "")) for row in scan]
    if not counts:
        return 0
    return max(range(len(counts)), key=lambda i: counts[i])


# ---------------------------------------------------------------------------
# CRM loading
# ---------------------------------------------------------------------------

def _find_column(fieldnames, predicate):
    for c in fieldnames:
        if predicate(c.strip().lower()):
            return c
    return None


# A bare "first"/"last" substring test is not enough to identify a name column.
# A real Salesforce contact export carries "First Gift Date" and "Last Gift
# Date", which used to bind silently as the name columns — the run then compared
# person names against date strings and reported every row Unmatched, with
# nothing to indicate the result was meaningless.
NAME_COLUMN_REJECT_TOKENS = frozenset({
    "date", "amount", "currency", "gift", "donation", "total", "sum", "count",
    "avg", "average", "year", "month", "day", "time", "stamp", "qty",
    "quantity", "rank", "score", "tier", "status", "flag", "type", "source",
    "channel", "campaign", "modified", "created", "login", "activity",
})

# whole-header forms that are unambiguously a name column
_FIRST_NAME_COMPACT = frozenset({"firstname", "fname", "givenname", "forename"})
_LAST_NAME_COMPACT = frozenset({"lastname", "lname", "surname", "familyname"})

_NAME_KIND_TOKENS = {
    "first": ({"first", "given", "fore"}, _FIRST_NAME_COMPACT),
    "last": ({"last", "family", "sur"}, _LAST_NAME_COMPACT),
}


def _header_tokens(header):
    return re.sub(r"[^a-z0-9]+", " ", (header or "").lower()).split()


def is_name_column(header, kind):
    """True if `header` names a person's `kind` ("first"/"last") name.

    Requires the header to read as a name — either a known compact form
    ("FirstName", "Surname") or a qualifier token paired with "name" — and
    rejects anything carrying a measure/date token.
    """
    tokens = _header_tokens(header)
    if not tokens:
        return False
    if NAME_COLUMN_REJECT_TOKENS.intersection(tokens):
        return False
    qualifiers, compact_forms = _NAME_KIND_TOKENS[kind]
    if "".join(tokens) in compact_forms:
        return True
    return bool(qualifiers.intersection(tokens)) and "name" in tokens


def _duplicate_headers(fieldnames):
    seen, dupes = set(), []
    for h in fieldnames:
        key = (h or "").strip().lower()
        if key in seen and key not in {d.lower() for d in dupes}:
            dupes.append((h or "").strip())
        seen.add(key)
    return dupes


def _name_column_error(fieldnames, first_col, last_col):
    """Explain precisely why detection failed, so a bad CRM file is obvious."""
    missing = [k for k, v in (("First Name", first_col), ("Last Name", last_col)) if not v]
    near = [h for h in fieldnames
            if any(q in _header_tokens(h)
                   for kind in ("first", "last") for q in _NAME_KIND_TOKENS[kind][0])]
    msg = ["CRM file has no identifiable %s column." % " / ".join(missing)]
    if near:
        msg.append("Rejected as not name-like: %s." % ", ".join(repr(h) for h in near))
    msg.append("Headers seen: %s" % ", ".join(repr(h) for h in fieldnames[:20])
               + (" …" if len(fieldnames) > 20 else ""))
    msg.append("Expected something like 'First Name' / 'Last Name'.")
    return ValueError(" ".join(msg))


def load_crm(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []

        dupes = _duplicate_headers(fieldnames)
        if dupes:
            # csv.DictReader keeps only the last column of a repeated name, so
            # the earlier ones are silently unreadable.
            print("warning: CRM file has duplicate header(s): %s — only the "
                  "last column of each is readable."
                  % ", ".join(repr(d) for d in dupes), file=sys.stderr)

        id_col = (
            _find_column(fieldnames, lambda h: "contact" in h and "id" in h)
            or _find_column(fieldnames, lambda h: h == "id" or h.endswith(" id"))
        )
        first_col = (
            _find_column(fieldnames, lambda h: h == "first name")
            or _find_column(fieldnames, lambda h: is_name_column(h, "first"))
        )
        last_col = (
            _find_column(fieldnames, lambda h: h == "last name")
            or _find_column(fieldnames, lambda h: is_name_column(h, "last"))
        )
        email_cols = [c for c in fieldnames if "email" in c.lower()]
        if not first_col or not last_col:
            raise _name_column_error(fieldnames, first_col, last_col)

        rows = []
        for i, row in enumerate(reader):
            emails = {row[c].strip().lower() for c in email_cols if row.get(c) and row[c].strip()}
            rows.append(CrmContact(
                idx=i,
                id=(row.get(id_col, "") if id_col else "") or "",
                first=(row.get(first_col) or "").strip(),
                last=(row.get(last_col) or "").strip(),
                emails=emails,
            ))
    return rows


def build_crm_indexes(crm_rows):
    email_index = {}
    exact_index = {}
    for row in crm_rows:
        for e in row.emails:
            email_index.setdefault(e, []).append(row.idx)
        key = (canonical_first_name(row.first), canonical_last_name(row.last))
        if key[0] and key[1]:
            exact_index.setdefault(key, []).append(row.idx)
    return email_index, exact_index


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

def edit_distance(a, b, limit=3):
    """Edits to turn a into b, counting a swap of neighbouring letters as one.
    Stops counting past `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if prev2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


def typo_allowance(name):
    """How many slips a name of this length may contain and still be the same name."""
    return 1 if len(name) <= 5 else 2


def fuzzy_score(cand_first, cand_last, crm_first, crm_last):
    """0-100, or None when the names are too far apart to be one person.

    A fuzzy match is a typing slip, not a resemblance. The last names must be
    within one or two edits ('Lopez' / 'Loez'), which rules out a different
    surname that merely shares letters ('Wilson' / 'Wilkinson'). The first
    names must then be the same name, a known nickname, or one slip apart.
    """
    cl, rl = canonical_last_name(cand_last), canonical_last_name(crm_last)
    if not cl or not rl or edit_distance(cl, rl) > typo_allowance(min(cl, rl, key=len)):
        return None
    last_ratio = difflib.SequenceMatcher(None, cl, rl).ratio()
    cf, cf_crm = canonical_first_name(cand_first), canonical_first_name(crm_first)
    if cf == cf_crm:
        first_ratio = 1.0
    elif cl == rl and min(len(cf), len(cf_crm)) >= 4 and edit_distance(cf, cf_crm) <= 1:
        first_ratio = difflib.SequenceMatcher(None, cf, cf_crm).ratio()
    else:
        return None
    return (0.6 * last_ratio + 0.4 * first_ratio) * 100


_LAST_NAME_POOLS = {}


def _fuzzy_pool(cand, crm_rows, exact_index):
    """CRM rows whose last name is within typing distance of the candidate's.

    Distinct last names are compared once each, so the fuzzy step costs one pass
    over the surnames in the CRM, not one pass over every contact.
    """
    pools = _LAST_NAME_POOLS.get(id(crm_rows))
    if pools is None:
        pools = {}
        for row in crm_rows:
            pools.setdefault(canonical_last_name(row.last), []).append(row)
        _LAST_NAME_POOLS.clear()
        _LAST_NAME_POOLS[id(crm_rows)] = pools
    cl = canonical_last_name(cand.last)
    out = []
    for last, rows in pools.items():
        if last and cl and abs(len(last) - len(cl)) <= 2 \
                and edit_distance(cl, last) <= typo_allowance(min(cl, last, key=len)):
            out.extend(rows)
    return out


def match_row(emails, candidates, crm_rows, email_index, exact_index, threshold=88.0):
    # Tier 1: email exact match (any email found in the row vs. any CRM email column)
    email_rows, source_hit = set(), None
    for hit in emails:
        key = hit.email.lower()
        if key in email_index:
            email_rows.update(email_index[key])
            source_hit = source_hit or hit
    if email_rows:
        return MatchResult(
            status="Ambiguous" if len(email_rows) > 1 else "Matched",
            method="email", score=100, crm_indexes=sorted(email_rows),
            extracted_name=source_hit.email,
            extraction_source=f"{source_hit.source_header} (email)",
        )

    # Tier 2: exact normalized first+last match
    exact_rows, source_cand = set(), None
    for c in candidates:
        key = (canonical_first_name(c.first), canonical_last_name(c.last))
        if key in exact_index:
            exact_rows.update(exact_index[key])
            source_cand = source_cand or c
    if exact_rows:
        return MatchResult(
            status="Ambiguous" if len(exact_rows) > 1 else "Matched",
            method="exact_name", score=100, crm_indexes=sorted(exact_rows),
            extracted_name=f"{source_cand.first} {source_cand.last}",
            extraction_source=f"{source_cand.source_header} ({source_cand.method})",
        )

    # Tier 3: fuzzy match
    best_score, best_rows, best_cand = 0, set(), None
    for c in candidates:
        for row in _fuzzy_pool(c, crm_rows, exact_index):
            score = fuzzy_score(c.first, c.last, row.first, row.last)
            if score is None or score < threshold:
                continue
            if score > best_score:
                best_score, best_rows, best_cand = score, {row.idx}, c
            elif score == best_score:
                best_rows.add(row.idx)
    if best_rows:
        return MatchResult(
            status="Ambiguous" if len(best_rows) > 1 else "Matched",
            method="fuzzy", score=round(best_score, 1), crm_indexes=sorted(best_rows),
            extracted_name=f"{best_cand.first} {best_cand.last}",
            extraction_source=f"{best_cand.source_header} ({best_cand.method})",
        )

    # Unmatched — still surface the best candidate found, if any, for transparency
    fallback = candidates[0] if candidates else None
    return MatchResult(
        status="Unmatched", method="", score=None, crm_indexes=[],
        extracted_name=f"{fallback.first} {fallback.last}" if fallback else "",
        extraction_source=f"{fallback.source_header} ({fallback.method})" if fallback else "",
    )


# ---------------------------------------------------------------------------
# Workbook annotation
# ---------------------------------------------------------------------------

def _format_match_fields(result, crm_rows):
    if not result.crm_indexes:
        return "", "", "", ""
    rows = [crm_rows[i] for i in result.crm_indexes]
    first = " | ".join(r.first for r in rows)
    last = " | ".join(r.last for r in rows)
    email = " | ".join((sorted(r.emails)[0] if r.emails else "") for r in rows)
    contact_id = " | ".join(r.id for r in rows)
    return first, last, email, contact_id


def annotate_workbook(source_path, crm_rows, email_index, exact_index, threshold, sheet_names=None):
    wb_values = openpyxl.load_workbook(source_path, data_only=True)
    wb_out = openpyxl.load_workbook(source_path)

    stats = {"matched": 0, "ambiguous": 0, "unmatched": 0, "rows_scanned": 0}
    status_key = {"Matched": "matched", "Ambiguous": "ambiguous", "Unmatched": "unmatched"}

    for sheet_name in (sheet_names or wb_values.sheetnames):
        if sheet_name not in wb_values.sheetnames:
            continue
        ws_values = wb_values[sheet_name]
        ws_out = wb_out[sheet_name]

        values_rows = [[c.value for c in row] for row in ws_values.iter_rows()]
        if not values_rows:
            continue
        header_idx = find_header_row(values_rows)
        header = [str(v) if v is not None else "" for v in values_rows[header_idx]]
        contact_cols = detect_contact_columns(header)

        base_col = ws_out.max_column + 1
        for j, col_name in enumerate(OUTPUT_COLUMNS):
            ws_out.cell(row=header_idx + 1, column=base_col + j, value=col_name)

        for r in range(header_idx + 1, len(values_rows)):
            row_values = values_rows[r]
            if not any(v not in (None, "") for v in row_values):
                continue
            stats["rows_scanned"] += 1

            emails, candidates = extract_row_candidates(header, row_values, contact_cols)
            result = match_row(emails, candidates, crm_rows, email_index, exact_index, threshold)
            stats[status_key[result.status]] += 1
            if result.method == "fuzzy" and result.status == "Matched":
                stats["fuzzy"] = stats.get("fuzzy", 0) + 1

            first, last, email, contact_id = _format_match_fields(result, crm_rows)
            out_values = [
                result.extracted_name, result.extraction_source, result.status, result.method,
                "" if result.score is None else result.score,
                first, last, email, contact_id,
            ]
            for j, v in enumerate(out_values):
                ws_out.cell(row=r + 1, column=base_col + j, value=v)

    return wb_out, stats


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    p = argparse.ArgumentParser(
        description="Extract candidate contact names from a tracker workbook and match them against a CRM export."
    )
    p.add_argument("source", help="source .xlsx tracker to scan")
    p.add_argument("crm", help="CRM export .csv with First Name / Last Name / email column(s)")
    p.add_argument("-o", "--output", help="output .xlsx path (default SOURCE_matched.xlsx)")
    p.add_argument("--sheet", action="append", help="limit to this sheet (repeatable); default all sheets")
    p.add_argument("--threshold", type=float, default=88.0, help="fuzzy match score threshold, 0-100 (default 88)")
    a = p.parse_args(argv)

    out_path = a.output or (os.path.splitext(a.source)[0] + "_matched.xlsx")
    if os.path.abspath(out_path) == os.path.abspath(a.source):
        print("ERROR: output path must differ from the source (never overwrite it).", file=sys.stderr)
        return 2

    try:
        crm_rows = load_crm(a.crm)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    email_index, exact_index = build_crm_indexes(crm_rows)

    wb_out, stats = annotate_workbook(a.source, crm_rows, email_index, exact_index, a.threshold, sheet_names=a.sheet)
    wb_out.save(out_path)

    print(
        f"Scanned {stats['rows_scanned']} rows: "
        f"{stats['matched']} matched, {stats['ambiguous']} ambiguous, {stats['unmatched']} unmatched."
    )
    if stats.get("fuzzy"):
        print(f"{stats['fuzzy']} of the matches are fuzzy (a near-miss spelling). Check those by eye; "
              f"they are marked 'fuzzy' in the CM: Match Method column.")
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
