# Circular Copilot

Ask a question about RBI or SEBI rules and get an answer that cites the exact circular and paragraph. If the circular it found has since been replaced, it tells you.

A compliance analyst's real problem isn't finding a circular. It's knowing whether the one they found is still the rule. RBI and SEBI never take old circulars down. The 2016 KYC Master Direction is still on the RBI website, word for word, even though RBI repealed it in November 2025. A search engine (or a chatbot) will happily quote it to you.

So this project does three things:

1. **Cites everything.** Every sentence in an answer points to a circular, a paragraph number and, for PDFs, a page. Click the citation and you land on that paragraph.
2. **Knows what replaced what.** Each circular in the corpus records what it supersedes or amends. If an answer leans on an old circular, you get a warning naming the newer one.
3. **Understands "this year".** "What changed in KYC rules this year?" only searches circulars dated this year, and ranks amendments first.

![Asking what changed in KYC rules this year](docs/images/ask-kyc-this-year.png)

## What's in it

50 public circulars, all fetched from the regulators' own websites by `python -m copilot.download`:

| | Count | Examples |
|---|---|---|
| RBI | 31 | KYC Master Direction 2016 and its 8 amendments, the November 2025 KYC Directions that replaced them, the 2026 money mule amendment, Digital Lending 2022 and 2025, Fraud Risk Management 2024 and 2026, Internal Ombudsman 2023 and 2026, RBI's December 2026 AI guidance |
| SEBI | 19 | KYC Master Circular 2023, the November 2026 KRA on-boarding circular, KYC for NRIs and FPIs, Investment Adviser and Research Analyst master circulars (2025 and 2026), MII disaster recovery |

The corpus was picked so that it has real version chains in it: a master direction, its amendments, the consolidated direction that repealed all of them, and amendments to that.

## How it works

```mermaid
flowchart LR
    Q[Question] --> I[Read intent<br/>year, regulator,<br/>'what changed?']
    I --> B[BM25]
    I --> D[bge-small embeddings<br/>in Qdrant]
    B --> F[Fuse with RRF]
    D --> F
    F --> R[Cross-encoder rerank<br/>demote superseded circulars]
    R --> A{Answerer}
    A -->|no API key| X[Extractive:<br/>quotes the best sentences]
    A -->|ANTHROPIC_API_KEY| C[Claude writes the answer<br/>with a citation on every claim]
    X --> L[Lineage check<br/>superseded / amended / withdrawn]
    C --> L
    L --> O[Answer + clickable citations + warnings]
```

**Parsing keeps paragraph numbers.** SEBI circulars are PDFs, parsed with PyMuPDF. RBI publishes every notification as a web page with the same text, which is cleaner to parse than its PDF (and the PDF copies sit behind a bot check). Either way the parser splits on the regulator's own numbering, `68.` then `(1)`, `(2)` or `3.1.3.`, so a chunk is a paragraph and its citation reads "para 68(3)", not "chunk 1412".

**Two retrievers, because compliance questions have two kinds of words.** Exact tokens like `CKYCR`, `FOIR` or `para 104A` are what BM25 is good at and what embeddings blur. Loose phrasing like "rules for mule accounts" is the opposite. Both run, their rankings are merged with reciprocal rank fusion, and a cross-encoder reranks the top 40.

**Version awareness lives in data, not in the prompt.** [`scripts/make_manifest.py`](scripts/make_manifest.py) lists every circular with what it `supersedes` and `amends`. I set those links by reading each circular's repeal section (RBI's consolidated directions have one, SEBI master circulars list what they rescind). On top of that, RBI stamps a "Withdrawn" watermark on pages it has withdrawn, and the image file name carries the date, so the loader picks that up too. Superseded and withdrawn circulars still get searched, they just rank lower, and any answer that uses one carries a warning.

![An answer that leans on a superseded circular gets flagged](docs/images/ask-superseded.png)

**Acronyms are spelled out before reranking.** People ask about "KYC"; RBI's titles say "Know Your Customer". The reranker doesn't know those are the same, so a short list of regulatory acronyms gets expanded in the query. For "what changed?" questions, half the rerank slots also go to amendment circulars, because the paragraph that answers it ("in para 5, the words ... shall be substituted") rarely shares words with the question.

**Clickable citations.** PDF citations open the local copy at the right page (`#page=7`). RBI citations open the RBI page with a text fragment (`#:~:text=...`), so Chrome and Edge scroll straight to the cited paragraph and highlight it.

### Two ways to answer

| | Offline (default) | Claude |
|---|---|---|
| Needs | nothing | `ANTHROPIC_API_KEY` |
| How | Picks the sentences from the top paragraphs that best answer the question (cross-encoder on each sentence) and quotes them | Gets the top 6 paragraphs as numbered sources and must put `[n]` after every claim |
| Can it make things up? | No, it only quotes | It can try. Citations to sources it wasn't given are stripped, and the eval checks every sentence against what it cites |

## Compare two circulars

Pick any two circulars and see what changed, paragraph by paragraph. Paragraph numbers shift between versions, so paragraphs are matched by meaning (embedding similarity) and then diffed word by word.

![Comparing the 2025 and 2026 Investment Adviser master circulars](docs/images/compare.png)

## Evaluation

30 hand-written questions in [`evals/questions.jsonl`](evals/questions.jsonl), each with the circular(s) that correctly answer it. 27 are answerable (6 of them can only be answered from a circular that's since been replaced or withdrawn) and 3 are out of scope ("what's the repo rate?").

The metrics follow RAGAS's definitions but run locally, so the eval is free:

- **Faithfulness**: share of answer sentences that the cited paragraph actually supports, judged by an NLI model (`nli-deberta-v3-xsmall`). `--judge` swaps in Claude as the judge.
- **Citation accuracy**: share of citations that point at a correct circular for that question.
- **Source recall**: share of questions where at least one citation is a correct circular.
- **Lineage**: share of questions where every superseded or withdrawn circular in the answer carried a warning.
- **Refusals**: share of out-of-scope questions the copilot declined to answer.

| Metric (offline answerer, NLI judge) | Score |
|---|---|
| Faithfulness | 90% |
| Citation accuracy | 77% |
| Source recall | 100% (27/27) |
| Lineage warnings correct | 100% (27/27) |
| Out-of-scope refusals | 2 / 3 |
| Time per question (CPU, i3 laptop) | about 11 s |

What these numbers do and don't say:

- The offline answerer is **extractive**: every sentence is lifted from the cited paragraph. So faithfulness should be close to 100% by construction, and the 10% gap is mostly the small NLI judge failing to see entailment in long legal sentences. Read it as a check that citations point at the right paragraph, not as evidence of good generation. The judge looks at three-sentence windows of the cited paragraph and takes the best one (the SummaC approach), because over a whole 250-word paragraph the xsmall model missed sentences copied word for word.
- Citation accuracy is lower than recall because answers often cite a second, related circular (an older version, or an amendment) next to the right one. Those extra citations come with a superseded or amended warning, so they're useful context, but the metric counts them as wrong.
- The one refusal miss is "What is the GST rate on stock broking services?". GST shows up in the KYC directions (verifying a GST number) and the advisers' fee rules, so the reranker scores that paragraph above the not-found threshold. I left the threshold where it was rather than tune it on the eval set.
- I haven't run the Claude answerer or the Claude judge here (no API key on this machine). `python -m evals.run_eval --judge` with `COPILOT_LLM=claude` does both.

Full per-question output is in [`evals/results.json`](evals/results.json).

## Run it

```bash
pip install -r requirements.txt
python -m copilot.download      # fetches the 50 circulars into data/raw (about 2 minutes)
python -m copilot.index         # parses, embeds, builds the Qdrant + BM25 index
uvicorn copilot.api:app --port 8010
```

Open http://localhost:8010. To use Claude for answers, put `ANTHROPIC_API_KEY` in your environment (see `.env.example`); everything else stays the same.

```bash
python -m evals.run_eval        # the numbers above
pytest                          # parser, lineage and intent tests
```

### API

```bash
curl -X POST localhost:8010/api/ask -H "Content-Type: application/json" \
     -d '{"question": "When can a bank put a debit hold on a money mule account?"}'
```

Returns the answer, a list of citations (`doc_id`, `para`, `page`, `quote`, `link`) and any lineage warnings. `/api/compare` takes `old_id` and `new_id`; `/api/circulars` lists the corpus with its supersession links.

## Project layout

```
copilot/
  download.py    fetches circulars listed in data/manifest.json
  parse.py       PDF and RBI web page -> numbered paragraphs
  manifest.py    supersedes / amends / withdrawn, and the warnings
  index.py       BM25 + bge-small embeddings into Qdrant (local mode)
  search.py      intent, hybrid retrieval, RRF, rerank
  answer.py      offline extractive answerer and the Claude answerer
  compare.py     paragraph-matched diff of two circulars
  api.py         FastAPI app
web/index.html   the UI
scripts/make_manifest.py   the corpus and its version links
evals/           30 questions and the scorer
```

## Limits

- The corpus is 50 circulars, not all of them. Questions outside it get "I couldn't find this", which is the point, but it also means an older circular can be the newest one *in the corpus*.
- Supersession links are hand-set for the circulars here. The RBI withdrawn watermark catches more, but SEBI has no equivalent.
- The offline answerer quotes, so its answers read like excerpts. Claude's read better.
- Tables inside circulars (fee schedules, annex lists) come through as flattened text.

## Resume line

> Built a RAG copilot over 50 RBI/SEBI circulars (PyMuPDF, BM25 + bge embeddings in Qdrant, cross-encoder reranking, FastAPI) that cites the exact circular and paragraph for every claim and warns when a cited circular has been superseded; reached 100% source recall, 100% correct supersession warnings and 90% NLI-judged faithfulness on a 30-question eval.
