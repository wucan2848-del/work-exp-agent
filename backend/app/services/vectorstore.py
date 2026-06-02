"""按知识分层（业务规则层等）分库向量检索；每条知识点可追溯到 session + 原文分段。"""

from __future__ import annotations

import json
import uuid
from typing import Any

from app.config import settings
from app.services import kb_fallback, llm, storage_layout
from app.services.normalize import KNOWLEDGE_CATEGORIES
from app.storage import db

PERSONAL = storage_layout.personal_collection()


_chroma = None
_ChromaSettings = None


def _chromadb_available() -> bool:
    global _chroma, _ChromaSettings
    if _chroma is not None:
        return True
    try:
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        _chroma = chromadb
        _ChromaSettings = ChromaSettings
        return True
    except ImportError:
        return False


def _client():
    return _chroma.PersistentClient(
        path=str(settings.data_dir / "chroma"),
        settings=_ChromaSettings(anonymized_telemetry=False),
    )


def _collection(name: str):
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return _client().get_or_create_collection(name=name, metadata={"description": name})


def personal_compact_text(payload: dict[str, Any], day: str) -> str:
    g = payload.get("growth_review") or {}
    return "\n".join(
        [
            f"日期：{day}",
            "【1. 今日工作精炼提炼】" + str(g.get("module1_today_refine") or ""),
            "【2. 当日复盘 & 核心收获】" + str(g.get("module2_summary") or ""),
            "【3. 能力短板 & 待提升拆解】" + str(g.get("module3_shortage") or ""),
            "【4. 下一步优化 & 落地建议】" + str(g.get("module4_suggest") or ""),
            "【5. 能力标签】" + str(g.get("module5_tags") or ""),
        ]
    )


def _meta_str(meta: dict[str, Any]) -> dict[str, str | int | float | bool]:
    out: dict[str, str | int | float | bool] = {}
    for k, v in meta.items():
        if v is None:
            continue
        if isinstance(v, (str, int, float, bool)):
            out[k] = v
        else:
            out[k] = str(v)
    return out


async def _embed_texts(texts: list[str]) -> list[list[float] | None]:
    if not texts or not settings.embeddings_enabled():
        return [None] * len(texts)
    try:
        return await llm.embed_texts(texts)
    except Exception:
        return [None] * len(texts)


async def _add_chunks(collection: str, chunks: list[dict[str, Any]], embeddings: list[list[float] | None]) -> None:
    if not chunks:
        return
    if _chromadb_available() and embeddings and all(e is not None for e in embeddings):
        ids = [str(uuid.uuid4()) for _ in chunks]
        docs = [c["text"] for c in chunks]
        metas = [_meta_str(c["metadata"]) for c in chunks]
        _collection(collection).add(
            ids=ids,
            embeddings=[e for e in embeddings if e is not None],
            documents=docs,
            metadatas=metas,
        )
        return
    for c, emb in zip(chunks, embeddings):
        m = c["metadata"]
        await kb_fallback.add_entry(
            collection,
            m["session_id"],
            m["day"],
            c["text"],
            m,
            emb,
        )


async def archive_session(
    session_id: str,
    day: str,
    company: str,
    job_title: str,
    payload: dict[str, Any],
) -> None:
    """各层知识库分别写入；同一层的知识点来自多次上传也会进入同一向量集合。"""
    await remove_session(session_id)
    pool = storage_layout.retention_pool(day)

    db_items = await db.list_knowledge_items_for_session(session_id)
    by_layer: dict[str, list[dict[str, Any]]] = {c: [] for c in KNOWLEDGE_CATEGORIES}
    for row in db_items:
        cat = row.get("category") or ""
        if cat in by_layer:
            by_layer[cat].append(row)

    for cat, rows in by_layer.items():
        chunks: list[dict[str, Any]] = []
        for row in rows:
            text = (row.get("text") or "").strip()
            if not text:
                continue
            chunks.append(
                {
                    "text": text,
                    "metadata": {
                        "session_id": session_id,
                        "day": day,
                        "category": cat,
                        "layer": KNOWLEDGE_CATEGORIES.get(cat, cat),
                        "source_index": row.get("source_index") if row.get("source_index") is not None else -1,
                        "company": company or "",
                        "job_title": job_title or "",
                        "chunk_type": "knowledge_item",
                        "knowledge_item_id": row.get("id") or "",
                        "pool": row.get("retention") or pool,
                    },
                }
            )
        if chunks:
            col = storage_layout.layer_collection(cat)
            embs = await _embed_texts([c["text"] for c in chunks])
            await _add_chunks(col, chunks, embs)

    per_text = personal_compact_text(payload, day).strip()
    if per_text:
        pembs = await _embed_texts([per_text])
        per_chunk = [
            {
                "text": per_text,
                "metadata": {
                    "session_id": session_id,
                    "day": day,
                    "category": "personal",
                    "layer": "个人复盘",
                    "source_index": -1,
                    "company": company or "",
                    "job_title": job_title or "",
                    "chunk_type": "personal_summary",
                    "knowledge_item_id": "",
                    "pool": pool,
                },
            }
        ]
        await _add_chunks(PERSONAL, per_chunk, pembs)


async def remove_session(session_id: str) -> None:
    if _chromadb_available():
        for name in storage_layout.all_layer_collections():
            try:
                _collection(name).delete(where={"session_id": session_id})
            except Exception:
                pass
    await kb_fallback.delete_by_session(session_id)


async def reindex_session(
    session_id: str,
    day: str,
    company: str,
    job_title: str,
    payload: dict[str, Any],
) -> None:
    await archive_session(session_id, day, company, job_title, payload)


async def reindex_all_sessions() -> int:
    sessions = await db.list_sessions(limit=500)
    n = 0
    for s in sessions:
        row = await db.get_session(s["id"])
        if not row:
            continue
        try:
            payload = json.loads(row["result_json"])
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        await archive_session(
            s["id"],
            row.get("day") or s.get("day") or "",
            row.get("company") or "",
            row.get("job_title") or "",
            payload,
        )
        n += 1
    return n


async def search_kb(collection: str, query: str, n: int = 5, pool: str | None = None) -> list[dict[str, Any]]:
    query_emb: list[float] | None = None
    try:
        query_emb = (await llm.embed_texts([query]))[0]
    except Exception:
        query_emb = None

    if _chromadb_available() and query_emb:
        col = _collection(collection)
        res = col.query(query_embeddings=[query_emb], n_results=max(n * 2, n))
        out: list[dict[str, Any]] = []
        if not res["ids"] or not res["ids"][0]:
            return out
        for i, sid in enumerate(res["ids"][0]):
            meta = (res["metadatas"] or [[None]])[0][i] or {}
            if pool and pool in ("short", "long") and meta.get("pool") != pool:
                continue
            out.append(
                {
                    "id": sid,
                    "document": (res["documents"] or [[None]])[0][i],
                    "metadata": meta,
                    "distance": (res["distances"] or [[None]])[0][i],
                }
            )
            if len(out) >= n:
                break
        return out

    hits = await kb_fallback.search(collection, query, query_emb, n * 2)
    if pool in ("short", "long"):
        hits = [h for h in hits if (h.get("metadata") or {}).get("pool") == pool]
    return hits[:n]


async def search_knowledge_items(
    query: str,
    n: int = 20,
    day_from: str | None = None,
    day_to: str | None = None,
    category: str | None = None,
    pool: str | None = None,
) -> list[dict[str, Any]]:
    collections = (
        [storage_layout.layer_collection(category)]
        if category and category in KNOWLEDGE_CATEGORIES
        else [storage_layout.layer_collection(c) for c in KNOWLEDGE_CATEGORIES]
    )
    hits: list[dict[str, Any]] = []
    per_col = max(3, n // len(collections) + 1)
    for col in collections:
        hits.extend(await search_kb(col, query, n=per_col, pool=pool))

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for h in sorted(hits, key=lambda x: x.get("distance") or 999):
        meta = h.get("metadata") or {}
        kid = str(meta.get("knowledge_item_id") or "")
        if kid and kid not in seen:
            row = await db.get_knowledge_item(kid)
            if row and _row_in_filter(row, day_from, day_to, category, pool):
                row["score"] = h.get("distance")
                row["layer"] = meta.get("layer") or KNOWLEDGE_CATEGORIES.get(row.get("category"), "")
                out.append(row)
                seen.add(kid)
        if len(out) >= n:
            break
    return out


def _row_in_filter(
    row: dict[str, Any],
    day_from: str | None,
    day_to: str | None,
    category: str | None,
    pool: str | None,
) -> bool:
    d = row.get("day") or ""
    if day_from and d < day_from:
        return False
    if day_to and d > day_to:
        return False
    if category and row.get("category") != category:
        return False
    if pool in ("short", "long") and row.get("retention") != pool:
        return False
    return True
