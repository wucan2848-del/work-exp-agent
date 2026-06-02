"""编辑/删除知识点与会话，并同步 SQLite 索引与向量知识库。"""

from __future__ import annotations

import json
import shutil
from typing import Any

import aiosqlite

from app.config import settings
from app.services import vectorstore
from app.storage import db


def _item_text(x: Any) -> str:
    if isinstance(x, dict):
        return str(x.get("text") or "").strip()
    return str(x).strip()


def _item_source_index(x: Any) -> int | None:
    if isinstance(x, dict) and x.get("source_index") is not None:
        try:
            return int(x["source_index"])
        except (TypeError, ValueError):
            return None
    return None


def _remove_from_result_knowledge(
    result: dict[str, Any],
    category: str,
    old_text: str,
    source_index: int | None,
) -> bool:
    k = result.setdefault("knowledge", {})
    items = list(k.get(category) or [])
    new_items: list[Any] = []
    removed = False
    for x in items:
        if not removed and _item_text(x) == old_text and _item_source_index(x) == source_index:
            removed = True
            continue
        new_items.append(x)
    k[category] = new_items
    return removed


def _update_in_result_knowledge(
    result: dict[str, Any],
    category: str,
    old_text: str,
    source_index: int | None,
    new_text: str,
    new_quote: str | None,
) -> bool:
    k = result.setdefault("knowledge", {})
    items = k.get(category) or []
    updated = False
    for i, x in enumerate(items):
        if _item_text(x) != old_text or _item_source_index(x) != source_index:
            continue
        if isinstance(x, dict):
            x["text"] = new_text
            if new_quote is not None:
                x["source_quote"] = new_quote
        else:
            items[i] = {
                "text": new_text,
                "source_index": source_index,
                "source_quote": new_quote or "",
            }
        updated = True
        break
    return updated


async def _load_result(session_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    row = await db.get_session(session_id)
    if not row:
        raise ValueError("session not found")
    try:
        result = json.loads(row["result_json"])
    except json.JSONDecodeError:
        result = {}
    if not isinstance(result, dict):
        result = {}
    return row, result


async def _persist_result(session_id: str, result: dict[str, Any]) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as conn:
        await conn.execute(
            "UPDATE sessions SET result_json = ? WHERE id = ?",
            (json.dumps(result, ensure_ascii=False), session_id),
        )
        await conn.commit()


async def sync_vector_kb(session_id: str) -> None:
    row, result = await _load_result(session_id)
    company = row.get("company") or ""
    job_title = row.get("job_title") or ""
    day = row.get("day") or ""
    try:
        await vectorstore.reindex_session(session_id, day, company, job_title, result)
    except Exception:
        pass


async def update_knowledge_item(
    item_id: str,
    text: str,
    source_quote: str | None = None,
) -> dict[str, Any]:
    item = await db.get_knowledge_item(item_id)
    if not item:
        raise ValueError("knowledge item not found")
    text = (text or "").strip()
    if not text:
        raise ValueError("知识点正文不能为空")

    old_text = item["text"]
    session_id = item["session_id"]
    quote = source_quote if source_quote is not None else (item.get("source_quote") or "")

    row, result = await _load_result(session_id)
    if not _update_in_result_knowledge(
        result,
        item["category"],
        old_text,
        item.get("source_index"),
        text,
        quote,
    ):
        raise ValueError("在会话结果中未找到对应知识点")

    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as conn:
        await conn.execute(
            "UPDATE knowledge_items SET text = ?, source_quote = ? WHERE id = ?",
            (text, quote, item_id),
        )
        await conn.commit()

    await _persist_result(session_id, result)
    await sync_vector_kb(session_id)
    updated = await db.get_knowledge_item(item_id)
    return {"ok": True, "item": updated, "session_id": session_id}


async def delete_knowledge_item(item_id: str) -> dict[str, Any]:
    item = await db.get_knowledge_item(item_id)
    if not item:
        raise ValueError("knowledge item not found")
    session_id = item["session_id"]

    _, result = await _load_result(session_id)
    if not _remove_from_result_knowledge(
        result,
        item["category"],
        item["text"],
        item.get("source_index"),
    ):
        raise ValueError("在会话结果中未找到对应知识点")

    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as conn:
        await conn.execute("DELETE FROM knowledge_items WHERE id = ?", (item_id,))
        await conn.commit()

    await _persist_result(session_id, result)
    await sync_vector_kb(session_id)
    return {"ok": True, "session_id": session_id}


async def delete_session(session_id: str) -> dict[str, Any]:
    row = await db.get_session(session_id)
    if not row:
        raise ValueError("session not found")

    from app.services.storage_layout import generated_path, media_path

    try:
        shutil.rmtree(media_path(session_id), ignore_errors=True)
    except Exception:
        pass
    try:
        shutil.rmtree(generated_path(session_id), ignore_errors=True)
    except Exception:
        pass
    legacy = settings.data_dir / "exports" / session_id
    if legacy.is_dir():
        shutil.rmtree(legacy, ignore_errors=True)

    await db.delete_session_records(session_id)
    try:
        await vectorstore.remove_session(session_id)
    except Exception:
        pass
    return {"ok": True, "session_id": session_id}
