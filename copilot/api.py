"""FastAPI app: the API plus a small web page.

Run:  uvicorn copilot.api:app --port 8010
"""
from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config
from .manifest import load_manifest

app = FastAPI(title="Circular Copilot", version="1.0")
app.mount("/raw", StaticFiles(directory=config.RAW), name="raw")


@lru_cache(maxsize=1)
def copilot():
    from .answer import Copilot
    return Copilot()


class AskIn(BaseModel):
    question: str


class CompareIn(BaseModel):
    old_id: str
    new_id: str


@app.get("/")
def home():
    return FileResponse(config.ROOT / "web" / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "mode": config.llm_mode(), "today": config.TODAY.isoformat()}


@app.get("/api/circulars")
def circulars():
    keep = ("id", "regulator", "short", "title", "date", "url", "topic",
            "supersedes", "superseded_by", "amends", "amended_by")
    return [{k: d[k] for k in keep} for d in sorted(load_manifest(), key=lambda d: d["date"], reverse=True)]


@app.post("/api/ask")
def ask(body: AskIn):
    q = body.question.strip()
    if not q:
        raise HTTPException(400, "empty question")
    return copilot().ask(q).to_dict()


@app.post("/api/compare")
def compare_route(body: CompareIn):
    from .compare import compare
    ids = {d["id"] for d in load_manifest()}
    if body.old_id not in ids or body.new_id not in ids:
        raise HTTPException(404, "unknown circular id")
    return compare(body.old_id, body.new_id, embedder=copilot().searcher.embedder)
