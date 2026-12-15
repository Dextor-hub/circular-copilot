"""Fast tests that don't need the models or the downloaded corpus."""
import json

import fitz
import pytest

from copilot import config, manifest
from copilot.compare import word_diff
from copilot.parse import parse_pdf, parse_rbi_html
from copilot.search import read_intent


def test_rbi_html_keeps_paragraph_numbers(tmp_path):
    page = """<html><td class="tableheader"><b>X</b></td><tr class="tablecontent2"><td>
    <p>RBI/2026-27/1</p><p>Some preamble text that is long enough to keep around.</p>
    <p>68. Highly Suspicious Transaction / Account - SOP:</p>
    <p>(1) A bank shall put in place suitable technological solutions to identify such accounts.</p>
    <p>(2) On identification the bank may place a debit hold on such account.</p>
    <p>69. Record keeping applies for five years from the date of the debit hold.</p>
    </td></tr><div class="grid_1 archives">2026 All Months January</div></html>"""
    f = tmp_path / "x.html"
    f.write_text(page, encoding="utf-8")
    paras = parse_rbi_html("x", f)
    labels = [p.para for p in paras]
    assert "68" in labels and "69" in labels
    assert not any("All Months" in p.text for p in paras)
    p68 = next(p for p in paras if p.para == "68")
    assert "debit hold" in p68.text


def test_pdf_paragraphs_and_pages(tmp_path):
    doc = fitz.open()
    for body in ["1. The first rule says intermediaries shall upload KYC within three days.\n"
                 "2. The second rule covers the risk management framework at KRAs.",
                 "3.1.3. A paragraph 104A shall be incorporated in the KYC Master Circular."]:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(50, 100, 550, 700), body, fontsize=11)
    f = tmp_path / "c.pdf"
    doc.save(f)
    paras = parse_pdf("c", f)
    by = {p.para: p for p in paras}
    assert by["1"].page == 1 and by["3.1.3"].page == 2
    assert "104A" in by["3.1.3"].text


def test_numbers_that_are_not_paragraphs(tmp_path):
    page = """<tr class="tablecontent2"><td><p>5. Income range is captured as below:</p>
    <p>50 lakhs to 1 crore is one band among several bands used.</p>
    <p>2026 was the year in which this changed for everyone.</p></td></tr>"""
    f = tmp_path / "y.html"
    f.write_text(page, encoding="utf-8")
    assert [p.para for p in parse_rbi_html("y", f)] == ["5"]


@pytest.fixture
def tiny_manifest(tmp_path, monkeypatch):
    docs = [
        {"id": "old", "regulator": "RBI", "short": "Old MD", "title": "t", "date": "2016-02-25", "url": "u", "file": "old.html", "topic": "kyc"},
        {"id": "mid", "regulator": "RBI", "short": "Mid MD", "title": "t", "date": "2025-11-28", "url": "u", "file": "mid.html", "topic": "kyc", "supersedes": ["old"]},
        {"id": "amd", "regulator": "RBI", "short": "Amendment", "title": "t", "date": "2026-11-27", "url": "u", "file": "amd.html", "topic": "kyc", "amends": ["mid"]},
    ]
    p = tmp_path / "manifest.json"
    p.write_text(json.dumps(docs), encoding="utf-8")
    monkeypatch.setattr(config, "MANIFEST", p)
    manifest._load.cache_clear()
    yield
    manifest._load.cache_clear()


def test_superseded_warning(tiny_manifest):
    w = manifest.lineage_warnings(["old"])
    assert w[0]["kind"] == "superseded" and w[0]["by"] == "mid"


def test_amended_warning_only_when_amendment_not_cited(tiny_manifest):
    assert [x["kind"] for x in manifest.lineage_warnings(["mid"])] == ["amended"]
    assert manifest.lineage_warnings(["mid", "amd"]) == []


def test_intent_this_year(monkeypatch):
    from datetime import date
    monkeypatch.setattr(config, "TODAY", date(2026, 12, 15))
    it = read_intent("What changed in KYC rules this year?")
    assert it.year == 2026 and it.wants_changes and it.regulator is None
    assert read_intent("SEBI rules for research analysts").regulator == "SEBI"
    assert read_intent("what did the earlier RBI direction say").historical


def test_word_diff_marks_changes():
    html = word_diff("review KYC every two years", "review KYC every ten years")
    assert "<del>two</del>" in html and "<ins>ten</ins>" in html
