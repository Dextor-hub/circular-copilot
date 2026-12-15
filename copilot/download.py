"""Fetch every circular in data/manifest.json into data/raw/.

SEBI: the circular page embeds the PDF in a viewer; we pull the PDF link out
and save the PDF itself.
RBI: rbi.org.in serves each notification as a normal web page with the full
text in <p> tags, which is what we save. (The PDF copies on rbidocs sit behind
a bot check, and the page text is the same document.)

Run:  python -m copilot.download
"""
from __future__ import annotations

import re
import time

import requests

from . import config
from .manifest import load_manifest

HEADERS = {"User-Agent": "Mozilla/5.0 (circular-copilot; personal research project)"}


def _sebi_pdf_url(page_html: str) -> str | None:
    m = re.search(r"file=(https://www\.sebi\.gov\.in/[^'\"&]+\.pdf)", page_html, re.I)
    if m:
        return m.group(1)
    m = re.search(r"href=['\"](https://www\.sebi\.gov\.in/[^'\"]+\.pdf)['\"]", page_html, re.I)
    return m.group(1) if m else None


def fetch(doc: dict, session: requests.Session) -> str:
    dest = config.RAW / doc["file"]
    if dest.exists() and dest.stat().st_size > 2000:
        return "cached"
    r = session.get(doc["url"], timeout=90)
    r.raise_for_status()
    if doc["regulator"] == "SEBI":
        pdf = _sebi_pdf_url(r.text)
        if not pdf:
            raise RuntimeError("no PDF link on the circular page")
        time.sleep(1)
        r = session.get(pdf, timeout=120)
        r.raise_for_status()
        if not r.content.startswith(b"%PDF"):
            raise RuntimeError("got something that isn't a PDF")
        doc["pdf_url"] = pdf
        dest.write_bytes(r.content)
    else:
        if "tableheader" not in r.text:
            raise RuntimeError("page doesn't look like an RBI notification")
        dest.write_bytes(r.content)  # keep the original bytes, the parser sorts out encoding
    return f"{dest.stat().st_size // 1024} KB"


def main():
    config.RAW.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    s.headers.update(HEADERS)
    failed = []
    for doc in load_manifest():
        try:
            status = fetch(doc, s)
        except Exception as e:  # keep going, report at the end
            status = f"FAILED: {e}"
            failed.append(doc["id"])
        print(f"{doc['id']:<34} {status}")
        if status != "cached":
            time.sleep(1.5)  # be polite to regulator websites
    if failed:
        print(f"\n{len(failed)} failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
