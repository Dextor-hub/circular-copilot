"""The list of circulars and how they relate to each other over time.

Regulators rarely delete anything. A 2025 master circular stays on the SEBI
site after the 2026 one replaces it, and RBI keeps old directions online after
consolidating them. So every circular in data/manifest.json can say:

  supersedes: ids it fully replaces (the old one should no longer be relied on)
  amends:     ids it changes in part (the old one is still in force, as amended)

From those two lists we work out the reverse links, which is what the answer
needs: "you cited X, but X was superseded by Y on <date>".
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from functools import lru_cache

from . import config


def _withdrawn_on(doc: dict) -> str | None:
    """RBI stamps a 'Withdrawn' watermark on circulars it has withdrawn. The
    image name carries the date (Withdrawn04122025.jpg), so we read it from
    the saved page. That catches withdrawals we haven't linked by hand."""
    path = config.RAW / doc["file"]
    if doc["regulator"] != "RBI" or not path.exists():
        return None
    m = re.search(rb"Withdrawn(\d{8})\.jpg", path.read_bytes())
    if not m:
        return None
    return datetime.strptime(m.group(1).decode(), "%d%m%Y").date().isoformat()


@lru_cache(maxsize=1)
def _load() -> tuple[dict, ...]:
    docs = json.loads(config.MANIFEST.read_text(encoding="utf-8"))
    by_id = {d["id"]: d for d in docs}
    for d in docs:
        d.setdefault("supersedes", [])
        d.setdefault("amends", [])
        d["superseded_by"] = []
        d["amended_by"] = []
        d["withdrawn"] = _withdrawn_on(d)
    for d in docs:
        for old in d["supersedes"]:
            by_id[old]["superseded_by"].append(d["id"])
        for old in d["amends"]:
            by_id[old]["amended_by"].append(d["id"])
    for d in docs:
        d["superseded_by"].sort(key=lambda i: by_id[i]["date"])
        d["amended_by"].sort(key=lambda i: by_id[i]["date"])
    return tuple(docs)


def load_manifest() -> list[dict]:
    return list(_load())


def doc_map() -> dict[str, dict]:
    return {d["id"]: d for d in _load()}


def is_outdated(doc: dict) -> bool:
    return bool(doc["superseded_by"] or doc["withdrawn"])


def latest_version(doc_id: str) -> str:
    """Follow superseded_by links to the newest circular in the chain."""
    docs = doc_map()
    seen = set()
    cur = doc_id
    while docs[cur]["superseded_by"] and cur not in seen:
        seen.add(cur)
        cur = docs[cur]["superseded_by"][-1]
    return cur


def lineage_warnings(doc_ids: list[str]) -> list[dict]:
    """Warnings for the circulars an answer cites."""
    docs = doc_map()
    out = []
    for did in dict.fromkeys(doc_ids):
        d = docs[did]
        if d["superseded_by"]:
            newest = latest_version(did)
            n = docs[newest]
            out.append({
                "kind": "superseded",
                "doc_id": did,
                "by": newest,
                "message": f"{d['short']} ({d['date']}) has been superseded by "
                           f"{n['short']} ({n['date']}). Check the newer circular before relying on it.",
            })
        elif d["withdrawn"]:
            out.append({
                "kind": "withdrawn",
                "doc_id": did,
                "by": None,
                "message": f"RBI's website marks {d['short']} as withdrawn (from {d['withdrawn']}). "
                           "Its contents were most likely folded into a newer consolidated direction.",
            })
        later = [a for a in d["amended_by"] if a not in doc_ids]
        if later:
            names = ", ".join(f"{docs[a]['short']} ({docs[a]['date']})" for a in later)
            out.append({
                "kind": "amended",
                "doc_id": did,
                "by": later,
                "message": f"{d['short']} has since been amended by {names}.",
            })
    return out
