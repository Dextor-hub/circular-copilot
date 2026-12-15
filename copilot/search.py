"""Hybrid retrieval: BM25 + dense, fused with RRF, then a cross-encoder rerank.

Why both: circular questions are full of exact tokens ("FOIR", "CKYCR",
"para 104A", "HO/38/14") that BM25 nails and embeddings blur, plus loose
phrasing ("rules for money mule accounts") that only the embeddings catch.
"""
from __future__ import annotations

import json
import pickle
import re
from dataclasses import dataclass, field

import numpy as np

from . import config
from .index import chunk_text, tokenize
from .manifest import doc_map, is_outdated

RRF_K = 60
POOL = 60          # candidates from each retriever
RERANK_TOP = 40    # how many fused candidates the cross-encoder looks at

# People ask in acronyms; circular titles spell things out. The reranker can't
# tell that "KYC" and "Know Your Customer" are the same thing, so spell them out.
ACRONYMS = {
    "KYC": "Know Your Customer", "CKYCR": "Central KYC Records Registry", "AML": "anti-money laundering",
    "FPI": "Foreign Portfolio Investor", "PROI": "Person Resident Outside India", "KRA": "KYC Registration Agency",
    "MII": "Market Infrastructure Institution", "DLG": "Default Loss Guarantee", "IO": "Internal Ombudsman",
    "RA": "Research Analyst", "IA": "Investment Adviser", "NBFC": "non-banking financial company",
    "AFA": "additional factor of authentication", "PSO": "payment system operator",
}


def expand(q: str) -> str:
    extra = [v for k, v in ACRONYMS.items() if re.search(rf"\b{k}s?\b", q) and v.lower() not in q.lower()]
    return q + (" (" + "; ".join(extra) + ")" if extra else "")

CHANGE_WORDS = re.compile(r"\b(chang\w*|new|amend\w*|updat\w*|revis\w*|latest|recent\w*|introduc\w*)\b", re.I)
HISTORY_WORDS = re.compile(r"\b(earlier|previous\w*|old(er)?|before|used to|superseded|repealed|history)\b", re.I)


@dataclass
class QueryIntent:
    year: int | None = None
    regulator: str | None = None
    wants_changes: bool = False
    historical: bool = False
    notes: list[str] = field(default_factory=list)


def read_intent(q: str) -> QueryIntent:
    it = QueryIntent()
    ql = q.lower()
    if "this year" in ql:
        it.year = config.TODAY.year
    elif "last year" in ql:
        it.year = config.TODAY.year - 1
    else:
        m = re.search(r"\b(?:in|during|of|for)\s+(20[12]\d)\b", ql)
        if m:
            it.year = int(m.group(1))
    if re.search(r"\brbi\b|reserve bank", ql):
        it.regulator = "RBI"
    elif re.search(r"\bsebi\b", ql):
        it.regulator = "SEBI"
    it.wants_changes = bool(CHANGE_WORDS.search(q))
    it.historical = bool(HISTORY_WORDS.search(q))
    if it.year:
        it.notes.append(f"only circulars dated {it.year}")
    if it.regulator:
        it.notes.append(f"only {it.regulator}")
    return it


@dataclass
class Hit:
    chunk: dict
    doc: dict
    score: float

    @property
    def label(self) -> str:
        bits = [self.doc["short"]]
        if self.chunk["para"]:
            bits.append(f"para {self.chunk['para']}")
        if self.chunk["page"]:
            bits.append(f"p. {self.chunk['page']}")
        return ", ".join(bits)


class Searcher:
    def __init__(self):
        from qdrant_client import QdrantClient
        from sentence_transformers import CrossEncoder, SentenceTransformer

        idx = config.INDEX
        self.chunks = [json.loads(l) for l in open(idx / "chunks.jsonl", encoding="utf-8")]
        with open(idx / "bm25.pkl", "rb") as f:
            self.bm25 = pickle.load(f)
        self.docs = doc_map()
        self.qdrant = QdrantClient(path=str(idx / "qdrant"))
        self.embedder = SentenceTransformer(config.EMBED_MODEL)
        self.reranker = CrossEncoder(config.RERANK_MODEL)
        self.doc_year = np.array([int(self.docs[c["doc_id"]]["date"][:4]) for c in self.chunks])

    # bge wants this prefix on queries (not on passages)
    def _dense(self, q: str) -> list[int]:
        v = self.embedder.encode("Represent this sentence for searching relevant passages: " + q,
                                 normalize_embeddings=True)
        res = self.qdrant.query_points(config.COLLECTION, query=v.tolist(), limit=POOL)
        return [p.id for p in res.points]

    def _sparse(self, q: str) -> list[int]:
        scores = self.bm25.get_scores(tokenize(q))
        return list(np.argsort(-scores)[:POOL])

    def search(self, q: str, k: int = 6, intent: QueryIntent | None = None,
               only_docs: list[str] | None = None) -> list[Hit]:
        intent = intent or read_intent(q)
        q = expand(q)

        fused: dict[int, float] = {}
        for ranking in (self._sparse(q), self._dense(q)):
            for rank, i in enumerate(ranking):
                fused[int(i)] = fused.get(int(i), 0.0) + 1.0 / (RRF_K + rank)

        def allowed(i: int) -> bool:
            c = self.chunks[i]
            d = self.docs[c["doc_id"]]
            if only_docs and c["doc_id"] not in only_docs:
                return False
            if intent.regulator and d["regulator"] != intent.regulator:
                return False
            if intent.year and self.doc_year[i] != intent.year:
                return False
            return True

        cands = [i for i in sorted(fused, key=fused.get, reverse=True) if allowed(i)]
        if intent.year and not cands:
            # a year filter that leaves nothing is worse than no filter
            intent.notes.append(f"nothing dated {intent.year}, searched all years")
            intent.year = None
            cands = [i for i in sorted(fused, key=fused.get, reverse=True) if allowed(i)]
        if intent.wants_changes:
            # A vague "what changed" question rarely shares words with the amendment
            # that answers it ("in para 5, the words ... shall be substituted"), so
            # amendment paragraphs get half the rerank slots whatever their first-stage rank.
            amend = [i for i in range(len(self.chunks)) if allowed(i)
                     and (self.docs[self.chunks[i]["doc_id"]]["amends"] or self.docs[self.chunks[i]["doc_id"]]["supersedes"])]
            amend.sort(key=lambda i: fused.get(i, 0.0), reverse=True)
            half = RERANK_TOP // 2
            cands = list(dict.fromkeys(cands[:half] + amend[:half] + cands[half:]))
        cands = cands[:RERANK_TOP]
        if not cands:
            return []

        pairs = [(q, chunk_text(self.docs[self.chunks[i]["doc_id"]], self.chunks[i])) for i in cands]
        scores = self.reranker.predict(pairs)

        hits = []
        for i, s in zip(cands, scores):
            c = self.chunks[i]
            d = self.docs[c["doc_id"]]
            s = float(s)
            if is_outdated(d) and not intent.historical:
                s -= 3.0  # still findable, but the live circular should win
            if intent.wants_changes and (d["amends"] or d["supersedes"]):
                s += 1.0  # "what changed" is literally what amendments are for
            hits.append(Hit(c, d, s))
        hits.sort(key=lambda h: h.score, reverse=True)

        # at most 3 paragraphs from any one circular, so a 200-page master
        # circular can't crowd out the short amendment that actually answers it
        out, per_doc = [], {}
        for h in hits:
            n = per_doc.get(h.doc["id"], 0)
            if n < 3:
                out.append(h)
                per_doc[h.doc["id"]] = n + 1
            if len(out) == k:
                break
        return out
