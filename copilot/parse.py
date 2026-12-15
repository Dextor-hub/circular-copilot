"""Turn a circular (PDF or RBI web page) into numbered paragraphs.

The whole point of this project is citing "para 68(3)" instead of "somewhere
in this 90 page PDF", so the parser works hard to keep paragraph numbers.

Circulars are numbered in a few house styles:
  RBI:   "68. Heading" then "(1) ...", "(2) ..."
  SEBI:  "3.1.3. A paragraph 104A shall be ..." with "a.", "i." sub-items
We split on the top level number, carry sub-item labels along, and break very
long paragraphs at sub-item boundaries so a chunk stays readable.
"""
from __future__ import annotations

import html as htmllib
import re
from dataclasses import dataclass, asdict
from pathlib import Path

import fitz  # PyMuPDF

# "3.", "3.1", "3.1.3.", "104A." at the start of a line
TOP_NUM = re.compile(r"^(\d{1,3}[A-Z]?(?:\.\d{1,3})*)\.?\s+(?=\S)")
# "(1)", "(iv)", "(a)" at the start of a line
SUB_NUM = re.compile(r"^\(([0-9]{1,2}|[ivx]{1,5}|[a-z])\)\s+")
PAGE_FOOTER = re.compile(r"^\s*(page\s+\d+\s+of\s+\d+|\d+\s*\|\s*page|-\s*\d+\s*-)\s*$", re.I)

MAX_WORDS = 220


@dataclass
class Para:
    doc_id: str
    para: str          # "68(3)", "3.1.3", or "" for preamble text
    page: int | None   # 1-based page for PDFs, None for web pages
    text: str

    def to_dict(self):
        return asdict(self)


def _looks_like_number_not_para(label: str, rest: str) -> bool:
    # "2026 dated..." or "50 lakhs" at a line start are not paragraph numbers.
    if len(label) >= 4 and label.isdigit():
        return True
    return bool(re.match(r"^(lakh|crore|per|days?|months?|years?|%)", rest, re.I))


def _split_long(p: Para) -> list[Para]:
    words = p.text.split()
    if len(words) <= MAX_WORDS:
        return [p]
    # try to break before sub-items like " (3) " or " b. " or " iv. "
    pieces = re.split(r"\s(?=\((?:[0-9]{1,2}|[ivx]{1,5}|[a-z])\)\s|(?:[a-z]|[ivx]{1,4})\.\s[A-Z])", p.text)
    out, buf = [], ""
    for piece in pieces:
        if buf and len((buf + " " + piece).split()) > MAX_WORDS:
            out.append(buf)
            buf = piece
        else:
            buf = f"{buf} {piece}".strip()
    if buf:
        out.append(buf)
    # anything still too long gets cut on sentence ends
    final = []
    for chunk in out:
        while len(chunk.split()) > MAX_WORDS * 1.5:
            cut = chunk.rfind(". ", 0, len(" ".join(chunk.split()[:MAX_WORDS])))
            cut = cut if cut > 200 else len(" ".join(chunk.split()[:MAX_WORDS]))
            final.append(chunk[: cut + 1])
            chunk = chunk[cut + 1 :].strip()
        final.append(chunk)
    res = []
    for chunk in final:
        m = SUB_NUM.match(chunk)
        label = f"{p.para}({m.group(1)})" if (m and p.para) else p.para
        res.append(Para(p.doc_id, label, p.page, chunk))
    return res


def _paragraphs_from_lines(doc_id: str, lines: list[tuple[int | None, str]]) -> list[Para]:
    """lines = [(page, text)] in reading order."""
    paras: list[Para] = []
    cur: Para | None = None
    for page, line in lines:
        line = line.strip()
        if not line or PAGE_FOOTER.match(line):
            continue
        m = TOP_NUM.match(line)
        if m and not _looks_like_number_not_para(m.group(1), line[m.end():]):
            if cur:
                paras.append(cur)
            cur = Para(doc_id, m.group(1).rstrip("."), page, line)
            continue
        if cur is None:
            cur = Para(doc_id, "", page, line)
        else:
            cur.text += " " + line
    if cur:
        paras.append(cur)

    out = []
    for p in paras:
        p.text = re.sub(r"\s+", " ", p.text).strip()
        p.text = re.sub(r"(\w)- (\w)", r"\1\2", p.text)  # undo hyphenation at line ends
        if len(p.text) < 25:  # stray headings, lone numbers
            if out and p.page == out[-1].page:
                out[-1].text += " " + p.text
            continue
        out.extend(_split_long(p))
    return out


def parse_pdf(doc_id: str, path: Path) -> list[Para]:
    doc = fitz.open(path)
    lines: list[tuple[int, str]] = []
    for pno, page in enumerate(doc, start=1):
        height = page.rect.height
        for x0, y0, x1, y1, text, *_ in page.get_text("blocks", sort=True):
            # skip running headers/footers in the top and bottom 5% of the page
            if y1 < height * 0.05 or y0 > height * 0.95:
                continue
            for ln in text.splitlines():
                lines.append((pno, ln))
    return _paragraphs_from_lines(doc_id, lines)


def parse_rbi_html(doc_id: str, path: Path) -> list[Para]:
    """RBI publishes each notification / direction as a web page as well as a
    PDF. The page body is plain <p> tags, which keeps the numbering intact."""
    data = path.read_bytes()
    try:
        raw = data.decode("utf-8")
    except UnicodeDecodeError:  # older RBI pages are windows-1252
        raw = data.decode("cp1252", errors="ignore")
    start = raw.find('class="tablecontent2"')
    if start == -1:
        start = raw.find('class="tableheader"')
    start = raw.find(">", start) + 1
    body = raw[start:]
    ends = [body.find(m) for m in ('class="footnote"', 'class="grid_1 archives', "DateSettree")]
    ends = [e for e in ends if e != -1]
    if ends:
        body = body[: min(ends)]
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", body, flags=re.S)
    body = re.sub(r"<sup[^>]*>.*?</sup>", "", body, flags=re.S)  # footnote markers
    blocks = re.split(r"</p>|<br\s*/?>|</tr>|</li>|</h\d>", body, flags=re.I)
    lines = []
    for b in blocks:
        txt = htmllib.unescape(re.sub(r"<[^>]+>", " ", b))
        txt = re.sub(r"\s+", " ", txt).strip()
        if txt:
            lines.append((None, txt))
    return _paragraphs_from_lines(doc_id, lines)


def parse(doc: dict, raw_dir: Path) -> list[Para]:
    path = raw_dir / doc["file"]
    if path.suffix.lower() == ".pdf":
        return parse_pdf(doc["id"], path)
    return parse_rbi_html(doc["id"], path)
