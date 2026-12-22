#!/usr/bin/env python3
"""
check_profile.py - check a prospect research profile before it becomes a document.

A profile is a JSON file (see references/profile-format.md). This script enforces
the rules that make a profile safe to act on:

  * the subject's identity is pinned down, with at least two identifiers
  * every claim cites at least one source, and every source can be found again
  * figures are attributed as estimates, not stated as fact
  * nothing is confirmed on the strength of an aggregator site alone
  * details that do not belong in a profile are absent: street addresses, dates
    of birth, contact details, and information about children

It also warns about content that needs a person's judgment: health, politics,
religion and similar subjects, thin sourcing, and stale research.

Usage:
  check_profile.py profile.json            # exit 0 clean, 1 on errors
  check_profile.py profile.json --strict   # warnings also fail

Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

SECTIONS = {
    "biography": "Biography",
    "career_and_leadership": "Career and leadership roles",
    "capacity": "Capacity",
    "philanthropy": "Philanthropy",
    "cause_connections": "Connections to our cause",
    "education": "Education",
    "family": "Family",
    "interests": "Interests",
    "recognition": "Recognition",
    "media": "Media",
    "relationship_paths": "Paths to an introduction",
}
REQUIRED_SECTIONS = ("biography", "capacity", "philanthropy", "cause_connections")
CONFIDENCE = ("confirmed", "reported", "estimated")
SOURCE_TYPES = ("filing", "news", "trade", "organization", "social", "aggregator", "internal")
NOT_FOUND = re.compile(r"^no (public )?(information|connections?|record)s? (was |were )?(found|identified)\.?$", re.I)
STALE_DAYS = 365

# --- content that must not appear -------------------------------------------
STREET = re.compile(
    r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?(?:[A-Z][\w'.]*\s+){1,3}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct|Place|Pl|Way|Terrace|Circle)\b\.?")
MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
BIRTH_DATE = re.compile(
    rf"\b(?:born|birth\s*date|date\s+of\s+birth|dob|birthday)\b[^.]{{0,40}}?"
    rf"(?:{MONTHS}\.?\s+\d{{1,2}}(?:,?\s+\d{{4}})?|\d{{1,2}}\s+{MONTHS}|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{2,4}}|\d{{4}}-\d{{2}}-\d{{2}})", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\w.\-])(?:\+?1[\s.\-]?)?\(?[2-9]\d{2}\)?[\s.\-]\d{3}[\s.\-]\d{4}(?![\w\-])")
ID_NUMBER = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CHILD = re.compile(
    r"\b(?:(?:son|daughter|child|kid|grandchild|grandson|granddaughter)s?\b[^.]{0,40}?\b(?:age[ds]?\s+\d{1,2}|\d{1,2}[- ]years?[- ]old)"
    r"|(?:age[ds]?\s+(?:[0-9]|1[0-7])\b)|(?:[0-9]|1[0-7])[- ]years?[- ]old"
    r"|minor\s+child(?:ren)?|attends?\s+[^.]{0,40}(?:elementary|middle|high)\s+school|(?:pre)?school(?:er)?s?\b[^.]{0,20}\bchild)", re.I)

# --- content that needs judgment ---------------------------------------------
SENSITIVE = {
    "health": re.compile(r"\b(diagnos\w+|cancer|illness|disease|rehab\w*|addiction|mental health|therapy|surgery|disabilit\w+|terminal|dementia)\b", re.I),
    "politics": re.compile(r"\b(republican|democrat(?:ic)?|gop|political (?:donation|contribution|giving)s?|campaign contribution|super pac|fec filing|voter registration|registered (?:to vote|voter))\b", re.I),
    "religion": re.compile(r"\b(devout|religious affiliation|church member|congregant|parishioner|synagogue member|mosque)\b", re.I),
    "personal life": re.compile(r"\b(divorce\w*|affair|custody|sexual orientation|immigration status|arrest\w*|convict\w+|lawsuit|bankruptc\w+|dui)\b", re.I),
}
MONEY = re.compile(r"(?:[$€£]\s?\d|\b\d[\d,.]*\s?(?:million|billion|bn|mm)\b)", re.I)
ATTRIBUTED = re.compile(r"\b(estimat\w+|according to|report\w+|approximately|about|around|roughly|valued at|listed|disclos\w+|filing|form 4|proxy|990|per )\b", re.I)


def claims_of(profile):
    """Yield (section, index, claim) for every claim in the profile."""
    for key in SECTIONS:
        for i, claim in enumerate(profile.get("sections", {}).get(key) or []):
            yield key, i, claim


def check(profile: dict, today: date | None = None):
    """Return (errors, warnings), each a list of strings."""
    today = today or date.today()
    errors, warnings = [], []

    # ---- subject and identity ----
    subject = profile.get("subject") or {}
    name = (subject.get("full_name") or "").strip()
    if not name:
        errors.append("subject.full_name is missing.")
    identifiers = [i for i in subject.get("identifiers") or [] if str(i).strip()]
    if len(identifiers) < 2:
        errors.append("subject.identifiers needs at least two facts that pin down which person this is "
                      "(employer and role, city, a board seat). A name alone matches many people.")
    confidence = subject.get("identity_confidence")
    if confidence not in ("high", "medium", "low"):
        errors.append("subject.identity_confidence must be high, medium or low.")
    elif confidence == "low":
        errors.append("subject.identity_confidence is low. Do not produce a profile until you are sure the "
                      "sources describe one person, and the right one. Ask the requester for another identifier.")
    elif confidence == "medium" and not (subject.get("identity_notes") or "").strip():
        errors.append("subject.identity_confidence is medium: say in subject.identity_notes which sources you "
                      "are less sure belong to this person.")
    if not (profile.get("purpose") or "").strip():
        errors.append("purpose is missing. State the fundraising purpose the profile was requested for.")

    # ---- sources ----
    sources, used = {}, set()
    for s in profile.get("sources") or []:
        sid = s.get("id")
        if sid in sources:
            errors.append(f"Source id {sid!r} is used twice.")
        sources[sid] = s
        label = f"Source {sid!r}"
        if s.get("type") not in SOURCE_TYPES:
            errors.append(f"{label}: type must be one of {', '.join(SOURCE_TYPES)}.")
        if not (s.get("title") or "").strip():
            errors.append(f"{label}: title is missing.")
        if s.get("type") == "internal":
            if not (s.get("description") or "").strip():
                errors.append(f"{label}: an internal source needs a description (which system or person).")
        elif not re.match(r"https?://\S+\.\S+", s.get("url") or ""):
            errors.append(f"{label}: url is missing or is not a web address.")
        try:
            seen = date.fromisoformat(s.get("accessed") or "")
            if seen > today:
                errors.append(f"{label}: accessed date {seen} is in the future.")
            elif (today - seen).days > STALE_DAYS:
                warnings.append(f"{label}: last checked {seen}, more than a year ago. Check it again.")
        except ValueError:
            errors.append(f"{label}: accessed must be a date, YYYY-MM-DD.")

    # ---- sections and claims ----
    sections = profile.get("sections") or {}
    for key in sections:
        if key not in SECTIONS:
            errors.append(f"Unknown section {key!r}. Sections are: {', '.join(SECTIONS)}.")
    for key in REQUIRED_SECTIONS:
        if not sections.get(key):
            errors.append(f"Section {key!r} is empty. If nothing was found, add a claim that says "
                          f"\"No public information found.\"")

    for key, i, claim in claims_of(profile):
        where = f"{SECTIONS[key]}, item {i + 1}"
        text = (claim.get("text") or "").strip()
        if not text:
            errors.append(f"{where}: text is missing.")
            continue
        cited = claim.get("sources") or []
        if NOT_FOUND.match(text):
            continue
        if not cited:
            errors.append(f"{where}: no source. Every claim needs one, or it comes out. \"{text[:70]}\"")
        missing = [c for c in cited if c not in sources]
        if missing:
            errors.append(f"{where}: cites source id(s) {missing} that are not in the source list.")
        used.update(c for c in cited if c in sources)
        conf = claim.get("confidence")
        if conf not in CONFIDENCE:
            errors.append(f"{where}: confidence must be one of {', '.join(CONFIDENCE)}.")
        types = {sources[c].get("type") for c in cited if c in sources}
        if conf == "confirmed" and types and types <= {"aggregator", "social"}:
            errors.append(f"{where}: marked confirmed, but its only sources are aggregator or social media "
                          f"pages. Mark it reported or estimated, or find a primary source.")
        if key == "relationship_paths" and types and "internal" not in types and conf == "confirmed":
            warnings.append(f"{where}: a relationship is marked confirmed from public sources alone. "
                            f"Check it with the person named before relying on it.")
        if MONEY.search(text):
            if conf == "confirmed" and "filing" not in types:
                errors.append(f"{where}: a money figure is marked confirmed without a filing as its source. "
                              f"Mark it estimated or reported.")
            elif conf != "confirmed" and not ATTRIBUTED.search(text):
                errors.append(f"{where}: a money figure is stated flatly. Attribute it in the sentence "
                              f"(\"X estimates...\", \"according to...\"). \"{text[:70]}\"")
        # must not appear
        for pattern, what in ((STREET, "a street address"), (BIRTH_DATE, "a date of birth"),
                              (EMAIL, "an email address"), (PHONE, "a phone number"),
                              (ID_NUMBER, "an identity number"), (CHILD, "a detail about a child")):
            m = pattern.search(text)
            if m:
                errors.append(f"{where}: contains {what} (\"{m.group(0).strip()}\"). Remove it. "
                              f"A profile describes property by city and never describes children.")
        for topic, pattern in SENSITIVE.items():
            m = pattern.search(text)
            if m:
                warnings.append(f"{where}: touches on {topic} (\"{m.group(0)}\"). Keep it only if the subject "
                                f"has made it public themselves and it bears on their giving.")

    # ---- sourcing as a whole ----
    unused = [sid for sid in sources if sid not in used]
    if unused:
        warnings.append(f"Source id(s) {unused} are listed but never cited.")
    publishers = {(sources[s].get("publisher") or sources[s].get("url") or "").lower() for s in used}
    if used and len(publishers) < 3:
        warnings.append(f"The profile rests on {len(publishers)} publisher(s). Look for independent confirmation.")
    primary = {s for s in used if sources[s].get("type") in ("filing", "news", "trade", "organization")}
    if used and not primary:
        errors.append("No claim rests on a filing, news, trade or organization source. A profile cannot be "
                      "built from aggregator and social pages alone.")
    try:
        prepared = date.fromisoformat(profile.get("prepared_on") or "")
        if prepared > today:
            errors.append("prepared_on is in the future.")
    except ValueError:
        errors.append("prepared_on must be a date, YYYY-MM-DD.")
    return errors, warnings


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Check a prospect research profile.")
    p.add_argument("profile")
    p.add_argument("--strict", action="store_true", help="treat warnings as errors")
    a = p.parse_args(argv)
    try:
        profile = json.loads(Path(a.profile).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read {a.profile}: {e}", file=sys.stderr)
        return 2
    errors, warnings = check(profile)
    for e in errors:
        print(f"ERROR    {e}")
    for w in warnings:
        print(f"WARNING  {w}")
    n_claims = sum(1 for _ in claims_of(profile))
    print(f"{n_claims} claims, {len(profile.get('sources') or [])} sources: "
          f"{len(errors)} error(s), {len(warnings)} warning(s).")
    if errors or (a.strict and warnings):
        print("RESULT: FAIL - fix the profile before generating a document.")
        return 1
    print("RESULT: PASS" + (" - read the warnings and decide each one." if warnings else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
