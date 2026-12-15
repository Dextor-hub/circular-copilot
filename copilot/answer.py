"""Question in, cited answer out.

Two answerers share the same retrieval and the same citation format:

* offline (default): extractive. Picks the sentences from the top paragraphs
  that best answer the question and quotes them with their source. It can't
  paraphrase, but it also can't make anything up, and it needs no API key.
* claude: writes a proper answer from the same numbered sources and must put
  a [n] after every claim. We check the [n]s afterwards and drop any that
  point at a source we didn't give it.
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field, asdict

from . import config
from .manifest import lineage_warnings
from .search import Hit, Searcher, read_intent

# below this rerank score the best paragraph is usually unrelated
NOT_FOUND_SCORE = -6.0
SENT_SPLIT = re.compile(r"(?<=[.;:])\s+(?=[A-Z(\"“])")
CHANGE_VERBS = re.compile(r"\b(amend|substitut|insert|revis|decided|dispense|increas|replac|introduc|omit|shall now|has been changed)", re.I)
LETTERHEAD = re.compile(r"RBI/\d{4}-\d{2}/\d+|SEBI/HO/|\bDear Sir|\bMadam\b|All (Commercial|Scheduled) Banks")
ABBREV_END = re.compile(r"\b(No|Rs|para|Para|viz|i\.e|e\.g|Sr|Dr|Ltd|Co|vs|sub-para)\.$")


@dataclass
class Citation:
    n: int
    doc_id: str
    short: str
    regulator: str
    date: str
    para: str
    page: int | None
    quote: str
    link: str
    source_url: str


@dataclass
class Answer:
    question: str
    mode: str
    text: str
    citations: list[Citation] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    found: bool = True

    def to_dict(self):
        return asdict(self)


def _link(hit: Hit) -> str:
    """A link that lands on the cited paragraph, not just the document."""
    d, c = hit.doc, hit.chunk
    if d["file"].endswith(".pdf"):
        return f"/raw/{d['file']}#page={c['page'] or 1}"
    # Chrome/Edge text fragments scroll straight to the paragraph on rbi.org.in
    words = re.sub(r"^[\d.()\sA-Za-z]{0,6}\s", "", c["text"]).split()[:8]
    frag = urllib.parse.quote(" ".join(words))
    return f"{d['url']}#:~:text={frag}"


def _sentences(text: str) -> list[str]:
    parts, buf = [], ""
    for piece in SENT_SPLIT.split(text):
        buf = f"{buf} {piece}".strip() if buf else piece
        if ABBREV_END.search(buf):
            continue
        parts.append(buf)
        buf = ""
    if buf:
        parts.append(buf)
    return [p for p in parts if len(p.split()) >= 6]


def _cite(n: int, hit: Hit, quote: str) -> Citation:
    d, c = hit.doc, hit.chunk
    return Citation(n, d["id"], d["short"], d["regulator"], d["date"], c["para"], c["page"],
                    quote, _link(hit), d["url"])


class Copilot:
    def __init__(self, searcher: Searcher | None = None, mode: str | None = None):
        self.searcher = searcher or Searcher()
        self.mode = mode or config.llm_mode()
        self._claude = None

    # ---------------------------------------------------------------- public
    def ask(self, question: str, k: int = 6) -> Answer:
        intent = read_intent(question)
        hits = self.searcher.search(question, k=k, intent=intent)
        if not hits or hits[0].score < NOT_FOUND_SCORE:
            return Answer(question, self.mode,
                          "I couldn't find this in the circulars I have indexed, so I won't guess.",
                          notes=intent.notes, found=False)
        if self.mode == "claude":
            ans = self._claude_answer(question, hits)
        else:
            ans = self._extractive_answer(question, hits, intent.wants_changes)
        ans.notes = intent.notes
        if ans.found:
            ans.warnings = lineage_warnings([c.doc_id for c in ans.citations])
        return ans

    # --------------------------------------------------------------- offline
    def _extractive_answer(self, question: str, hits: list[Hit], changes: bool) -> Answer:
        rer = self.searcher.reranker
        cands = []  # (score, hit_rank, sentence)
        seen_docs = set()
        for rank, h in enumerate(hits[:6]):
            # for "what changed" questions, one sentence per circular reads better than
            # three sentences from the same one
            if changes and h.doc["id"] in seen_docs:
                continue
            seen_docs.add(h.doc["id"])
            sents = _sentences(h.chunk["text"]) or [h.chunk["text"]]
            # the letterhead (reference number, date, addressee) is never the answer
            body = [x for x in sents if not LETTERHEAD.search(x) and len(x.split()) <= 90]
            sents = body or sents
            scores = rer.predict([(question, s) for s in sents])
            if changes:
                scores = [sc + (1.5 if CHANGE_VERBS.search(s) else 0.0) for sc, s in zip(scores, sents)]
            best = max(range(len(sents)), key=lambda i: scores[i])
            cands.append((float(scores[best]) + (h.score - hits[0].score) * 0.3, rank, sents[best]))

        picked = sorted(cands, reverse=True)[: 5 if changes else 4]
        top = picked[0][0]
        if not changes:
            picked = [p for p in picked if p[0] >= top - 4.0]
        picked.sort(key=lambda p: p[1])  # keep retrieval order so the best source is [1]

        lines, cites = [], []
        for n, (_, rank, sent) in enumerate(picked, start=1):
            h = hits[rank]
            cites.append(_cite(n, h, sent))
            prefix = f"{h.doc['short']}: " if changes else ""
            lines.append(f"- {prefix}{sent} [{n}]")
        head = "Here is what the circulars say changed:" if changes else "From the circulars:"
        return Answer(question, "offline", head + "\n" + "\n".join(lines), cites)

    # ---------------------------------------------------------------- claude
    def _claude_answer(self, question: str, hits: list[Hit]) -> Answer:
        import anthropic

        if self._claude is None:
            self._claude = anthropic.Anthropic()
        sources = "\n\n".join(
            f"[{n}] {h.doc['regulator']} | {h.doc['title']} | dated {h.doc['date']} | "
            f"para {h.chunk['para'] or 'n/a'}"
            + (" | SUPERSEDED OR WITHDRAWN" if (h.doc["superseded_by"] or h.doc["withdrawn"]) else "")
            + f"\n{h.chunk['text']}"
            for n, h in enumerate(hits, start=1)
        )
        system = (
            "You answer compliance questions about Indian financial regulation using ONLY the "
            "numbered sources given. Put a citation like [2] right after every sentence that "
            "states a rule, number, date or obligation. Never cite a source that doesn't say it. "
            "Prefer the most recent circular when sources disagree and say that the older one was "
            "replaced. If the sources don't answer the question, reply with exactly NOT_FOUND. "
            f"Today's date is {config.TODAY.isoformat()}. Keep it under 180 words, plain sentences "
            "or short bullets."
        )
        msg = self._claude.messages.create(
            model=config.CLAUDE_MODEL,
            max_tokens=700,
            system=system,
            messages=[{"role": "user", "content": f"Sources:\n\n{sources}\n\nQuestion: {question}"}],
        )
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        if text.startswith("NOT_FOUND"):
            return Answer(question, "claude",
                          "I couldn't find this in the circulars I have indexed, so I won't guess.",
                          found=False)

        used = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text)})
        valid = [n for n in used if 1 <= n <= len(hits)]
        for bad in set(used) - set(valid):
            text = text.replace(f"[{bad}]", "")
        # renumber so citations read [1], [2], ... in the order shown
        remap = {old: new for new, old in enumerate(valid, start=1)}
        text = re.sub(r"\[(\d+)\]", lambda m: f"[{remap.get(int(m.group(1)), m.group(1))}]", text)
        cites = [_cite(remap[n], hits[n - 1], hits[n - 1].chunk["text"]) for n in valid]
        return Answer(question, "claude", text, cites)
