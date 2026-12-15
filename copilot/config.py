"""Paths, model names and a couple of knobs. Everything else reads from here."""
import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"              # downloaded PDFs and HTML pages
INDEX = DATA / "index"          # chunks, BM25 and the Qdrant collection
MANIFEST = DATA / "manifest.json"

# Small models that run fine on a laptop CPU.
EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
RERANK_MODEL = os.getenv("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
NLI_MODEL = os.getenv("NLI_MODEL", "cross-encoder/nli-deberta-v3-xsmall")

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")

# "This year" in a question means the year of TODAY. Overridable so the eval
# set keeps giving the same answers next year.
TODAY = date.fromisoformat(os.getenv("COPILOT_TODAY", date.today().isoformat()))

COLLECTION = "circulars"


def llm_mode() -> str:
    """'claude' if a key is set (or forced), otherwise the offline extractive answerer."""
    forced = os.getenv("COPILOT_LLM")
    if forced:
        return forced
    return "claude" if os.getenv("ANTHROPIC_API_KEY") else "offline"
