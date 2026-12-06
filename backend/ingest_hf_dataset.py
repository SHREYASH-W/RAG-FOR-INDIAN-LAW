"""
Download and ingest the Prarabdha/indian-legal-data-sft1.1 HuggingFace dataset
into the existing ChromaDB collection.

Schema: context (str), question (str), response (str)
Rows ingested: first MAX_ROWS from the train split.

Steps:
1. Stream MAX_ROWS rows from HuggingFace and save as JSON in backend/data/.
2. Chunk each record (context + question + response combined).
3. Add chunks to the existing ChromaDB collection — skips if already ingested.
"""

import json
import logging
from pathlib import Path

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from datasets import load_dataset

from config import CHROMA_DIR, DATA_DIR, COLLECTION_NAME, CHUNK_SIZE, CHUNK_OVERLAP
from chunker import chunk_text, file_hash

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(name)-18s │ %(levelname)-5s │ %(message)s",
)
logger = logging.getLogger(__name__)

DATASET_ID   = "Prarabdha/indian-legal-data-sft1.1"
MAX_ROWS     = 50_000
OUTPUT_FILE  = DATA_DIR / "indian_legal_sft1.1.json"
ACT_NAME     = "Indian Legal SFT Dataset (Prarabdha v1.1)"
BATCH_SIZE   = 200


# ── 1. Download ────────────────────────────────────────────────

def download_dataset() -> Path:
    if OUTPUT_FILE.exists():
        logger.info("Dataset file already exists at %s — skipping download.", OUTPUT_FILE)
        return OUTPUT_FILE

    logger.info("Streaming first %d rows from %s ...", MAX_ROWS, DATASET_ID)
    # streaming=True avoids downloading the full 1.51 GB up front
    ds = load_dataset(DATASET_ID, split="train", streaming=True)

    records = []
    for i, row in enumerate(ds):
        if i >= MAX_ROWS:
            break
        records.append({
            "context":  row.get("context", ""),
            "question": row.get("question", ""),
            "response": row.get("response", ""),
        })
        if (i + 1) % 5000 == 0:
            logger.info("  Streamed %d rows...", i + 1)

    logger.info("Total records collected: %d", len(records))

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

    logger.info("Saved to %s", OUTPUT_FILE)
    return OUTPUT_FILE


# ── 2. Chunk ───────────────────────────────────────────────────

def build_chunks(filepath: Path) -> list[dict]:
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    all_chunks = []
    for i, item in enumerate(data, start=1):
        # Build a coherent text block: legal context, then Q&A
        parts = []
        ctx = (item.get("context") or "").strip()
        q   = (item.get("question") or "").strip()
        r   = (item.get("response") or "").strip()

        if ctx:
            parts.append(ctx)
        if q and r:
            parts.append(f"Q: {q}\nA: {r}")
        elif q:
            parts.append(f"Q: {q}")
        elif r:
            parts.append(r)

        if not parts:
            continue

        combined = "\n\n".join(parts)
        chunks = chunk_text(
            text=combined,
            source=filepath.name,
            page=i,
            act_name=ACT_NAME,
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
        )
        all_chunks.extend(chunks)

        if i % 10000 == 0:
            logger.info("  Chunked %d records so far...", i)

    logger.info("Built %d chunks from %d records", len(all_chunks), len(data))
    return all_chunks


# ── 3. Ingest ──────────────────────────────────────────────────

def ingest(filepath: Path, collection) -> int:
    md5 = file_hash(filepath)

    # Resume-safe: skip if already ingested
    existing = collection.get(where={"pdf_hash": md5}, limit=1)
    if existing["ids"]:
        logger.info("SKIP — %s already ingested (hash %s)", filepath.name, md5)
        return 0

    chunks = build_chunks(filepath)
    if not chunks:
        logger.warning("No chunks produced — nothing to ingest.")
        return 0

    docs, metas, ids = [], [], []
    for idx, c in enumerate(chunks):
        ids.append(f"{md5}_{idx}")
        docs.append(c["text"])
        meta = {
            "source":   c.get("source", filepath.name),
            "act_name": c.get("act_name", ACT_NAME),
            "page":     int(c.get("page") or 0),
            "pdf_hash": md5,
        }
        for key in ("part", "chapter", "article", "section"):
            if c.get(key):
                meta[key] = str(c[key])
        metas.append(meta)

    added = 0
    num_batches = (len(ids) + BATCH_SIZE - 1) // BATCH_SIZE
    for b, start in enumerate(range(0, len(ids), BATCH_SIZE), start=1):
        sl = slice(start, start + BATCH_SIZE)
        collection.add(
            ids=ids[sl],
            documents=docs[sl],
            metadatas=metas[sl],
        )
        added += len(ids[sl])
        logger.info("  batch %d/%d  (+%d, total so far: %d)", b, num_batches, len(ids[sl]), added)

    logger.info("DONE — %d chunks added from %s", added, filepath.name)
    return added


# ── Main ───────────────────────────────────────────────────────

def main():
    filepath = download_dataset()

    logger.info("Connecting to ChromaDB at %s ...", CHROMA_DIR)
    ef = DefaultEmbeddingFunction()
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=ef,
        metadata={"hnsw:space": "cosine"},
    )
    before = collection.count()
    logger.info("Collection '%s' has %d chunks before ingestion.", COLLECTION_NAME, before)

    added = ingest(filepath, collection)

    after = collection.count()
    logger.info("Ingestion complete. Added: %d | Total now: %d", added, after)


if __name__ == "__main__":
    main()
