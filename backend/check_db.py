import sqlite3

conn = sqlite3.connect('chroma_db/chroma.sqlite3')
cur = conn.cursor()

cur.execute("SELECT DISTINCT string_value FROM embedding_metadata WHERE key='source'")
sources = sorted([r[0] for r in cur.fetchall()])
print(f"Total sources: {len(sources)}")
for s in sources:
    cur.execute("SELECT COUNT(*) FROM embedding_metadata WHERE key='source' AND string_value=?", (s,))
    cnt = cur.fetchone()[0]
    print(f"  {s}: {cnt} chunks")

cur.execute("SELECT COUNT(*) FROM embeddings")
print(f"\nTotal chunks: {cur.fetchone()[0]}")
conn.close()
