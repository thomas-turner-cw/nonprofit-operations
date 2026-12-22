#!/usr/bin/env python3
"""
local-scrub - pseudonymize donor PII in a CSV using a stable, reversible ledger.

What it does
  * Structured columns (names, emails, phones, streets, ids) are replaced with
    invented values. The same real value always gets the same fake value, across
    runs and across files, so scrubbed files still join, dedupe and count.
  * Names are replaced word by word. "Haddad" becomes the same invented word in
    Last Name, in "Haddad Household" and in "Karen Haddad", so relationships
    between columns survive.
  * ZIP codes keep their first three digits and dates of birth keep their year.
    Both are one-way.
  * Free-text columns (--text-cols) lose email addresses, phone numbers and any
    run of two or more name words that also appear in the file's name columns.
    --text-single-names and --llm go further; see SKILL.md for what each catches.
  * --verify proves the result: it reads the original and the scrubbed file and
    reports every real value that survived.

The ledger holds the real-to-fake mapping, so it holds the real PII. It is written
outside any repo (~/.claude/local-scrub/) with mode 600.

Usage:
  scrub.py IN.csv --plan                          # classify and scan, write nothing
  scrub.py IN.csv -o OUT.csv
  scrub.py IN.csv -o OUT.csv --text-cols "Tribute Message"
  scrub.py IN.csv --verify OUT.csv                # check OUT against IN
  scrub.py OUT.csv -o BACK.csv --restore

Standard library only. The optional --llm pass needs a local Ollama server.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

csv.field_size_limit(10 ** 9)

LEDGER_DIR = Path.home() / ".claude" / "local-scrub"
LEDGER_VERSION = 2
OLLAMA = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

# --- column classification -------------------------------------------------
# Order matters: first match wins.
# "Owner" and "Assignment" are traps: wealth-screening files use "Plane Owner"/
# "Boat Owner"/"Multi-property Owner" as wealth-indicator BOOLEANS, and
# "Assignment Status" is a status string. Only record-ownership and
# staff-assignment columns are names, so these patterns are anchored.
RULES = [
    ("email",  r"e-?mail"),
    ("street", r"\b(street|address\s*line|addr\s*[12]|address\s*[12]?)$|\bstreet\b"),
    ("zip",    r"\b(zip|postal|postcode)\b"),
    ("phone",  r"\b(phone|mobile|tel|fax|cell)\b"),
    ("dob",    r"\b(birth\s*date|birthdate|date\s*of\s*birth|dob|birthday)\b"),
    ("person", r"(?:^|\b)(?:first|last|middle|full|given|family|maiden|preferred|informal|formal"
               r"|contact|donor|account|household|spouse|partner|company|organi[sz]ation"
               r"|employer)\s*name\b"
               r"|^(?:name|surname|nickname|salutation|greeting|addressee|spouse|partner"
               r"|employer|primary\s+contact|secondary\s+contact|assistant)$"
               r"|\b(?:account|record|opportunity|lead|case|gift|portfolio)\s+owner\b"
               r"|^owner$"
               r"|^(?:primary|secondary)\s+assignment$"
               r"|\b(?:relationship|gift|portfolio)\s+(?:manager|officer)$"
               r"|\bmanager$|\bsolicitor$"),
    ("id",     r"(?:^|\b)id$|\bid\b|\bidentifier\b"),
]
# Geography kept for analysis (a documented residual risk).
KEEP = re.compile(r"\b(state|province|country|city|county|region)\b", re.I)
IRREVERSIBLE = {"zip", "dob"}

# Words kept as written inside a name, so "Haddad Household" stays a household.
KEEP_WORDS = set(
    "household family foundation fund trust estate charitable the and of for mr mrs ms miss "
    "mx dr prof rev hon jr sr ii iii iv inc llc ltd corp co company corporation association "
    "society church school university college group partners anonymous memorial giving donor "
    "advised daf unknown none na "
    # name particles: keeping them keeps the shape of the name
    "st van von de la del della di da le du bin ibn al el".split())

# Words that mark a text span as a campaign, not a person, and are never treated
# as a name inside free text.
CAMPAIGN_WORDS = set(
    "campaign run drive charity birthday wish impact generation team class chapter "
    "project fund gift honor honour memory love hope thanks thank happy annual challenge "
    "marathon ride walk day week month year spring summer fall autumn winter christmas "
    "birthdays wedding holiday holidays family clean forever hearts amazing loving".split())

# First names that are also ordinary words. --text-single-names leaves these alone,
# because replacing them damages far more text than it protects.
COMMON_WORD_NAMES = set(
    "will bill mark rob art grant chase chance may june april august rose grace hope faith "
    "joy dawn eve ivy lily daisy violet pearl ruby amber crystal summer autumn sky skye "
    "christian angel bishop dean earl duke king prince major sunny happy merry love honor "
    "jordan austin dallas paris london georgia virginia carolina chelsea brooklyn sydney "
    "frank ernest miles rich pat sue don gene guy jack jean dale glen lane lee long young "
    "van von de la le st san santa".split())

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w.\-])(?:\+?1[\s.\-]?)?\(?[2-9]\d{2}\)?[\s.\-]?\d{3}[\s.\-]\d{4}(?![\w\-])")
WORD_RE = re.compile(r"[^\W\d_]+(?:['\u2019\-][^\W\d_]{2,})*")

# --- invented names ----------------------------------------------------------
ONSETS = ("b c d f g h j k l m n p r s t v w z b d l m n r s t "
          "br ch dr gr pr st tr bl cl fl gl pl sl sh th").split()
VOWELS = "a e i o u a e i o u a e i o ai ea ia io ou".split()
CODAS = ["", "", "", "n", "r", "l", "s", "m", "n", "r", "nd", "rt", "ll", "th", "x", "ck"]
BLOCKED = re.compile(r"ass|fuc|fuk|shi|cun|dic|nig|fag|tit|cum|sex|rap|pis|coc|cok|slu|hor|dam|hel|pus|bal|suc|nut")


def invent_word(h: int) -> str:
    """A pronounceable invented word of 2 or 3 syllables, lowercase."""
    n = 3 if h % 10 >= 7 else 2
    h //= 10
    out = []
    for _ in range(n):
        out.append(ONSETS[h % len(ONSETS)])
        h //= len(ONSETS)
        out.append(VOWELS[h % len(VOWELS)])
        h //= len(VOWELS)
    out.append(CODAS[h % len(CODAS)])
    return "".join(out)


def classify(col: str) -> str:
    c = col.strip().lower()
    if KEEP.search(c):
        return "keep"
    for kind, pat in RULES:
        if re.search(pat, c, re.I):
            return kind
    return "keep"


def case_style(s: str) -> str:
    """'upper', 'lower', 'mixed', or 'none' when the string has no cased letters."""
    up, lo = s.upper(), s.lower()
    if up == lo:
        return "none"
    if s == up:
        return "upper"
    if s == lo:
        return "lower"
    return "mixed"


# --- stable pseudonym generation -------------------------------------------
class Ledger:
    """Real-to-fake mappings, one namespace per kind of value.

    Every namespace is a bijection: two distinct real values never share a fake.
    Without that, distinct donors collapse into one and both the restore and any
    downstream count are silently wrong.
    """

    SPACES = ("token", "email", "street", "id", "phone", "text")

    def __init__(self, path: Path):
        self.path = path
        d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if d and d.get("version") != LEDGER_VERSION:
            raise SystemExit(f"error: {path} is a version {d.get('version', 1)} ledger; "
                             f"this tool writes version {LEDGER_VERSION}. Use a new --ledger path.")
        self.key = (d.get("key") or secrets.token_hex(32)).encode()
        self.created = d.get("created") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.maps: dict[str, dict[str, str]] = {s: dict(d.get("maps", {}).get(s, {})) for s in self.SPACES}
        self.bases: dict[str, dict[str, str]] = {s: dict(d.get("bases", {}).get(s, {})) for s in self.SPACES}
        self.owners: dict[str, dict[str, str]] = {s: dict(d.get("owners", {}).get(s, {})) for s in self.SPACES}
        self.plans: dict[str, dict] = dict(d.get("plans", {}))
        # Words seen in first-name columns, kept so a later file with no name
        # columns (a gift export, say) can still have its text scrubbed.
        self.first_names: set[str] = set(d.get("first_names", []))
        # Reverse indexes are maintained incrementally. Rebuilding one per insert
        # is O(n^2) and stalls on large files.
        self.rev: dict[str, dict[str, str]] = {s: {v: k for k, v in self.maps[s].items()} for s in self.SPACES}
        self.used: dict[str, set[str]] = {s: set(self.bases[s].values()) for s in self.SPACES}
        # Real values, in the form fakes are compared against, so that no fake is
        # ever issued that equals a real value this ledger knows about.
        self.real: dict[str, set[str]] = {s: set() for s in self.SPACES}
        for space, kind in (("token", "person"), ("email", "email"), ("street", "street"),
                            ("id", "id"), ("phone", "phone")):
            for value in self.maps[space]:
                self.reserve(value, kind)
        self.fallbacks: Counter = Counter()

    # -- low level --
    def _digest(self, space: str, value: str, salt: int = 0) -> int:
        msg = f"{space}\x00{value}\x00{salt}".encode()
        return int.from_bytes(hmac.new(self.key, msg, hashlib.sha256).digest()[:16], "big")

    def _base(self, space: str, key: str, make) -> str:
        """The lowercase fake that stands for `key`, unique within the space."""
        base = self.bases[space].get(key)
        if base is not None:
            return base
        for salt in range(200):
            base = make(self._digest(space, key, salt))
            # Never hand back the value itself, a fake already in use, or a word
            # that is a real value somewhere in this ledger.
            if (base and base != key and base not in self.used[space]
                    and base.casefold() not in self.real[space] and not BLOCKED.search(base)):
                break
        else:  # pool exhausted; fall back to a unique tag
            base = f"{space}-{self._digest(space, key):032x}"
            self.fallbacks[space] += 1
        self.bases[space][key] = base
        self.used[space].add(base)
        return base

    @staticmethod
    def _phone_key(value: str) -> str:
        digits = re.sub(r"\D", "", value)
        return digits[-10:] if len(digits) == 11 and digits[0] == "1" else digits

    def reserve(self, value: str, kind: str) -> None:
        """Record a real value so that no fake will ever equal it.

        The command line reserves every value in the file before it issues the
        first fake. Without that, a fake issued for row 1 could equal the real
        value in row 500.
        """
        v = value.strip()
        if not v:
            return
        if kind == "person":
            self.real["token"].update(w.casefold() for w in re.findall(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*", v))
        elif kind == "phone":
            self.real["phone"].add(self._phone_key(v))
        elif kind in ("email", "street", "id"):
            self.real[kind].add(v.casefold())

    def _put(self, space: str, real: str, fake: str) -> str:
        self.maps[space][real] = fake
        self.rev[space][fake] = real
        return fake

    def _cased(self, space: str, value: str, make, title) -> str:
        """Map `value`, keeping upper / lower / mixed variants of one value linked.

        'SMITH', 'smith' and 'Smith' share one invented word in three cases, so a
        case-insensitive dedupe still finds them. A second mixed-case spelling of
        the same value ('McAllister' after 'Mcallister') gets its own word, which
        keeps the mapping reversible.
        """
        cached = self.maps[space].get(value)
        if cached is not None:
            return cached
        style = case_style(value)
        folded = value.casefold()
        if style == "upper":
            fake = self._base(space, folded, make).upper()
        elif style == "lower":
            fake = self._base(space, folded, make)
        else:
            owner = self.owners[space].setdefault(folded, value)
            key = folded if owner == value else "\x00" + value
            fake = title(self._base(space, key, make))
        return self._put(space, value, fake)

    # -- kinds --
    def token(self, word: str) -> str:
        """One name word. Parts of a hyphenated word are mapped separately."""
        if "-" in word:
            return "-".join(self.token(p) if p else p for p in word.split("-"))
        if len(word) < 2 or word.casefold().strip(".") in KEEP_WORDS or any(c.isdigit() for c in word):
            return word
        return self._cased("token", word, invent_word, str.capitalize)

    def person(self, value: str) -> str:
        """A person, household or organization name, replaced word by word."""
        out = []
        for piece in re.split(r"(\s+|[,;/&()\"]+)", value):
            if not piece or piece.isspace() or re.fullmatch(r"[,;/&()\"]+", piece):
                out.append(piece)
                continue
            m = re.fullmatch(r"(\W*)(.*?)(\W*)", piece, re.S)
            lead, core, tail = m.groups()
            out.append(lead + (self.token(core) if core else "") + tail)
        return "".join(out)

    def email(self, value: str) -> str:
        def make(h):
            return f"{invent_word(h)}.{invent_word(h >> 40)}@example.invalid"

        def title(base):
            local, _, domain = base.partition("@")
            return ".".join(p.capitalize() for p in local.split(".")) + "@" + domain
        return self._cased("email", value, make, title)

    def street(self, value: str) -> str:
        def make(h):
            return f"{100 + h % 9800} {invent_word(h >> 16)} st"
        return self._cased("street", value, make, str.title)

    def ident(self, value: str) -> str:
        cached = self.maps["id"].get(value)
        if cached is not None:
            return cached
        base = self._base("id", value, lambda h: f"ID-{h % 10 ** 12:012d}")
        return self._put("id", value, base)

    def phone(self, value: str) -> str:
        """Replace the digits and keep the punctuation.

        The same number written two ways gets the same fake digits. Fake numbers
        use the fictional 555-01xx range, then area codes that start with 0 or 1,
        which no real North American number has.
        """
        cached = self.maps["phone"].get(value)
        if cached is not None:
            return cached
        key = self._phone_key(value)
        if not key:
            return value

        def make(h):
            if len(key) != 10:
                return "0" + "".join(str((h >> (4 * i)) % 10) for i in range(len(key) - 1))
            if h % 4:                                   # three tries in four use 555-01xx
                return f"{200 + (h >> 8) % 800}55501{(h >> 24) % 100:02d}"
            return f"{(h >> 8) % 200:03d}" + "".join(str((h >> (32 + 4 * i)) % 10) for i in range(7))
        fake_digits = self._base("phone", key, make)
        if not fake_digits.isdigit():                   # fallback tag
            return self._put("phone", value, fake_digits)
        out, i = [], len(fake_digits) - 1
        for ch in reversed(value):                      # fill from the right
            if ch.isdigit() and i >= 0:
                out.append(fake_digits[i])
                i -= 1
            else:
                out.append(ch)
        return self._put("phone", value, "".join(reversed(out)))

    @staticmethod
    def zip3(value: str) -> str:
        """First three digits only. Not reversible, by design."""
        v = value.strip()
        if not v:
            return value
        if re.search(r"[A-Za-z]", v):                   # non-US: keep the outward part
            outward = v.split()[0] if " " in v else v[:3]
            return outward.upper() + " XXX"
        main = re.split(r"[-\s]", v, maxsplit=1)[0]
        digits = re.sub(r"\D", "", main)
        if not digits:
            return value
        if len(digits) in (8, 9):                       # ZIP+4 written without a hyphen
            digits = digits.zfill(9)[:5]
        # zfill: CSV export drops the leading zero on New England ZIPs, so a raw
        # "6831" would otherwise become "683XX" (Texas), not "068XX" (Connecticut).
        return digits.zfill(5)[:3] + "XX"

    @staticmethod
    def birth_year(value: str) -> str:
        m = re.search(r"(?<!\d)(19|20)\d{2}(?!\d)", value)
        return m.group(0) if m else ""

    def fake(self, value: str, kind: str) -> str:
        v = value.strip()
        if not v:
            return value
        if kind == "person":
            return self.person(v)
        if kind == "email":
            return self.email(v)
        if kind == "street":
            return self.street(v)
        if kind == "phone":
            return self.phone(v)
        if kind == "zip":
            return self.zip3(v)
        if kind == "dob":
            return self.birth_year(v)
        return self.ident(v)

    def unfake(self, value: str, kind: str) -> str:
        v = value.strip()
        if not v or kind in IRREVERSIBLE:
            return value
        if kind == "person":
            rev = self.rev["token"]
            return re.sub(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*", lambda m: rev.get(m.group(0), m.group(0)), v)
        space = {"email": "email", "street": "street", "phone": "phone", "text": "text"}.get(kind, "id")
        return self.rev[space].get(v, value)

    def record_text(self, original: str, scrubbed: str) -> None:
        if scrubbed == original:
            return
        self.maps["text"][original] = scrubbed
        # First writer wins. If two texts scrub to the same string the reverse is
        # ambiguous; keeping the first keeps restore deterministic.
        self.rev["text"].setdefault(scrubbed, original)

    @property
    def n_mappings(self) -> int:
        return sum(len(m) for m in self.maps.values())

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": LEDGER_VERSION, "key": self.key.decode(), "created": self.created,
                       "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "plans": self.plans, "first_names": sorted(self.first_names),
                       "maps": self.maps, "bases": self.bases,
                       "owners": self.owners}, f, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)


# --- free text ----------------------------------------------------------------
def name_words(value: str) -> list[str]:
    """The words of a name value that the ledger would replace."""
    return [w for w in WORD_RE.findall(value)
            if len(w) >= 2 and w.casefold() not in KEEP_WORDS]


PARTICLES = set("st van von de la del della di da le du bin ibn al el".split())
# Words that are capitalized in tribute text but are not anyone's name.
NOT_NAMES = set(
    "mom mum dad mother father grandma grandpa grandmother grandfather granny nana papa aunt "
    "uncle auntie sister brother son daughter wife husband our my your his her their all "
    "everyone everybody you god jesus lord christ teachers friends coach pastor "
    "mr mrs ms miss dr prof rev".split())
CUE_RE = re.compile(
    r"(?i)\b(?:in\s+(?:loving\s+|fond\s+)?(?:honou?r|memory|celebration|recognition|tribute|remembrance)\s+of"
    r"|on\s+behalf\s+of|dedicated\s+to|thank\s+you|thanks|happy\s+(?:\d+\w*\s+)?birthday"
    r"|congratulations|congrats|remembering|celebrating|honou?ring)\b[\s,:\-]*(?:to\s+)?")
OCCASION_RE = re.compile(r"['\u2019]s?\s+(?:\d+\w*\s+)?(?:birthday|wish|wedding|campaign|fundraiser|memorial"
                         r"|fund|gift|challenge|legacy|anniversary|graduation|retirement|bar|bat)\b", re.I)
JOINT_RE = re.compile(r"[ \t]+(?:wedding|anniversary|engagement|turns?|birthday|memorial)\b", re.I)
FAMILY_AFTER_RE = re.compile(r"[ \t]+(?:family|household|foundation|trust|estate)\b", re.I)
THE_FAMILY_RE = re.compile(r"\b[Tt]he[ \t]+([^\W\d_][\w'\u2019\-]+)[ \t]+(?:Family|Household)\b")
FAMILY_ADJECTIVES = set("whole entire human royal holy extended church school work global local".split())
TEAM_BEFORE_RE = re.compile(r"(?i)\bteam[ \t]+$")
GAP_RE = re.compile(r"\.?[ \t]+(?:[A-Z]\.[ \t]+)?")


def scrub_text(value: str, led: Ledger, vocab: set[str], first_vocab: set[str],
               first_names: bool = False) -> str:
    """Deterministic pass over one free-text value.

    Always replaced:
      A. email addresses and phone numbers
      B. runs of two or more capitalized words that occur in the name vocabulary
         ("Karen Haddad", "Yuki Van Dyke", "Jane Q. Doe")
      C. capitalized words that follow a tribute cue ("In memory of ...",
         "Happy Birthday ...", "Thank you ..."), whether or not they are in the
         vocabulary
      D. capitalized words before an occasion ("...'s Birthday", "... and ...
         Wedding Fund", "... Turn 30")
      E. a vocabulary word beside a family word ("The Patel Family", "Team Wood")
    With first_names (--text-single-names):
      F. any single capitalized word from the name vocabulary, first or last
         name, unless it is also an ordinary word ("Grace", "Will", "Young")
    """
    value = EMAIL_RE.sub(lambda m: led.email(m.group(0)), value)
    value = PHONE_RE.sub(lambda m: led.phone(m.group(0)), value)

    words = [(m.start(), m.end(), m.group(0)) for m in WORD_RE.finditer(value)]

    def folded(i):
        return words[i][2].casefold()

    def capital(i):
        return words[i][2][:1].isupper()

    def excluded(i):
        parts = [p.casefold() for p in words[i][2].split("-") if p]
        return any(p in CAMPAIGN_WORDS or p in NOT_NAMES or (p in KEEP_WORDS and p not in PARTICLES)
                   for p in parts)

    def in_vocab(i):
        parts = [p.casefold() for p in words[i][2].split("-") if p]
        return capital(i) and not excluded(i) and all(p in vocab for p in parts) and folded(i) not in PARTICLES

    def adjacent(i, j):
        return bool(GAP_RE.fullmatch(value[words[i][1]:words[j][0]]))

    def extend(i, test, limit=4):
        """From word i, the last index of a run of name words, stepping over particles."""
        last, k, count = i, i, 1
        while k + 1 < len(words) and adjacent(k, k + 1) and count < limit:
            nxt = k + 1
            initial = len(words[nxt][2]) == 1 and capital(nxt) and nxt + 1 < len(words)
            if (folded(nxt) in PARTICLES and capital(nxt)) or initial:
                k = nxt
                continue
            if not test(nxt):
                break
            last, k, count = nxt, nxt, count + 1
        return last, count

    spans = []
    # B. vocabulary runs
    i = 0
    while i < len(words):
        if in_vocab(i):
            last, count = extend(i, in_vocab, limit=6)
            if count >= 2:
                spans.append((words[i][0], words[last][1]))
            i = last + 1
        else:
            i += 1

    def shaped(k):
        return capital(k) and not excluded(k) and len(words[k][2]) >= 2

    # C. after a tribute cue
    for m in CUE_RE.finditer(value):
        k = next((n for n, w in enumerate(words) if w[0] >= m.end()), None)
        if k is None or words[k][0] != m.end():
            continue
        while k < len(words) and capital(k) and folded(k) in NOT_NAMES and k + 1 < len(words) \
                and adjacent(k, k + 1):
            k += 1                                      # "Grandpa Joe": keep Grandpa, replace Joe
        if k < len(words) and shaped(k):
            last, _ = extend(k, shaped)
            spans.append((words[k][0], words[last][1]))
            # "... Karen and John Haddad"
            if last + 2 < len(words) and folded(last + 1) == "and" and shaped(last + 2) \
                    and re.fullmatch(r"[ \t]+", value[words[last][1]:words[last + 1][0]]):
                last2, _ = extend(last + 2, shaped)
                spans.append((words[last + 2][0], words[last2][1]))
    # D. possessive occasion
    for m in OCCASION_RE.finditer(value):
        k = next((n for n, w in enumerate(words) if w[1] == m.start()), None)
        if k is None or not shaped(k):
            continue
        first = k
        while first > 0 and shaped(first - 1) and adjacent(first - 1, first) and k - first < 3:
            first -= 1
        spans.append((words[first][0], words[k][1]))
    for m in JOINT_RE.finditer(value):
        k = next((n for n, w in enumerate(words) if w[1] == m.start()), None)
        if k is None or not shaped(k):
            continue
        first = k
        while first > 0 and (shaped(first - 1) or folded(first - 1) in PARTICLES) \
                and adjacent(first - 1, first) and k - first < 4:
            first -= 1
        spans.append((words[first][0], words[k][1]))
        if first >= 2 and folded(first - 1) == "and" and shaped(first - 2):
            k2 = first - 2
            first2 = k2
            while first2 > 0 and (shaped(first2 - 1) or folded(first2 - 1) in PARTICLES) \
                    and adjacent(first2 - 1, first2) and k2 - first2 < 4:
                first2 -= 1
            spans.append((words[first2][0], words[k2][1]))
    for m in THE_FAMILY_RE.finditer(value):            # E, for a surname not in the vocabulary
        k = next((n for n, w in enumerate(words) if w[0] == m.start(1)), None)
        if k is not None and shaped(k) and folded(k) not in FAMILY_ADJECTIVES:
            spans.append((words[k][0], words[k][1]))
    # E. family words, F. single first names
    for i in range(len(words)):
        if not in_vocab(i):
            continue
        if FAMILY_AFTER_RE.match(value, words[i][1]) or TEAM_BEFORE_RE.search(value[:words[i][0]]):
            spans.append((words[i][0], words[i][1]))
        elif first_names and folded(i) not in COMMON_WORD_NAMES:
            spans.append((words[i][0], words[i][1]))

    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    for start, end in reversed(merged):
        value = value[:start] + led.person(value[start:end]) + value[end:]
    return value


# --- optional local LLM pass ---------------------------------------------------
SCHEMA = {"type": "object", "properties": {"r": {"type": "array", "items": {
    "type": "object",
    "properties": {"i": {"type": "integer"}, "n": {"type": "array", "items": {"type": "string"}}},
    "required": ["i", "n"]}}}, "required": ["r"]}

SYSTEM = ("Tag person and organization names in each numbered line. "
          "Copy each name EXACTLY as written in the line. "
          "Ignore generic words (Family, Team, Class, Household, Chapter), "
          "place names, numbers, dates, and the word Anonymous. "
          "Return an empty array for lines with no names.")


def extract_names(batch: list[str], model: str, timeout: int) -> dict[int, list[str]]:
    """Schema-constrained call. The schema is what stops reasoning models rambling."""
    prompt = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(batch))
    body = {"model": model, "system": SYSTEM, "prompt": prompt, "stream": False,
            "think": False, "format": SCHEMA,
            "options": {"temperature": 0, "num_predict": 4096}}
    req = urllib.request.Request(f"{OLLAMA}/api/generate",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.load(resp)["response"]
    return {x["i"]: x["n"] for x in json.loads(raw)["r"]}


BAD_CHARS = re.compile(r"[0-9:@/\\|#*]|\.(com|org|net)\b|https?", re.I)


def plausible_person(span: str, whole: str) -> bool:
    """Deterministic gate on a model-proposed name span.

    The model tags far more than it should on real tribute text: campaign titles,
    slogans, URLs and the organization's own name all come back as "names". This
    filter is the accuracy control; the model only proposes. It requires the shape
    of a personal name: 2-4 capitalized words, no digits or URL punctuation, no
    campaign vocabulary.
    """
    span = span.strip()
    if not span or BAD_CHARS.search(span):
        return False
    toks = [t for t in re.split(r"[\s&]+", span) if t]
    if not 2 <= len(toks) <= 4:
        return False
    if any(t.lower().strip(".,'-") in CAMPAIGN_WORDS for t in toks):
        return False
    if not all(re.fullmatch(r"[A-Z\u00c0-\u00de][\w'\u2019.\-]*", t) for t in toks):
        return False
    # Refuse to swallow the entire field unless it is nothing but the name.
    return span != whole.strip() or len(toks) <= 3


def apply_llm_names(value: str, names: list[str], led: Ledger) -> tuple[str, int]:
    """Replace model-proposed names that pass the filter. Longest first, so
    'John Carroll' wins over 'John'. Returns (value, n_rejected)."""
    accepted, rejected = [], 0
    for n in {n.strip() for n in names if n and n.strip()}:
        if plausible_person(n, value):
            accepted.append(n)
        else:
            rejected += 1
    for n in sorted(accepted, key=len, reverse=True):
        if n in value:
            value = value.replace(n, led.person(n))
    return value, rejected


# --- plan, scan, verify ---------------------------------------------------------
def split_arg(s: str) -> list[str]:
    return [c.strip() for c in (s or "").split(",") if c.strip()]


def make_plan(header, a) -> dict[str, str]:
    drop, keep = set(split_arg(a.drop_cols)), set(split_arg(a.keep_cols))
    text, person = set(split_arg(a.text_cols)), set(split_arg(a.person_cols))
    unknown = (drop | keep | text | person) - set(header)
    if unknown:
        raise SystemExit(f"error: no such column(s): {', '.join(sorted(unknown))}")
    plan = {}
    for c in header:
        if c in drop:
            plan[c] = "drop"
        elif c in text:
            plan[c] = "text"
        elif c in person:
            plan[c] = "person"
        elif c in keep:
            plan[c] = "keep"
        else:
            plan[c] = classify(c)
    return plan


NAME_SHAPE = re.compile(r"[A-Z\u00c0-\u00de][^\W\d_]+(?:[ '\u2019\-][A-Z\u00c0-\u00de]?[^\W\d_]+){1,3}")
FLAG_SHAPE = re.compile(r"(?i)true|false|yes|no|y|n|0|1|-?\d+(\.\d+)?")


def scan_columns(src: Path, header, limit: int = 200000) -> dict[str, Counter]:
    """Count what the values in each column look like, to catch misleading names."""
    stats = {c: Counter() for c in header}
    with src.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        for n, row in enumerate(csv.DictReader(f)):
            if n >= limit:
                break
            for c in header:
                v = (row.get(c) or "").strip()
                if not v:
                    continue
                s = stats[c]
                s["filled"] += 1
                if EMAIL_RE.search(v):
                    s["email"] += 1
                if PHONE_RE.search(v):
                    s["phone"] += 1
                if FLAG_SHAPE.fullmatch(v):
                    s["flag"] += 1
                elif NAME_SHAPE.fullmatch(v):
                    s["name"] += 1
    return stats


def plan_warnings(plan, stats) -> list[str]:
    out = []
    for c, kind in plan.items():
        s = stats.get(c) or Counter()
        n = s["filled"]
        if not n or kind == "drop":
            continue
        if kind == "keep":
            if s["email"]:
                out.append(f'"{c}" is kept but {s["email"]:,} value(s) contain an email address. '
                           f"Add it to --text-cols or --drop-cols.")
            if s["phone"]:
                out.append(f'"{c}" is kept but {s["phone"]:,} value(s) contain a phone number. '
                           f"Add it to --text-cols or --drop-cols.")
            if s["name"] / n >= 0.6 and not KEEP.search(c.lower()):
                out.append(f'"{c}" is kept but {s["name"] / n:.0%} of its values look like names. '
                           f"If they are people, add it to --person-cols.")
        elif kind in ("person", "email", "phone", "street") and s["flag"] / n >= 0.95:
            out.append(f'"{c}" will be pseudonymized as {kind}, but its values look like flags or '
                       f"numbers. If it is not personal data, add it to --keep-cols.")
    return out


def verify(original: Path, scrubbed: Path, plan, known_tokens=None) -> int:
    """Report real values that survive in the scrubbed file. Returns an exit code."""
    with original.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        o_rows = list(csv.DictReader(f))
    with scrubbed.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        s_rows = list(csv.DictReader(f))
    s_header = list(s_rows[0].keys()) if s_rows else []
    hard, soft, chance = Counter(), Counter(), Counter()
    examples: dict[str, str] = {}

    dropped = [c for c, k in plan.items() if k == "drop" and c in s_header]
    for c in dropped:
        hard[f'dropped column "{c}" is present'] += 1
    if len(o_rows) != len(s_rows):
        print(f"FAIL  row counts differ: original {len(o_rows):,}, scrubbed {len(s_rows):,}")
        return 1

    # Real values by kind, gathered across the whole original file.
    real = {k: set() for k in ("email", "phone", "street", "id")}
    tokens: set[str] = set()
    for row in o_rows:
        for c, kind in plan.items():
            v = (row.get(c) or "").strip()
            if not v:
                continue
            if kind in real:
                real[kind].add(v.casefold())
            elif kind == "person":
                tokens.update(w.casefold() for w in name_words(v) if len(w) >= 3)
            if kind in ("text", "keep"):
                real["email"].update(m.casefold() for m in EMAIL_RE.findall(v))
                real["phone"].update(m.casefold() for m in PHONE_RE.findall(v))
    tokens |= known_tokens or set()
    tokens -= CAMPAIGN_WORDS | KEEP_WORDS | NOT_NAMES
    phone_digits = {re.sub(r"\D", "", p)[-10:] for p in real["phone"]}
    phone_digits.discard("")

    for o, s in zip(o_rows, s_rows):
        for c in s_header:
            kind = plan.get(c, "keep")
            sv = (s.get(c) or "").strip()
            if not sv:
                continue
            ov = (o.get(c) or "").strip()
            if kind in ("email", "phone", "street", "id") and sv.casefold() == ov.casefold():
                hard[f'"{c}": {kind} value unchanged'] += 1
                examples.setdefault(f'"{c}": {kind} value unchanged', sv)
            elif kind in ("email", "phone", "street", "id") and sv.casefold() in real[kind]:
                chance[c] += 1
            elif kind == "person":
                left = [w for w in name_words(sv) if w.casefold() in tokens
                        and w.casefold() in {x.casefold() for x in name_words(ov)}]
                if left:
                    hard[f'"{c}": real name word unchanged'] += 1
                    examples.setdefault(f'"{c}": real name word unchanged', left[0])
            elif kind == "zip" and sv == ov and not sv.upper().endswith("XX"):
                hard[f'"{c}": ZIP not truncated'] += 1
            elif kind == "dob" and sv == ov and len(sv) > 4:
                hard[f'"{c}": date of birth not reduced to a year'] += 1
            if kind in ("text", "keep"):
                for m in EMAIL_RE.findall(sv):
                    if m.casefold() in real["email"]:
                        hard[f'"{c}": real email address in text'] += 1
                        examples.setdefault(f'"{c}": real email address in text', m)
                for m in PHONE_RE.findall(sv):
                    if re.sub(r"\D", "", m)[-10:] in phone_digits:
                        hard[f'"{c}": real phone number in text'] += 1
                        examples.setdefault(f'"{c}": real phone number in text', m)
            if kind == "text":
                left = [w for w in WORD_RE.findall(sv)
                        if w[:1].isupper() and w.casefold() in tokens
                        and w.casefold() not in CAMPAIGN_WORDS and w.casefold() not in KEEP_WORDS]
                if left:
                    soft[c] += 1
                    examples.setdefault(c, sv)

    print(f"verified {len(s_rows):,} rows, {len(s_header)} columns")
    for msg, n in hard.items():
        ex = f"  e.g. {examples[msg]!r}" if msg in examples else ""
        print(f"FAIL  {msg}: {n:,} row(s){ex}")
    for c, n in soft.items():
        print(f'WARN  "{c}": {n:,} value(s) still contain a word that is a name elsewhere in the file'
              f"  e.g. {examples[c]!r}")
    for c, n in chance.items():
        print(f'NOTE  "{c}": {n:,} invented value(s) happen to equal a real value from another row. '
              f"This is chance, not a leak; it is common only when the input already uses fictional numbers.")
    if soft:
        print("      These may be first names, or ordinary words that are also names. Read a sample.")
    kept = [c for c in s_header if plan.get(c, "keep") == "keep"]
    print(f"kept as written: {', '.join(kept) if kept else '(none)'}")
    if hard:
        print("RESULT: FAIL - real values survive in the scrubbed file.")
        return 1
    print("RESULT: PASS - no real value from a pseudonymized column survives."
          + (" Review the warnings before sharing." if soft else ""))
    return 0


# --- main ------------------------------------------------------------------
def header_key(cols) -> str:
    return hashlib.sha256("\x1f".join(cols).encode()).hexdigest()[:16]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Pseudonymize donor PII in a CSV, reversibly.")
    p.add_argument("input")
    p.add_argument("-o", "--output")
    p.add_argument("--plan", action="store_true", help="classify and scan columns, write nothing")
    p.add_argument("--verify", metavar="SCRUBBED", help="check a scrubbed file against INPUT")
    p.add_argument("--restore", action="store_true", help="reverse a scrubbed file using the ledger")
    p.add_argument("--text-cols", default="", help="comma-separated free-text columns to scrub")
    p.add_argument("--person-cols", default="", help="comma-separated columns to treat as names")
    p.add_argument("--keep-cols", default="", help="comma-separated columns to leave as written")
    p.add_argument("--drop-cols", default="", help="comma-separated columns to omit entirely")
    p.add_argument("--keep-words", default="",
                   help="comma-separated words never treated as a name, such as your organization's name")
    p.add_argument("--text-single-names", action="store_true",
                   help="in text columns, also replace any single word that is a name elsewhere in the file "
                        "(more coverage, more false hits)")
    p.add_argument("--names-from", default="",
                   help="another CSV whose name columns add to the name vocabulary for text columns")
    p.add_argument("--llm", action="store_true", help="add a local-model pass over text columns (needs Ollama)")
    p.add_argument("--ledger", help="ledger path (default ~/.claude/local-scrub/<input name>.json)")
    p.add_argument("--model", default="qwen3:4b")
    p.add_argument("--batch", type=int, default=25, help="lines per LLM call")
    p.add_argument("--timeout", type=int, default=600)
    a = p.parse_args(argv)

    src = Path(a.input)
    if not src.exists():
        print(f"error: {src} not found", file=sys.stderr)
        return 1
    ledger_path = Path(a.ledger) if a.ledger else LEDGER_DIR / f"{src.stem}.json"
    extra = {w.casefold() for w in split_arg(a.keep_words)}
    KEEP_WORDS.update(extra)
    CAMPAIGN_WORDS.update(extra)

    with src.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        header = next(csv.reader(f), None)
    if not header:
        print(f"error: {src} is empty", file=sys.stderr)
        return 1
    if len(set(header)) != len(header):
        dupes = sorted({c for c in header if header.count(c) > 1})
        print(f"error: duplicate column name(s): {', '.join(dupes)}. Rename them first; "
              f"a repeated name hides all but the last column.", file=sys.stderr)
        return 1

    # ---- restore ----
    if a.restore:
        if not a.output:
            print("error: -o/--output required", file=sys.stderr)
            return 1
        if not ledger_path.exists():
            print(f"error: ledger {ledger_path} not found. Pass --ledger.", file=sys.stderr)
            return 1
        led = Ledger(ledger_path)
        plan = led.plans.get(header_key(header))
        if plan is None:
            print("note: this file's column plan is not in the ledger; classifying by column name.")
            plan = make_plan(header, a)
        with src.open(newline="", encoding="utf-8-sig", errors="replace") as f, \
             open(a.output, "w", newline="", encoding="utf-8") as g:
            r = csv.DictReader(f)
            w = csv.DictWriter(g, fieldnames=header)
            w.writeheader()
            # Only reverse columns that were scrubbed. Reverse-mapping every column
            # would corrupt kept data that happens to look like a pseudonym.
            for row in r:
                w.writerow({c: (led.unfake(row.get(c) or "", plan.get(c, "keep"))
                                if plan.get(c, "keep") not in ("keep", "drop") else (row.get(c) or ""))
                            for c in header})
        one_way = [c for c in header if plan.get(c) in IRREVERSIBLE]
        print(f"restored -> {a.output}  ({led.n_mappings:,} mappings)")
        if one_way:
            print(f"Not restored (one-way by design): {', '.join(one_way)}")
        return 0

    plan = make_plan(header, a)

    # ---- plan ----
    if a.plan:
        stats = scan_columns(src, header)
        print(f"{src.name}: {len(header)} columns -> ledger {ledger_path}")
        for c in header:
            mark = "  " if plan[c] == "keep" else "* "
            note = {"zip": "zip (first 3 digits, one-way)", "dob": "dob (year only, one-way)",
                    "text": "text (emails, phones, known names)"}.get(plan[c], plan[c])
            print(f"  {mark}{c:38} {note:36} {stats[c]['filled']:>9,} filled")
        n = sum(1 for v in plan.values() if v not in ("keep", "drop"))
        print(f"\n{n} column(s) will be pseudonymized, "
              f"{sum(1 for v in plan.values() if v == 'drop')} dropped.")
        warnings = plan_warnings(plan, stats)
        for w in warnings:
            print(f"WARNING: {w}")
        if not warnings:
            print("No warnings from the content scan.")
        return 0

    # ---- verify ----
    if a.verify:
        known = set()
        if ledger_path.exists():
            known = {k.casefold() for k in Ledger(ledger_path).maps["token"] if len(k) >= 3}
        return verify(src, Path(a.verify), plan, known)

    if not a.output:
        print("error: -o/--output required (or use --plan or --verify)", file=sys.stderr)
        return 1
    if Path(a.output).resolve() == src.resolve():
        print("error: output would overwrite the input", file=sys.stderr)
        return 1

    led = Ledger(ledger_path)
    out_cols = [c for c in header if plan[c] != "drop"]
    text_cols = [c for c in header if plan[c] == "text"]
    led.plans[header_key(out_cols)] = {c: plan[c] for c in out_cols}

    # Reserve every real value in the file before the first fake is issued.
    with src.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        for row in csv.DictReader(f):
            for c in out_cols:
                if plan[c] in ("person", "email", "street", "id", "phone"):
                    led.reserve(row.get(c) or "", plan[c])

    # Pass 1 (text columns only): learn the file's name vocabulary and collect the
    # distinct text values. Working on distinct values is what makes this fast.
    text_map: dict[str, str] = {}
    if text_cols:
        # The vocabulary is every name word in this file, in --names-from, and in
        # files already scrubbed with this ledger.
        vocab = {k.casefold() for k in led.maps["token"]}
        first_vocab, distinct = set(led.first_names), set()

        def learn(path, cols_plan, collect_text):
            person_cols = [c for c, k in cols_plan.items() if k == "person"]
            first_cols = [c for c in person_cols if re.search(r"first|given|preferred|nickname", c, re.I)]
            with path.open(newline="", encoding="utf-8-sig", errors="replace") as f:
                for row in csv.DictReader(f):
                    for c in person_cols:
                        words = [w.casefold() for w in name_words(row.get(c) or "")]
                        vocab.update(words)
                        if c in first_cols:
                            first_vocab.update(words)
                    if collect_text:
                        for c in text_cols:
                            v = (row.get(c) or "").strip()
                            if v:
                                distinct.add(v)

        learn(src, plan, True)
        if a.names_from:
            other = Path(a.names_from)
            if not other.exists():
                print(f"error: {other} not found", file=sys.stderr)
                return 1
            with other.open(newline="", encoding="utf-8-sig", errors="replace") as f:
                other_header = next(csv.reader(f), [])
            learn(other, {c: classify(c) for c in other_header}, False)
        vocab -= CAMPAIGN_WORDS
        led.first_names |= first_vocab
        todo = sorted(distinct)
        for original in todo:
            text_map[original] = scrub_text(original, led, vocab, first_vocab, a.text_single_names)
        changed = sum(1 for k, v in text_map.items() if k != v)
        print(f"text pass: {len(todo):,} distinct values, {changed:,} changed "
              f"(name vocabulary: {len(vocab):,} words)")

        if a.llm and todo:
            pending = [t for t in todo if t not in led.maps["text"]]
            eta = len(pending) * 3.5 / 60
            print(f"LLM pass: {len(pending):,} values via {a.model} (~{eta:.0f} min est).", flush=True)
            t0, rejected, llm_changed = time.time(), 0, 0
            for i in range(0, len(pending), a.batch):
                chunk = pending[i:i + a.batch]
                try:
                    found = extract_names(chunk, a.model, a.timeout)
                except Exception as e:  # keep going; the deterministic result stands
                    print(f"  batch {i}: FAILED ({e}) - deterministic result kept", file=sys.stderr)
                    continue
                for j, original in enumerate(chunk):
                    out, rej = apply_llm_names(text_map[original], found.get(j + 1, []), led)
                    llm_changed += out != text_map[original]
                    text_map[original] = out
                    led.record_text(original, out)
                    rejected += rej
                done = min(i + a.batch, len(pending))
                print(f"  {done:,}/{len(pending):,}  ({time.time() - t0:.0f}s)  "
                      f"changed={llm_changed} filtered={rejected}", flush=True)
                led.save()  # checkpoint: a long run survives interruption
        for original, out in text_map.items():
            led.record_text(original, out)

    # Pass 2: write the scrubbed file.
    first_cols = {c for c in out_cols if plan[c] == "person"
                  and re.search(r"first|given|preferred|nickname", c, re.I)}
    n = 0
    with src.open(newline="", encoding="utf-8-sig", errors="replace") as f, \
         open(a.output, "w", newline="", encoding="utf-8") as g:
        r = csv.DictReader(f)
        w = csv.DictWriter(g, fieldnames=out_cols, extrasaction="ignore")
        w.writeheader()
        for row in r:
            out = {}
            for c in out_cols:
                v = row.get(c) or ""
                kind = plan[c]
                if kind == "keep":
                    out[c] = v
                elif kind == "text":
                    out[c] = text_map.get(v.strip(), v)
                else:
                    out[c] = led.fake(v, kind)
                    if c in first_cols:
                        led.first_names.update(x.casefold() for x in name_words(v))
            w.writerow(out)
            n += 1
    led.save()
    print(f"scrubbed {n:,} rows -> {a.output}")
    print(f"ledger   {ledger_path}  ({led.n_mappings:,} mappings, mode 600)")
    for space, count in led.fallbacks.items():
        print(f"note: {count:,} {space} value(s) got an opaque tag because the fake pool ran out.")
    print("The ledger holds the real values. Keep it out of git.")
    print(f"Next: check the result with  --verify {a.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
