import json
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import intent, source_segments, storage_layout, vectorstore
from app.services.normalize import KNOWLEDGE_CATEGORIES
from app.storage import db

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


class SearchBody(BaseModel):
    query: str = Field(min_length=1)
    collection: Literal["business", "personal", "auto"] = "auto"
    top_k: int = 5


class FilterBody(BaseModel):
    filters: dict[str, list[str]] = Field(default_factory=dict)
    logic: Literal["AND", "OR"] = "AND"
    category: str | None = None
    top_k: int = 100


@router.post("/search")
async def search(body: SearchBody):
    try:
        if body.collection == "auto":
            it = intent.classify_intent(body.query)
            if it == "work_review":
                hits = await vectorstore.search_kb("personal", body.query, n=body.top_k)
                return {"intent": it, "collection": "personal", "hits": hits}
            if it == "knowledge":
                hits = await vectorstore.search_knowledge_items(body.query, n=body.top_k)
                return {"intent": it, "collection": "business_layers", "hits": hits}
            personal = await vectorstore.search_kb(storage_layout.personal_collection(), body.query, n=body.top_k)
            business = await vectorstore.search_knowledge_items(body.query, n=body.top_k)
            return {
                "intent": it,
                "collection": "mixed",
                "hits": personal + business,
                "personal_hits": personal,
                "business_hits": business,
            }
        if body.collection == "business":
            hits = await vectorstore.search_knowledge_items(body.query, n=body.top_k)
        else:
            hits = await vectorstore.search_kb(storage_layout.personal_collection(), body.query, n=body.top_k)
        return {"intent": None, "collection": body.collection, "hits": hits}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/status")
async def knowledge_status():
    await db.backfill_knowledge_items()
    n = await db.count_knowledge_items()
    return {"indexed_count": n, "ok": n > 0}


@router.post("/sync")
async def sync_index():
    """从完整记录重建列表索引 + 按条向量（旧库/换盘后点一次）。"""
    n = await db.backfill_knowledge_items()
    vec_n = await vectorstore.reindex_all_sessions()
    total = await db.count_knowledge_items()
    return {"backfilled_sessions": n, "vector_reindexed_sessions": vec_n, "indexed_count": total}


@router.get("/items/{item_id}/trace")
async def trace_knowledge_item(item_id: str):
    """追溯知识点对应的原文分段与图片（不依赖 Word 是否生成）。"""
    item = await db.get_knowledge_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="知识点不存在")
    row = await db.get_session(item["session_id"])
    if not row:
        raise HTTPException(status_code=404, detail="沉淀记录不存在")

    seg_raw = row.get("source_segments_json") or "[]"
    try:
        segments = json.loads(seg_raw) if isinstance(seg_raw, str) else seg_raw
    except json.JSONDecodeError:
        segments = []
    full_text = row.get("source_text") or ""
    if full_text.strip():
        segments = source_segments.build_source_segments(full_text)
    elif segments:
        segments = source_segments.refine_segments(segments)
    source_segments.attach_image_urls(segments, item["session_id"])

    idx = item.get("source_index")
    quote = item.get("source_quote") or ""
    idx = source_segments.find_segment_for_quote(segments, idx, quote)
    matched = source_segments.segment_by_index(segments, idx)

    return {
        "item": item,
        "layer": KNOWLEDGE_CATEGORIES.get(item.get("category"), item.get("category")),
        "session_id": item["session_id"],
        "day": item.get("day"),
        "preview": row.get("user_message_preview"),
        "source_quote": item.get("source_quote"),
        "source_segment": matched,
        "has_source": bool(matched or full_text),
        "open_session_url": f"/api/history/{item['session_id']}",
    }


@router.get("/browse")
async def browse(
    q: str = "",
    day_from: str | None = None,
    day_to: str | None = None,
    category: str | None = None,
    pool: str | None = None,
    company: str = "",
    job_title: str = "",
    limit: int = 200,
):
    mode = "sql"
    co = company.strip()
    job = job_title.strip()
    if q.strip():
        vec_items = await vectorstore.search_knowledge_items(
            q.strip(), n=limit, day_from=day_from, day_to=day_to, category=category, pool=pool
        )
        if vec_items:
            items = vec_items
            mode = "vector"
        else:
            items = await db.browse_knowledge(q, day_from, day_to, category, pool, co, job, limit)
    else:
        items = await db.browse_knowledge(q, day_from, day_to, category, pool, co, job, limit)
    if co:
        items = [it for it in items if co in str(it.get("company") or "")]
    if job:
        items = [it for it in items if job in str(it.get("job_role") or "")]
    total = await db.count_knowledge_items()
    return {
        "count": len(items),
        "items": items,
        "backfilled": 0,
        "indexed_count": total,
        "search_mode": mode,
    }


@router.post("/filter")
async def filter_items(body: FilterBody):
    try:
        items = await db.filter_knowledge_items(
            body.filters,
            logic=body.logic,
            category=body.category,
            limit=body.top_k,
        )
        return {"logic": body.logic, "count": len(items), "items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
