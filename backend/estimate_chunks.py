"""
Estimate total chunks from all data files WITHOUT calling Cohere.
Also estimates ChromaDB disk size.
"""
import sys
from pathlib import Path
from chunker import chunk_pdf, chunk_json

DATA_DIR = Path("data")
total_chunks = 0
results = []

for filepath in sorted(DATA_DIR.iterdir()):
    if not filepath.is_file():
        continue
    ext = filepath.suffix.lower()
    if ext == ".pdf":
        chunks = chunk_pdf(filepath)
    elif ext == ".json":
        chunks = chunk_json(filepath)
    else:
        continue
    results.append((filepath.name, len(chunks)))
    total_chunks += len(chunks)

print(f"\n{'File':<55} {'Chunks':>8}")
print("-" * 65)
for name, cnt in results:
    print(f"{name:<55} {cnt:>8}")
print("-" * 65)
print(f"{'TOTAL':<55} {total_chunks:>8}")

# Rough size estimates
avg_chunk_words = 350
avg_chars_per_word = 5
avg_chunk_bytes = avg_chunk_words * avg_chars_per_word  # ~1750 bytes text
embedding_dims = 1024  # Cohere embed-english-v3.0
embedding_bytes = embedding_dims * 4  # float32

text_mb = (total_chunks * avg_chunk_bytes) / (1024 * 1024)
embed_mb = (total_chunks * embedding_bytes) / (1024 * 1024)
overhead_mb = total_chunks * 0.001  # metadata overhead ~1KB/chunk

print(f"\nEstimated ChromaDB size:")
print(f"  Text storage:      {text_mb:.1f} MB")
print(f"  Embeddings (1024d): {embed_mb:.1f} MB")
print(f"  Metadata overhead: {overhead_mb:.1f} MB")
print(f"  TOTAL:             {text_mb + embed_mb + overhead_mb:.1f} MB")
print(f"\nRender free tier limit: 512 MB RAM (not disk)")
print(f"Disk space on Render: 1 GB (free tier)")
print(f"RAM at query time: ~{embed_mb*0.1:.0f} MB for HNSW index in memory")
