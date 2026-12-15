"""Score the copilot on evals/questions.jsonl.

Metrics (same definitions RAGAS uses, computed locally so they're free):

  faithfulness       share of answer sentences that the cited paragraph
                     actually supports. Checked with an NLI model
                     (does the cited text entail the sentence?).
  citation accuracy  share of citations that point at a circular a human
                     marked as a correct source for that question.
  source recall      share of questions where at least one citation is a
                     correct source.
  lineage            share of questions where every superseded or withdrawn
                     circular in the answer came with a warning (and questions
                     that need an old circular got one).
  refusals           share of out-of-scope questions the copilot declined.

Run:  python -m evals.run_eval              (offline answerer)
      python -m evals.run_eval --judge      (also ask Claude to judge faithfulness, needs a key)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from copilot import config  # noqa: E402
from copilot.answer import Copilot  # noqa: E402
from copilot.manifest import doc_map, is_outdated  # noqa: E402


class NLIJudge:
    def __init__(self):
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(config.NLI_MODEL)
        labels = {v.lower(): k for k, v in self.model.model.config.id2label.items()}
        self.ent = labels["entailment"]

    def supported(self, premise: str, claim: str) -> bool:
        # A small NLI model loses track over a 250-word premise, so (like SummaC)
        # slide a three-sentence window over the context and take the best window.
        sents = [s for s in re.split(r"(?<=[.;:])\s+", premise) if s.strip()]
        windows = [" ".join(sents[i:i + 3]) for i in range(max(1, len(sents) - 2))] or [premise]
        logits = self.model.predict([(w, claim) for w in windows])
        return bool((np.argmax(logits, axis=1) == self.ent).any())


class ClaudeJudge:
    """RAGAS-style: is this statement supported by the context? yes/no."""
    def __init__(self):
        import anthropic
        self.client = anthropic.Anthropic()

    def supported(self, premise: str, claim: str) -> bool:
        msg = self.client.messages.create(
            model=config.CLAUDE_MODEL, max_tokens=5,
            messages=[{"role": "user", "content":
                       f"Context:\n{premise}\n\nStatement:\n{claim}\n\n"
                       "Can the statement be directly inferred from the context? Answer yes or no."}])
        return msg.content[0].text.strip().lower().startswith("yes")


def claims(answer_text: str, shorts: list[str] = ()) -> list[tuple[str, list[int]]]:
    """Split an answer into (sentence, [cited numbers])."""
    out = []
    for line in answer_text.splitlines():
        line_refs = [int(n) for n in re.findall(r"\[(\d+)\]", line)]
        for sent in re.split(r"(?<=[.])\s+(?=[A-Z])", line):
            # a sentence without its own [n] leans on the citation at the end of its line
            refs = [int(n) for n in re.findall(r"\[(\d+)\]", sent)] or line_refs
            text = re.sub(r"\[\d+\]", "", sent).strip(" -•")
            for sh in shorts:  # drop the "Circular name: " prefix on "what changed" answers
                if text.startswith(sh + ": "):
                    text = text[len(sh) + 2:]
            if len(text.split()) >= 5 and not text.endswith(":"):
                out.append((text, refs))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--judge", action="store_true", help="use Claude as the faithfulness judge")
    ap.add_argument("--out", default=str(HERE / "results.json"))
    args = ap.parse_args()

    qs = [json.loads(l) for l in open(HERE / "questions.jsonl", encoding="utf-8") if l.strip()]
    bot = Copilot()
    judge = ClaudeJudge() if args.judge else NLIJudge()
    print(f"{len(qs)} questions, answerer={bot.mode}, judge={'claude' if args.judge else 'nli'}")

    docs = doc_map()
    rows = []
    t0 = time.time()
    for q in qs:
        a = bot.ask(q["question"])
        cited = [c.doc_id for c in a.citations]
        good = set(q.get("gold_docs", [])) | set(q.get("acceptable_docs", []))
        row = {"id": q["id"], "question": q["question"], "found": a.found, "cited": cited}

        if q.get("unanswerable"):
            row["refused"] = not a.found
        else:
            row["citation_precision"] = (sum(c in good for c in cited) / len(cited)) if cited else 0.0
            row["source_hit"] = any(c in q["gold_docs"] for c in cited)
            by_n = {c.n: c for c in a.citations}
            sup, total = 0, 0
            for text, refs in claims(a.text, [c.short for c in a.citations]):
                ctx = " ".join(by_n[n].quote for n in refs if n in by_n)
                # judge against the whole cited paragraph, not just the quoted sentence
                ctx_full = " ".join(_full_para(bot, by_n[n]) for n in refs if n in by_n) or ctx
                total += 1
                sup += bool(ctx_full) and judge.supported(ctx_full, text)
            row["faithfulness"] = sup / total if total else 0.0
            if "expect_warning" in q:
                # every cited circular that is superseded or withdrawn must carry a warning,
                # and questions that can only be answered from an old circular must get one
                warned = {w["doc_id"] for w in a.warnings if w["kind"] in ("superseded", "withdrawn")}
                outdated = {c for c in cited if is_outdated(docs[c])}
                row["lineage_ok"] = outdated <= warned and (bool(warned) or not q["expect_warning"])
        rows.append(row)
        flag = "" if row.get("source_hit", row.get("refused", True)) else "   <-- miss"
        print(f"  {q['id']:<6} {q['question'][:70]:<72}{flag}")

    def mean(key):
        v = [r[key] for r in rows if key in r]
        return (sum(v) / len(v), len(v)) if v else (0.0, 0)

    summary = {
        "answerer": bot.mode,
        "judge": "claude" if args.judge else config.NLI_MODEL,
        "questions": len(rows),
        "faithfulness": mean("faithfulness"),
        "citation_accuracy": mean("citation_precision"),
        "source_recall": mean("source_hit"),
        "lineage_warning_accuracy": mean("lineage_ok"),
        "refusal_rate_out_of_scope": mean("refused"),
        "seconds_per_question": round((time.time() - t0) / len(rows), 2),
    }
    print("\n" + "\n".join(f"{k:<28}{(f'{v[0]:.0%} (n={v[1]})' if isinstance(v, tuple) else v)}"
                           for k, v in summary.items()))
    Path(args.out).write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")


_PARA_CACHE: dict[str, str] = {}


def _full_para(bot: Copilot, cite) -> str:
    if not _PARA_CACHE:
        for c in bot.searcher.chunks:
            _PARA_CACHE[f"{c['doc_id']}|{c['para']}|{c['text'][:60]}"] = c["text"]
    for key, text in _PARA_CACHE.items():
        if key.startswith(f"{cite.doc_id}|{cite.para}|") and cite.quote[:40] in text:
            return text
    return cite.quote


if __name__ == "__main__":
    main()
