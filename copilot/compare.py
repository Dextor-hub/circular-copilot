"""Compare two circulars paragraph by paragraph.

Paragraph numbers move around between versions (a new para 4 pushes every
later number down), so matching by number is useless. Instead each paragraph
in the newer circular is matched to the most similar paragraph in the older
one by embedding similarity, and then diffed word by word.
"""
from __future__ import annotations

import difflib
import html
import re

import numpy as np

from . import config
from .manifest import doc_map
from .parse import parse

SAME = 0.985      # cosine above this and near-identical text: unchanged
MATCH = 0.82      # below this there's no counterpart: added / removed


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"^\S+\s", "", t)).strip().lower()


def word_diff(old: str, new: str) -> str:
    """HTML with <del> and <ins> around the words that changed."""
    a, b = old.split(), new.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(html.escape(" ".join(a[i1:i2])))
        if op in ("delete", "replace"):
            out.append(f"<del>{html.escape(' '.join(a[i1:i2]))}</del>")
        if op in ("insert", "replace"):
            out.append(f"<ins>{html.escape(' '.join(b[j1:j2]))}</ins>")
    return " ".join(out)


def compare(old_id: str, new_id: str, embedder=None) -> dict:
    docs = doc_map()
    old_doc, new_doc = docs[old_id], docs[new_id]
    if old_doc["date"] > new_doc["date"]:
        old_doc, new_doc = new_doc, old_doc
    old = parse(old_doc, config.RAW)
    new = parse(new_doc, config.RAW)

    if embedder is None:
        from sentence_transformers import SentenceTransformer
        embedder = SentenceTransformer(config.EMBED_MODEL)
    eo = embedder.encode([p.text for p in old], normalize_embeddings=True)
    en = embedder.encode([p.text for p in new], normalize_embeddings=True)
    sim = en @ eo.T  # new x old

    changes, used_old = [], set()
    for j, p in enumerate(new):
        i = int(np.argmax(sim[j])) if len(old) else -1
        s = float(sim[j, i]) if i >= 0 else 0.0
        if s < MATCH:
            changes.append({"type": "added", "new_para": p.para, "text": p.text})
            continue
        used_old.add(i)
        ratio = difflib.SequenceMatcher(None, _norm(old[i].text), _norm(p.text)).ratio()
        if s >= SAME and ratio > 0.97:
            continue
        changes.append({"type": "modified", "old_para": old[i].para, "new_para": p.para,
                        "similarity": round(s, 3), "diff_html": word_diff(old[i].text, p.text)})
    for i, p in enumerate(old):
        if i not in used_old and (not len(new) or float(sim[:, i].max()) < MATCH):
            changes.append({"type": "removed", "old_para": p.para, "text": p.text})

    counts = {t: sum(c["type"] == t for c in changes) for t in ("added", "modified", "removed")}
    return {
        "old": {k: old_doc[k] for k in ("id", "short", "date")} | {"paragraphs": len(old)},
        "new": {k: new_doc[k] for k in ("id", "short", "date")} | {"paragraphs": len(new)},
        "counts": counts,
        "changes": changes,
    }
