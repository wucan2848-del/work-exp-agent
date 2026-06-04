import json
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.services import documents, period_report, session_edit, source_segments, storage_layout
from app.services.knowledge_expand import expand_knowledge_from_segments
from app.services.date_parse import format_chinese_date
from app.storage import db

router = APIRouter(prefix="/api/history", tags=["history"])


class KnowledgeItemPatch(BaseModel):
    text: str = Field(min_length=1)
    source_quote: str = ""


class PeriodReportBody(BaseModel):
    day_from: str = Field(min_length=8)
    day_to: str = Field(min_length=8)


@router.get("")
async def list_history():
    rows = await db.list_sessions_with_growth()
    return {"items": rows, "knowledge_indexed": await db.count_knowledge_items()}


@router.post("/period-report")
async def create_period_report(body: PeriodReportBody):
    try:
        return await period_report.generate_period_report(body.day_from.strip(), body.day_to.strip())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.get("/capability-stats")
async def get_capability_stats():
    return await period_report.aggregate_capability_stats()


@router.patch("/items/{item_id}")
async def patch_knowledge_item(item_id: str, body: KnowledgeItemPatch):
    try:
        return await session_edit.update_knowledge_item(
            item_id, body.text.strip(), body.source_quote.strip()
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.delete("/items/{item_id}")
async def remove_knowledge_item(item_id: str):
    try:
        return await session_edit.delete_knowledge_item(item_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.delete("/{session_id}")
async def remove_session(session_id: str):
    try:
        return await session_edit.delete_session(session_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/{session_id}")
async def get_history(session_id: str):
    row = await db.get_session(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    data = dict(row)
    raw = data.pop("result_json", "{}")
    try:
        data["result"] = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        data["result"] = {}
    full_text = data.pop("source_text", "") or ""
    seg_raw = data.pop("source_segments_json", "[]")
    try:
        segments = json.loads(seg_raw) if isinstance(seg_raw, str) else seg_raw
    except json.JSONDecodeError:
        segments = []
    if full_text.strip():
        segments = source_segments.build_source_segments(full_text)
    elif segments:
        segments = source_segments.refine_segments(segments)
    if segments:
        source_segments.attach_image_urls(segments, session_id)
    data["source"] = {"segments": segments or [], "full_text": full_text}
    data["id"] = session_id
    if data.get("file1") and data.get("file2"):
        base = f"/api/generated/{session_id}"
        data["downloads"] = {
            "knowledge_docx": f"{base}/{data['file1']}",
            "review_docx": f"{base}/{data['file2']}",
        }
    else:
        data["downloads"] = None
        data["word_available"] = False
    data["knowledge_rows"] = await db.list_knowledge_items_for_session(session_id)
    return data


@router.post("/{session_id}/reexpand-knowledge")
async def reexpand_knowledge(session_id: str):
    """对已有沉淀按「多条警示」规则补拆知识点（无需重新调模型）。"""
    row = await db.get_session(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    try:
        payload = json.loads(row["result_json"])
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    seg_raw = row.get("source_segments_json") or "[]"
    try:
        segments = json.loads(seg_raw) if isinstance(seg_raw, str) else seg_raw
    except json.JSONDecodeError:
        segments = []
    k = payload.get("knowledge") or {}
    if not isinstance(k, dict):
        k = {}
    expanded = expand_knowledge_from_segments(k, segments)
    payload["knowledge"] = expanded
    db_path = settings.data_dir / "app.db"
    import aiosqlite

    async with aiosqlite.connect(db_path) as conn:
        await conn.execute(
            "UPDATE sessions SET result_json = ? WHERE id = ?",
            (json.dumps(payload, ensure_ascii=False), session_id),
        )
        await conn.commit()
    await db.rebuild_knowledge_items_for_session(session_id, payload)
    from app.services import vectorstore

    try:
        await vectorstore.reindex_session(
            session_id,
            row.get("day") or "",
            row.get("company") or "",
            row.get("job_title") or "",
            payload,
        )
    except Exception:
        pass
    total = sum(len(v) for v in expanded.values())
    return {"ok": True, "knowledge_count": total, "session_id": session_id}


@router.post("/{session_id}/generate-docs")
async def generate_docs(session_id: str):
    """按需生成 Word（知识点已入库，不依赖 Word 是否存在）。"""
    row = await db.get_session(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    try:
        payload = json.loads(row["result_json"])
    except json.JSONDecodeError:
        payload = {}
    seg_raw = row.get("source_segments_json") or "[]"
    try:
        segments = json.loads(seg_raw) if isinstance(seg_raw, str) else seg_raw
    except json.JSONDecodeError:
        segments = []
    media_dir = storage_layout.media_path(session_id)
    if not media_dir.is_dir():
        legacy = settings.data_dir / "exports" / session_id / "media"
        if legacy.is_dir():
            media_dir = legacy
    try:
        work_d = date.fromisoformat((row.get("day") or "")[:10])
    except ValueError:
        work_d = date.today()
    gen_dir = storage_layout.generated_path(session_id)
    fn1, fn2 = documents.save_docs(
        gen_dir,
        payload,
        row.get("company") or "",
        row.get("job_title") or "",
        work_d,
        segments,
        media_dir=media_dir,
    )
    await db.update_session_files(session_id, fn1, fn2)
    base = f"/api/generated/{session_id}"
    return {
        "ok": True,
        "downloads": {
            "knowledge_docx": f"{base}/{fn1}",
            "review_docx": f"{base}/{fn2}",
        },
    }
