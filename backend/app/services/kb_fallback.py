"""SQLite 知识库回退：无需 Chroma / C++ 编译，支持本地归档与简单检索。"""

import json
import math
import uuid
from typing import Any

import aiosqlite

from app.config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS kb_entries (
  id TEXT PRIMARY KEY,
  collection TEXT NOT NULL,
  session_id TEXT NOT NULL,
  day TEXT NOT NULL,
  document TEXT NOT NULL,
  metadata_json TEXT NOT NULL,
  embedding_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_kb_collection ON kb_entries(collection);
"""


async def _db() -> aiosqlite.Connection:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(settings.data_dir / "app.db")
    await conn.executescript(SCHEMA)
    await conn.commit()
    return conn


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


async def add_entry(
    collection: str,
    session_id: str,
    day: str,
    document: str,
    metadata: dict[str, Any],
    embedding: list[float] | None,
) -> str:
    eid = str(uuid.uuid4())
    conn = await _db()
    try:
        await conn.execute(
            """
            INSERT INTO kb_entries (id, collection, session_id, day, document, metadata_json, embedding_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                eid,
                collection,
                session_id,
                day,
                document,
                json.dumps(metadata, ensure_ascii=False),
                json.dumps(embedding) if embedding else None,
            ),
        )
        await conn.commit()
    finally:
        await conn.close()
    return eid


async def delete_by_session(session_id: str) -> None:
    conn = await _db()
    try:
        await conn.execute("DELETE FROM kb_entries WHERE session_id = ?", (session_id,))
        await conn.commit()
    finally:
        await conn.close()


async def search(collection: str, query: str, query_embedding: list[float] | None, n: int) -> list[dict[str, Any]]:
    conn = await _db()
    try:
        cur = await conn.execute(
            "SELECT id, document, metadata_json, embedding_json FROM kb_entries WHERE collection = ? ORDER BY day DESC",
            (collection,),
        )
        rows = await cur.fetchall()
    finally:
        await conn.close()

    scored: list[tuple[float, dict[str, Any]]] = []
    q_lower = query.lower()

    for rid, doc, meta_json, emb_json in rows:
        meta = json.loads(meta_json) if meta_json else {}
        emb = json.loads(emb_json) if emb_json else None
        if query_embedding and emb:
            score = _cosine(query_embedding, emb)
            distance = 1.0 - score
        else:
            # 关键词回退：命中词数越多分数越高
            hits = sum(1 for w in q_lower.split() if len(w) > 1 and w in (doc or "").lower())
            score = hits / max(len(q_lower.split()), 1)
            distance = 1.0 - score
        if score > 0 or (not query_embedding and q_lower in (doc or "").lower()):
            scored.append(
                (
                    score,
                    {
                        "id": rid,
                        "document": doc,
                        "metadata": meta,
                        "distance": distance,
                    },
                )
            )

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:n]]
