"""Tests for the profile checker. Every person and source here is invented."""
import copy
import json
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
SCRIPTS = HERE.parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import check_profile as cp  # noqa: E402

TODAY = date(2026, 12, 22)
EXAMPLE = json.loads(re.search(r"```json\n(.*?)```", (HERE.parents[1] / "references" / "profile-format.md")
                               .read_text(encoding="utf-8"), re.S).group(1))


def profile(**changes):
    p = copy.deepcopy(EXAMPLE)
    for path, value in changes.items():
        node = p
        keys = path.split("__")
        for k in keys[:-1]:
            node = node[int(k)] if k.isdigit() else node[k]
        last = keys[-1]
        node[int(last) if last.isdigit() else last] = value
    return p


def errors(p):
    return cp.check(p, TODAY)[0]


def warnings(p):
    return cp.check(p, TODAY)[1]


def with_claim(section, text, sources=(2,), confidence="reported"):
    p = profile()
    p["sections"].setdefault(section, []).append({"text": text, "sources": list(sources), "confidence": confidence})
    return p


def test_the_documented_example_is_clean():
    assert cp.check(EXAMPLE, TODAY) == ([], [])


# --- identity ------------------------------------------------------------------
def test_a_name_alone_is_not_enough():
    assert any("at least two" in e for e in errors(profile(subject__identifiers=["Based in Portland"])))
    assert any("full_name" in e for e in errors(profile(subject__full_name="")))


def test_low_identity_confidence_stops_the_profile():
    assert any("Do not produce a profile" in e for e in errors(profile(subject__identity_confidence="low")))


def test_medium_confidence_needs_notes():
    assert any("identity_notes" in e for e in errors(profile(subject__identity_confidence="medium")))
    ok = profile(subject__identity_confidence="medium",
                 subject__identity_notes="Source 3 may describe a namesake on the same board.")
    assert errors(ok) == []


def test_purpose_is_required():
    assert any("purpose" in e for e in errors(profile(purpose="")))


# --- sourcing ------------------------------------------------------------------
def test_every_claim_needs_a_source():
    p = with_claim("interests", "She is a keen sailor.", sources=())
    assert any("no source" in e for e in errors(p))


def test_not_found_statements_need_no_source():
    for text in ("No public information found.", "No connections identified", "No information was found."):
        p = profile()
        p["sections"]["education"] = [{"text": text}]
        assert errors(p) == [], text


def test_cited_sources_must_exist():
    assert any("not in the source list" in e for e in errors(with_claim("media", "Profiled in a trade magazine.", [99])))


def test_sources_must_be_findable():
    assert any("url" in e for e in errors(profile(sources__0__url="")))
    assert any("accessed" in e for e in errors(profile(sources__0__accessed="last week")))
    assert any("future" in e for e in errors(profile(sources__0__accessed="2027-06-01")))
    assert any("type must be" in e for e in errors(profile(sources__0__type="blog")))
    assert any("description" in e for e in errors(profile(sources__4__description="")))


def test_required_sections_cannot_be_empty():
    p = profile()
    p["sections"]["philanthropy"] = []
    assert any("'philanthropy' is empty" in e for e in errors(p))
    p = profile()
    p["sections"]["gossip"] = []
    assert any("Unknown section" in e for e in errors(p))


def test_aggregator_pages_confirm_nothing():
    p = profile(sources__1__type="aggregator")
    p["sections"]["biography"] = [{"text": "She founded the company.", "sources": [2], "confidence": "confirmed"}]
    assert any("only sources are aggregator or social" in e for e in errors(p))
    p["sections"]["biography"][0]["confidence"] = "reported"
    assert not any("only sources are aggregator" in e for e in errors(p))


def test_a_profile_cannot_rest_on_aggregators_alone():
    p = profile()
    for s in p["sources"]:
        if s["type"] != "internal":
            s["type"] = "aggregator"
    for claims in p["sections"].values():
        for c in claims:
            if "confidence" in c:
                c["confidence"] = "reported"
    assert any("cannot be built from aggregator and social pages alone" in e for e in errors(p))


# --- money ---------------------------------------------------------------------
@pytest.mark.parametrize("text", ["Net worth: $40 million.", "Her net worth is $40 million.",
                                  "Owns a stake worth 12 million."])
def test_flat_money_figures_are_refused(text):
    assert any("stated flatly" in e for e in errors(with_claim("capacity", text, confidence="estimated")))


@pytest.mark.parametrize("text", ["A business magazine estimated her net worth at $40 million in 2025.",
                                  "According to the company's proxy statement, she held shares valued at $12 million.",
                                  "The sale was reported at about $120 million."])
def test_attributed_money_figures_pass(text):
    assert errors(with_claim("capacity", text, confidence="estimated")) == []


def test_a_money_figure_is_confirmed_only_by_a_filing():
    text = "The foundation reported grants of $1.1 million."
    assert any("without a filing" in e for e in errors(with_claim("philanthropy", text, [2], "confirmed")))
    assert errors(with_claim("philanthropy", text, [4], "confirmed")) == []


# --- what must not appear --------------------------------------------------------
@pytest.mark.parametrize("text,what", [
    ("She lives at 1420 Alder Street in Portland.", "a street address"),
    ("The family home is at 88 N. Harbor View Dr.", "a street address"),
    ("She was born on March 4, 1968.", "a date of birth"),
    ("Date of birth: 04/03/1968.", "a date of birth"),
    ("She can be reached at dana@example.org.", "an email address"),
    ("Her office line is (503) 555-0142.", "a phone number"),
    ("Her son, age 9, attends a local school.", "a detail about a child"),
    ("They have a 12-year-old daughter.", "a detail about a child"),
    ("Her daughter attends Lakeside Elementary School.", "a detail about a child"),
])
def test_private_details_are_refused(text, what):
    assert any(what in e for e in errors(with_claim("family", text))), text


@pytest.mark.parametrize("text", [
    "She owns a home in Portland and a second property in Bend, according to a regional newspaper.",
    "She was born in Oregon and graduated in 1990.",
    "Her adult daughter chairs the family foundation's grants committee.",
    "The company employed 1,200 people at its sale.",
    "She joined the board in 2021.",
])
def test_ordinary_sentences_are_not_refused(text):
    assert errors(with_claim("biography", text)) == [], text


@pytest.mark.parametrize("text,topic", [
    ("She founded a research fund after her cancer diagnosis.", "health"),
    ("She has made political donations to several campaigns.", "politics"),
    ("She is a devout member of her congregation.", "religion"),
    ("Her divorce was finalized in 2019.", "personal life"),
])
def test_sensitive_subjects_are_flagged_for_judgment(text, topic):
    p = with_claim("biography", text)
    assert errors(p) == []
    assert any(f"touches on {topic}" in w for w in warnings(p))


def test_thin_or_stale_sourcing_is_flagged():
    assert any("more than a year ago" in w for w in warnings(profile(sources__0__accessed="2025-01-10")))
    p = profile()
    p["sources"].append({"id": 6, "type": "news", "title": "Unused", "url": "https://example.org/x", "accessed": "2026-12-01"})
    assert any("never cited" in w for w in warnings(p))
    p = profile()
    for s in p["sources"]:
        s["publisher"] = "One Outlet"
    assert any("1 publisher(s)" in w for w in warnings(p))


# --- command line ----------------------------------------------------------------
def run(*args):
    return subprocess.run([sys.executable, str(SCRIPTS / "check_profile.py"), *map(str, args)],
                          capture_output=True, text=True)


def test_cli_exit_codes(tmp_path):
    good = tmp_path / "good.json"
    good.write_text(json.dumps(EXAMPLE))
    r = run(good)
    assert r.returncode == 0 and "RESULT: PASS" in r.stdout
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(with_claim("family", "Her son, age 9, plays football.")))
    r = run(bad)
    assert r.returncode == 1 and "RESULT: FAIL" in r.stdout
    warn = tmp_path / "warn.json"
    warn.write_text(json.dumps(with_claim("biography", "Her divorce was finalized in 2019.")))
    assert run(warn).returncode == 0 and run(warn, "--strict").returncode == 1
    (tmp_path / "broken.json").write_text("{not json")
    assert run(tmp_path / "broken.json").returncode == 2


def node_with_docx():
    if not shutil.which("node"):
        return None
    for extra in ({}, {"NODE_PATH": subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()}
                  if shutil.which("npm") else {}):
        env = {**__import__("os").environ, **extra}
        if subprocess.run(["node", "-e", "require('docx')"], cwd=SCRIPTS, env=env, capture_output=True).returncode == 0:
            return env
    return None


def test_generator_writes_a_document_and_refuses_a_failing_profile(tmp_path):
    env = node_with_docx()
    if env is None:
        pytest.skip("node with the docx package is not available")
    good = tmp_path / "good.json"
    good.write_text(json.dumps(EXAMPLE))
    out = tmp_path / "out.docx"
    r = subprocess.run(["node", str(SCRIPTS / "generate_profile.js"), str(good), str(out)],
                       env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    xml = zipfile.ZipFile(out).read("word/document.xml").decode()
    for expected in ("Dana Whitfield", "Identity confidence", "(estimate)", "What was not found", "Sources"):
        assert expected in xml
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(profile(subject__identity_confidence="low")))
    out2 = tmp_path / "bad.docx"
    r = subprocess.run(["node", str(SCRIPTS / "generate_profile.js"), str(bad), str(out2)],
                       env=env, capture_output=True, text=True)
    assert r.returncode == 1 and not out2.exists()
