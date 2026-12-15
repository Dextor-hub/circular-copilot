"""Build the search index: paragraphs -> BM25 + bge embeddings in Qdrant.

Run:  python -m copilot.index
"""
from __future__ import annotations

import json
import pickle
import re
import time

from . import config
from .manifest import load_manifest
from .parse import parse

TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*")
STOP = set("""a an and are as at be by for from has have in is it its of on or shall
that the this to was were which with will under such any all other""".split())


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


def chunk_text(doc: dict, para: dict) -> str:
    """What actually gets embedded. Prefixing the circular title helps the
    dense model a lot: a paragraph saying 'the said Directions' means nothing
    on its own."""
    return f"{doc['title']} ({doc['date'][:4]}). Para {para['para'] or '-'}: {para['text']}"


def build():
    from qdrant_client import QdrantClient, models
    from rank_bm25 import BM25Okapi
    from sentence_transformers import SentenceTransformer

    t0 = time.time()
    docs = load_manifest()
    chunks = []
    for doc in docs:
        path = config.RAW / doc["file"]
        if not path.exists():
            print(f"  missing {doc['file']}, run python -m copilot.download first")
            continue
        paras = parse(doc, config.RAW)
        for i, p in enumerate(paras):
            d = p.to_dict()
            d["chunk_id"] = f"{doc['id']}#{i}"
            d["n"] = len(chunks)
            chunks.append(d)
        print(f"  {doc['id']:<32} {len(paras):>4} paragraphs")

    config.INDEX.mkdir(parents=True, exist_ok=True)
    by_id = {d["id"]: d for d in docs}
    texts = [chunk_text(by_id[c["doc_id"]], c) for c in chunks]

    with open(config.INDEX / "chunks.jsonl", "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    bm25 = BM25Okapi([tokenize(t) for t in texts])
    with open(config.INDEX / "bm25.pkl", "wb") as f:
        pickle.dump(bm25, f)

    print(f"embedding {len(texts)} chunks with {config.EMBED_MODEL} ...")
    model = SentenceTransformer(config.EMBED_MODEL)
    model.max_seq_length = 256  # paragraphs are capped near this anyway; halves the time on a laptop CPU
    vecs = model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=True)

    client = QdrantClient(path=str(config.INDEX / "qdrant"))
    if client.collection_exists(config.COLLECTION):
        client.delete_collection(config.COLLECTION)
    client.create_collection(
        config.COLLECTION,
        vectors_config=models.VectorParams(size=vecs.shape[1], distance=models.Distance.COSINE),
    )
    client.upload_points(
        config.COLLECTION,
        points=[
            models.PointStruct(id=c["n"], vector=v.tolist(),
                               payload={"doc_id": c["doc_id"], "para": c["para"]})
            for c, v in zip(chunks, vecs)
        ],
        batch_size=256,
    )
    client.close()
    print(f"done: {len(docs)} circulars, {len(chunks)} chunks in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    build()
