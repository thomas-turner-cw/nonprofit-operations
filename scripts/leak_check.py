#!/usr/bin/env python3
"""Fail if the repo holds data files or values that look like real personal data.

Checks every tracked file (or every file under the root when git is unavailable):

  data-file   CSV, Excel, parquet or .env files
  email       an address outside the reserved example domains
  sf-id       a 15- or 18-character Salesforce record id
  phone       a North American phone number outside the fictional 555-01xx range
  term        any word or phrase listed in the LEAK_TERMS environment variable
              (comma-separated), for names that must never appear, such as an
              organization or internal project name

A line that must keep a flagged value can end with `leak-check: allow`. The
authorship credit in ATTRIBUTION is always allowed, so the authors can be named
while their names stay blocked everywhere else.

Usage:
  python3 scripts/leak_check.py [ROOT]
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

DATA_SUFFIXES = {".csv", ".xlsx", ".xls", ".parquet", ".env"}
TEXT_SUFFIXES = {".py", ".md", ".json", ".html", ".js", ".txt", ".yml", ".yaml", ".sh", ".toml", ""}
ALLOWED_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "example.invalid"}

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
# Common key prefixes: Account, Contact, User, Opportunity, Lead, Campaign, RecordType.
SF_ID = re.compile(r"(?<![A-Za-z0-9])(?:001|003|005|006|00Q|701|012)[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?(?![A-Za-z0-9])")
PHONE = re.compile(r"(?<![\w.-])\(?([2-9]\d{2})\)?[-. ](\d{3})[-. ](\d{4})(?![\w-])")
ALLOW_MARK = "leak-check: allow"
ATTRIBUTION = "Thomas T. Turner II and charity: water"


def tracked_files(root: Path) -> list[Path]:
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others",
                              "--exclude-standard"], capture_output=True, check=True).stdout
        return [root / p for p in out.decode().split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        return [p for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]


def check_line(line: str, terms: list[str]) -> list[tuple[str, str]]:
    found = []
    for m in EMAIL.finditer(line):
        if m.group(1).lower() not in ALLOWED_EMAIL_DOMAINS:
            found.append(("email", m.group(0)))
    for m in SF_ID.finditer(line):
        value = m.group(0)
        # A real id mixes digits and letters after the prefix; skip plain words and numbers.
        if re.search(r"\d", value[3:]) and re.search(r"[A-Za-z]", value[3:]):
            found.append(("sf-id", value))
    for m in PHONE.finditer(line):
        if not (m.group(2) == "555" and m.group(3).startswith("01")):
            found.append(("phone", m.group(0)))
    low = line.lower().replace(ATTRIBUTION.lower(), "")
    for term in terms:
        if term in low:
            found.append(("term", term))
    return found


def scan(root: Path, terms: list[str]) -> list[str]:
    problems = []
    for path in sorted(tracked_files(root)):
        rel = path.relative_to(root)
        if not path.is_file():
            continue
        if path.suffix.lower() in DATA_SUFFIXES or path.name == ".env":
            problems.append(f"{rel}: data-file")
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if ALLOW_MARK in line:
                continue
            for kind, value in check_line(line, terms):
                problems.append(f"{rel}:{number}: {kind}: {value}")
    return problems


def main(argv: list[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else Path(__file__).resolve().parents[1]
    terms = [t.strip().lower() for t in os.environ.get("LEAK_TERMS", "").split(",") if t.strip()]
    problems = scan(root, terms)
    for problem in problems:
        print(problem)
    if problems:
        print(f"\nleak check FAILED: {len(problems)} finding(s)")
        return 1
    print(f"leak check passed ({len(terms)} custom term(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
